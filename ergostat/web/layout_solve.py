"""``POST /api/layout/solve`` and ``GET /api/layout/solve?job=ID``: a page laid out by the constraint model
(ergostat/layout/z3page.py), behind the page's switch ``localStorage ergostat.solver.backend = "model"``.

The page sends its candidates (each section's key, title, the component its configuration names, its model query and
how it is asked) and what only the browser can measure (each diagram's drawing laid out: drawnSize.ts); the server
asks each query (the same engine as GET /api/query, so a section the page just asked is kept), builds the instance,
and solves it in a thread of its own: a solve may take minutes (the owner: up to 5 minutes is fine). The reply is at
once: the solved layout when one is kept for the same facts (``hash``: the instance's data version), else ``solving``
with the job's id and the last layout solved for this page and band (``previous``), which the page draws meanwhile.

The solved layouts are a cache in this process (bounded; lost on a restart, then solved again), keyed by the page, the
width band, the first screen's height (in 40 px steps), the instance's facts and the settings: the same facts, the same
page."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import logging
import uuid

log = logging.getLogger("ergostat")

MOST_SECTIONS = 80
BODY_MOST = 32 * 1024 * 1024                 # (the page sends its sections' answers: a few MB on a big page)
KEEP = 64
_lock = threading.Lock()
_z3 = threading.Lock()                       # (the solves, one at a time: libz3's shared context)
_waiting = [0]                               # (solves waiting for _z3 now: the one holding it stops its why-nots for them)
_latest: dict[tuple, str] = {}               # (page, band, layout) -> the newest job asked for it: an older one waiting is dropped
_solved: dict[str, dict] = {}                # key -> the result
_previous: dict[tuple, dict] = {}            # (page, band, layout) -> the last result
_jobs: dict[str, dict] = {}                  # job id -> {key, status, started, result?, error?}
_running: dict[str, str] = {}                # key -> job id
_facts: dict[str, dict] = {}                 # key -> the instance solved (its facts: GET ...?job=ID&facts=1, to check)


class Refused(ValueError):
    pass


def _settings(p) -> dict:
    from ..layout import z3page
    spec = getattr(getattr(p, "model", None), "spec", None)
    return z3page.settings_of(getattr(spec, "page_solver", None))


def mark_internal(spec, sections: list[dict], answers: dict | None = None) -> None:
    """Each section that is ergostat's own bookkeeping, not the system's work, marked ``internal`` (the instance puts it
    out of reach): an items section of a materialization not the model's own; with the answers, a section whose rows are all
    ergostat's own items, and a count of those rows. The server's solve and an offline replay of a captured body (the
    review's tools) mark them alike."""
    if spec is None:
        return
    from ..faults import FAULT
    from ..modelquery.answer import own_materialization

    def upkeep(k: str) -> bool:                  # (the engine's own faults are no upkeep: a part of its work not being
        return k != FAULT and not own_materialization(spec, k)   # done, which the header counts on every page)
    for s in sections:                           # (an items section of ergostat's own materialization: its bookkeeping)
        if s.get("materialization"):
            s["internal"] = upkeep(str(s["materialization"]))
    if answers is None:
        return
    for s in sections:                           # (a section whose rows are ergostat's own items, by their ids
        # ("ergostat.decision/...": a materialization not the model's own), is its bookkeeping too, however it was asked)
        ids = _ids(answers.get(s["key"]) or {})
        if ids and all("/" in i and upkeep(i.split("/", 1)[0]) for i in ids) and not _of_parts(answers.get(s["key"]) or {}):
            s["internal"] = True
    # (a count of those rows, by time or a dimension, is of the same rows: internal when the rows it counts are,
    # read from the section that asks them uncounted)
    rows_of = {" ".join(s["query"].split()).rsplit("| as ", 1)[0].strip(): s for s in sections}
    for s in sections:
        q = " ".join(s["query"].split())
        if " | count by " in q:
            sib = rows_of.get(q.split(" | count by ", 1)[0].strip())
            if sib is not None and sib.get("internal"):
                s["internal"] = True


def _ask(live, p, sections: list[dict], params: dict) -> dict:
    """Each section's answer, asked as GET /api/query asks it. One request has a budget of its own (engine
    REQUEST_SECONDS): eighty sections in one ran past it and came back "busy" (the demo, 2026-12-06: 79 of 80), so
    each is asked in a request of its own, four at a time, a busy one asked again (three times at most)."""
    from concurrent.futures import ThreadPoolExecutor

    from ..query.engine import answer

    def one(s: dict) -> tuple[str, dict]:
        q = {"id": s["key"], "source": "model", "text": s["query"], **({"bare": s["ask"]} if s.get("ask") else {}),
             **({"params": s.get("params") or params} if (s.get("params") or params) else {})}
        raw = base64.urlsafe_b64encode(json.dumps({"queries": [q]}).encode()).decode()
        got: dict = {}
        for _ in range(3):
            got = (answer(live, p, raw).get("results") or [{}])[0]
            if got.get("error_kind") != "busy" and "busy" not in str(got.get("error") or ""):
                break
        return s["key"], got

    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="layout-ask") as ex:
        return dict(ex.map(one, sections))


def _of_parts(a: dict) -> bool:
    """Whether every row names the part it is about (its ``block``: a block's run, its episode): ergostat keeps them
    as its own items, but they are that part's doing, the subject's when the part is, never its upkeep."""
    cols = [c.get("name") if isinstance(c, dict) else c for c in a.get("columns") or []]
    if "block" not in cols or not isinstance(a.get("rows"), list) or not a["rows"]:
        return False
    i = cols.index("block")
    return all((r[i] if isinstance(r, list) and len(r) > i else (r or {}).get("block") if isinstance(r, dict) else None)
               for r in a["rows"][:50])


def _ids(a: dict) -> list[str]:
    """The ids of an answer's rows (its id column), up to fifty."""
    cols = [c.get("name") if isinstance(c, dict) else c for c in a.get("columns") or []]
    if "id" not in cols or not isinstance(a.get("rows"), list):
        return []
    i = cols.index("id")
    return [str(r[i]) if isinstance(r, list) and len(r) > i else str((r or {}).get("id")) for r in a["rows"][:50]
            if (r[i] if isinstance(r, list) and len(r) > i else (r or {}).get("id") if isinstance(r, dict) else None)]


def post(live, body: bytes) -> tuple[int, dict]:
    try:
        d = json.loads(body or b"{}")
    except ValueError:
        return 400, {"error": "layout/solve: a JSON body"}
    try:
        page, sections, band, fold, width, params, drawn = _checked(d)
        chrome = d.get("chrome") if isinstance(d.get("chrome"), int | float) and 0 <= d.get("chrome") <= 200 else 0
    except Refused as e:
        return 400, {"error": str(e)}
    try:
        from ..layout import z3page
        import z3  # noqa: F401
    except ImportError:                          # (an install without the optional extra is not a fault: the page
        return 200, {"status": "unavailable",    #  says so once and draws its quick layout, never asking again)
                     "error": "it needs the solver extra: uv tool install 'ergostat[solver]' (z3-solver)"}
    p = live.get()
    settings = _settings(p)
    # (how the page is placed, asked by the page (its switch, localStorage ergostat.solver.layout): masonry or bands,
    # over the model's page-solver: layout; neither changes the default, masonry)
    if d.get("layout") in ("masonry", "bands"):
        settings = {**settings, "layout": d["layout"]}
    lay = settings.get("layout", "masonry")
    t = time.perf_counter()
    spec = getattr(getattr(p, "model", None), "spec", None)
    mark_internal(spec, sections)
    header, status = {}, {}
    try:                                         # (what the header counts: the review checks the page conveys it)
        from .. import state as st
        from ..faults import item_of
        snap = live.snapshot(p, 3600.0, None)
        off = st.goals_off(snap, names=True)
        header["stuck"] = sorted(set(off["system"]) | {g for v in off["own"].values() for g in v})
        # (the engine's own faults open now: counted in the header, and a fact of their objects' rows: off, whatever
        # word their state column says)
        header["fault"] = [item_of(f) for f in sorted(snap.get("faults") or {})]
        status = {i: "off" for i in header["fault"]}
    except Exception:
        pass
    sent = d.get("answers") if isinstance(d.get("answers"), dict) else {}
    # (the answers the page drew, sent with the sections: asking eighty again took minutes; a section it did not send
    # is asked here)
    answers = {k: a for k, a in sent.items() if isinstance(a, dict) and any(s["key"] == k for s in sections)}
    missing = [s for s in sections if s["key"] not in answers]
    if missing:
        answers.update(_ask(live, p, missing, params))
    asked_s = round(time.perf_counter() - t, 3)
    mark_internal(spec, sections, answers)
    nothing = {str(x) for x in d.get("drew_nothing") or [] if isinstance(x, str)}
    inst = z3page.instance(sections, answers, band, drawn, fold, width, chrome=chrome, drew_nothing=nothing,
                           status=status)
    key = hashlib.sha1(json.dumps([page, band, fold // 40, inst["hash"], settings], sort_keys=True,
                                  default=str).encode()).hexdigest()[:20]
    with _lock:
        _facts[inst["hash"]] = inst
        while len(_facts) > 8:
            _facts.pop(next(iter(_facts)))
        if key in _solved:
            return 200, {"status": "solved", "key": key, "layout": _solved[key], "asked_s": asked_s, "cached": True}
        prev = _previous.get((page, band, lay))
        if key in _running:
            return 200, {"status": "solving", "job": _running[key], "key": key, "previous": prev}
        job = uuid.uuid4().hex[:12]
        _jobs[job] = {"key": key, "status": "solving", "started": time.time(), "page": page}
        _running[key] = job
        _latest[(page, band, lay)] = job

    def run():
        try:
            def page_first(early: dict) -> None:     # (the page as soon as it is placed; its why-nots after)
                with _lock:
                    _jobs[job].update(status="solved", result={**early, "why_not": "pending"})
                    _previous[(page, band, lay)] = _jobs[job]["result"]    # (the next visit draws it at once)

            tw = time.perf_counter()
            with _lock:
                _waiting[0] += 1
            _z3.acquire()
            with _lock:
                _waiting[0] -= 1
            waited = round(time.perf_counter() - tw, 3)
            try:                                     # (one solve at a time: Z3's context is shared, and two threads in it
                # (a live page's data moves every few seconds, and each look at it asks a solve of its own facts:
                # one still waiting its turn when a newer one for the same page is asked is dropped, never queued
                # behind the others; its page asks again and gets the newer)
                with _lock:
                    stale = _latest.get((page, band, lay)) != job
                    if stale:
                        _jobs[job].update(status="superseded")
                if stale:
                    return
                res = z3page.solve(inst, settings, prev, header=header, on_page=page_first,   # crash it, SIGSEGV)
                                   yields=lambda: _waiting[0] > 0)
            finally:
                _z3.release()
            res["profile"]["asked"] = asked_s
            res["profile"]["waited"] = waited        # (behind other solves, for the lock: not the solve's own time)
            res["asked_errors"] = {k: str(a.get("error"))[:200] for k, a in answers.items() if a.get("error")}
            res["drawn"] = drawn                     # (the diagrams' sizes as the page measured them: facts, kept to check)
            log.info("ergostat: layout/solve %s: %s, %d placed, %.1f s (%d candidates)", page, "solved" if res.get("ok")
                     else "failed", len(res.get("placed") or {}), (res.get("profile") or {}).get("total") or 0,
                     (res.get("profile") or {}).get("size", {}).get("candidates", 0))
            with _lock:
                _jobs[job].update(status="solved" if res.get("ok") else "failed", result=res)
                _solved[key] = res
                if res.get("ok"):
                    _previous[(page, band, lay)] = res
                while len(_solved) > KEEP:
                    _solved.pop(next(iter(_solved)))
        except Exception as e:                       # a solve's failure is its own: said to the page, never the server's
            log.warning("ergostat: layout/solve %s failed", page, exc_info=True)    # (its traceback: where, to fix it)
            with _lock:
                _jobs[job].update(status="failed", error=f"{type(e).__name__}: {e}")
        finally:
            with _lock:
                _running.pop(key, None)
                for j in [j for j, x in _jobs.items() if x["status"] != "solving" and time.time() - x["started"] > 3600]:
                    _jobs.pop(j, None)

    threading.Thread(target=run, name=f"layout-solve-{job}", daemon=True).start()
    return 202, {"status": "solving", "job": job, "key": key, "previous": prev, "asked_s": asked_s}


def get(job: str | None, facts: str | None = None, page: str | None = None, band: str | None = None,
        layout: str | None = None) -> dict:
    with _lock:
        if facts:                                # (?facts=HASH: the instance a solved page's facts came from)
            return {"hash": facts, "instance": _facts.get(facts)}
        if page and not job:                     # (?page=&band=: the last layout solved for it, drawn at once while
            prev = _previous.get((page, band or "wide", layout if layout == "bands" else "masonry"))   # (stale while
            # revalidating: the page's own solve runs meanwhile)
            return {"status": "previous" if prev else "none", "layout": prev}
        x = _jobs.get(job or "")
        if x is None:
            return {"status": "unknown", "error": "no such job (it ended an hour ago, or the server restarted)"}
        out = {"status": x["status"], "job": job, "key": x["key"], "seconds": round(time.time() - x["started"], 1)}
        if x.get("result") is not None:
            out["layout"] = x["result"]
        if x.get("error"):
            out["error"] = x["error"]
        return out


def _checked(d) -> tuple:
    if not isinstance(d, dict):
        raise Refused("layout/solve: an object")
    page, band = d.get("page"), d.get("band", "wide")
    if not isinstance(page, str) or not page or len(page) > 400:
        raise Refused("layout/solve: page, the page's address")
    if band not in ("wide", "medium", "narrow"):
        raise Refused("layout/solve: band is wide, medium or narrow")
    fold, width = d.get("fold", 860), d.get("width")
    if isinstance(fold, bool) or not isinstance(fold, int | float) or not 200 <= fold <= 4000:
        raise Refused("layout/solve: fold, the first screen's height in px (200 to 4000)")
    secs = d.get("sections")
    if not isinstance(secs, list) or not secs or len(secs) > MOST_SECTIONS:
        raise Refused(f"layout/solve: sections, 1 to {MOST_SECTIONS}")
    out = []
    for s in secs:
        if not isinstance(s, dict) or not isinstance(s.get("key"), str) or not isinstance(s.get("query"), str):
            raise Refused("layout/solve: each section {key, query, title, kind, section, ask}")
        out.append({k: s.get(k) for k in ("key", "query", "title", "kind", "section", "label", "materialization", "ask", "params",
                                           "draw")})
        if out[-1]["params"] is not None and not isinstance(out[-1]["params"], dict):
            raise Refused("layout/solve: a section's params, its query's words")
        if out[-1]["draw"] is not None and not isinstance(out[-1]["draw"], dict):
            raise Refused("layout/solve: a section's draw, its configuration's draw options")
    params = d.get("params") or {}
    if not isinstance(params, dict):
        raise Refused("layout/solve: params, the page's words")
    drawn = d.get("drawn") or {}
    if not isinstance(drawn, dict):
        raise Refused("layout/solve: drawn, each diagram's drawn size by key")
    return page, out, band, int(fold), (int(width) if isinstance(width, int | float) else None), params, drawn
