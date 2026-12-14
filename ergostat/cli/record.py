"""The record: ``ergostat event``, ``ergostat item`` and ``ergostat residual``."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from ..durations import human, parse_duration
from ..show import ago, c, table
from ..state import fmt
from .common import at_of, open_project, out_json, parts_of, snap_of


def moves_line(moves: list[dict]) -> str:
    """A materialization's moves as made, the most first: "arrived in open 11, open → held 9, held → answered 1"."""
    return ", ".join(f"{'arrived in ' + m['to'] if m['from'] is None else m['from'] + ' → ' + m['to']} {m['n']}" for m in moves)


def event_line(e: dict) -> str:
    t = time.strftime("%H:%M:%S", time.localtime(e["time"]))
    said = {"patch": e["patch"]} if e.get("patch") is not None else {"set": e["set"]} if e.get("set") is not None else e["data"]
    data = json.dumps(said, separators=(",", ":")) if said else ""
    src = e.get("source") or "-"
    return f"{c(t, 'dim')}  {e['type']:<20} {e.get('item') or '-':<20} {c(src, 'accent')}{' ' * max(1, 14 - len(src))}{data[:100]}"

RUNS = ("agent.started", "agent.ran")    # the bookkeeping of each run: --runs shows it


def cmd_event(args) -> int:
    if args.add:
        return add_event(None, args)
    p = open_project(args)
    if args.name:
        e = p.events.get(args.name)
        if e is None:
            print(f"no event {args.name!r}", file=sys.stderr)
            return 2
        caused = p.events.caused_by(e["id"])
        if args.json:
            return out_json({**e, "caused": caused})
        print(json.dumps(e, indent=2, default=str))
        if e.get("causedby") and (up := p.events.get(e["causedby"])):
            print(c("caused by", "dim"))
            print("  " + event_line(up))
        if caused:
            print(c("caused", "dim"))
            for x in caused:
                print("  " + event_line(x))
        return 0
    if getattr(args, "recording", False):                  # the world's events as a recording (ergostat/replay.py)
        from ..replay import recording
        since = time.time() - parse_duration(args.since, "--since") if args.since else None
        for line in recording(p, [args.source] if args.source else None, since=since):
            print(json.dumps(line, separators=(",", ":")))
        return 0
    if args.follow:
        sys.stdout.reconfigure(line_buffering=True)        # each line as it comes, into a pipe too
    since = time.time() - parse_duration(args.since, "--since") if args.since else None
    skip = () if args.runs or args.type else RUNS
    if not args.type and not args.item:                    # a transcript's lines: asked for by type or by item
        skip = (*skip, "claude.*")
    evs = p.events.query(n=args.n, type=args.type, item=args.item, source=args.source, since=since, skip=skip)
    if args.json and not args.follow:
        return out_json(evs)
    for e in evs:
        print(json.dumps(e, default=str) if args.json else event_line(e))
    if not args.follow:
        return 0
    seq = evs[-1]["seq"] if evs else p.events.last_seq()
    try:
        while True:
            for e in p.events.query(n=None, type=args.type, item=args.item, source=args.source, after_seq=seq, skip=skip):
                seq = e["seq"]
                print(json.dumps(e, default=str) if args.json else event_line(e), flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        return 0

def cmd_why(args) -> int:
    """``ergostat why ITEM``: why it is not done (SPEC §5a, *Why it is not done*)."""
    if not args.name:
        print("name the item: ergostat why ITEM (ergostat item lists them)", file=sys.stderr)
        return 1
    if getattr(args, "at", None):
        print("ergostat why answers as of now: leave out --at", file=sys.stderr)
        return 2
    from ..why import answer
    from ..why.words import lines
    got = answer(open_project(args), args.name)
    if args.json:
        return out_json(got)
    print("\n".join(lines(got)))
    return 0 if got["known"] else 2


def cmd_held_up(args) -> int:
    """``ergostat held-up``: what holds the work up, ranked (SPEC §5a, *What holds the work up*)."""
    if getattr(args, "at", None):
        print("ergostat held-up answers as of now: leave out --at", file=sys.stderr)
        return 2
    from ..why.held import answer, lines
    got = answer(open_project(args))
    if args.json:
        return out_json(got)
    print("\n".join(lines(got)))
    return 0


def cmd_item(args) -> int:
    from ..spec import items as its
    from ..spec.item_sets import BadSet
    search = getattr(args, "search", None)
    if search is not None and (args.name or getattr(args, "at", None)):
        print("ergostat item --search lists the items as they are now: leave out NAME and --at", file=sys.stderr)
        return 2
    if args.near is not None or args.path_to is not None or args.about_item:
        return _item_graph(args)
    if getattr(args, "groups", None) is not None:
        return _item_groups(args)
    if getattr(args, "risk_score", False) or getattr(args, "backtest", False):
        return _item_risk(args)
    from ..spec import readafter
    after = getattr(args, "after", None)
    if after is not None and getattr(args, "at", None):
        print("ergostat item --after reads the record as it is now: leave out --at", file=sys.stderr)
        return 2
    after = after if after is not None else None if getattr(args, "at", None) else readafter.default()
    wait = getattr(args, "wait", None)
    reading = {**({"after": after} if after else {}), **({"wait": wait} if wait is not None else {})}
    if args.json and not getattr(args, "at", None) and getattr(args, "history", None) is None and \
            (args.name or search is None):
        from ..calls.client import Refused
        from . import fast
        try:                                             # the running engine reads it, when one listens (calls/)
            got = fast.call(args, "item", id=args.name, **({"materialization": args.materialization} if args.materialization else {}),
                            **reading) if args.name else \
                fast.call(args, "items", **({"materialization": args.materialization} if args.materialization else {}),
                          **({"state": args.state} if args.state else {}), **reading)
        except Refused as e:
            print(str(e), file=sys.stderr)
            return e.code
        if got is not None:
            return out_json(got["item"] if args.name else got)
    p = open_project(args)
    try:
        readafter.wait(p.events, after, wait)
    except readafter.NotYet as e:
        print(str(e), file=sys.stderr)
        return 3
    spec = getattr(p.model, "spec", None)
    if not args.name:
        args.n = max(1, min(args.n, its.LISTED))
        try:
            got = its.listing(p.events, spec, kind=args.materialization, state=args.state, search=search)
        except BadSet as e:
            print(str(e), file=sys.stderr)
            return 2
        if args.json:
            return out_json(got)
        for k in got["materializations"]:
            counts = " · ".join(f"{s} {k['counts'].get(s, 0)}" for s in k["states"]) or f"{sum(k['counts'].values())} items"
            print(f"{c(k['name'], 'accent')} {c(k['id'], 'dim')}  {counts}")
            if k.get("moves"):                           # its graph of states: the moves made, never the list's order
                print("  " + c(moves_line(k["moves"]), "dim"))
        if got["materializations"]:
            print()
        show = sorted({f for k in got["materializations"] for f in k["show"] if args.materialization in (None, k["name"])})
        rows = [[i["id"], i["materialization"] or "-", i["state"] or "-", *[str(i["fields"].get(f, ""))[:30] for f in show],
                 str(i["events"]), i["latest"], ago(i["entered"] or i["first"]), ago(i["last"])] for i in got["items"][:args.n]]
        print(table(["ITEM", "MATERIALIZATION", "STATE", *[f.upper() for f in show], "EVENTS", "LATEST", "IN STATE SINCE", "LAST"], rows,
                    f"no item's fields contain every word of {search!r}" if search is not None else
                    "no items yet: an item is what events with an id like ticket/12 are about "
                    "(a block prints {\"event\": \"ticket.opened\", \"item\": \"ticket/12\"})"))
        if got["total"] > args.n:
            print(c(f"{got['total'] - args.n} more (-n)", "dim"))
        return 0
    at = at_of(args) if getattr(args, "at", None) else None     # as it stood then: its fields, its history to then
    hist = getattr(args, "history", None)
    d = its.detail(p.events, spec, args.name, until=at, history=None if hist is not None else its.HISTORY_SHOWN,
                   kind=args.materialization)
    if d is None:
        print(f"no item {args.name!r}" + (f" of materialization {args.materialization}" if args.materialization else "")
              + (" then" if at else ""), file=sys.stderr)
        return 2
    if hist is not None:
        if args.json:
            return out_json({"id": d["id"], "fields": d["fields"], "history": {f: cs for f, cs in d["history"].items()
                                                                               if not hist or f == hist},
                             "refused": d["refused"]})
        if hist and hist not in d["history"]:
            print(f"{args.name}: no changes to {hist!r} (its fields: {', '.join(sorted(d['fields'])) or 'none'})", file=sys.stderr)
            return 2
        print("\n".join(history_lines(d, hist or None)) or "no changes: its events carry nothing")
        return 0
    if args.json:
        return out_json(d)
    kind = f" · {d['materialization']}" if d["materialization"] else " · no materialization (no materializations: entry matches it)"
    state = f" · {c(d['state'], 'accent')} since {ago(d['entered'])}" if d["state"] else ""
    print(f"{c('item', 'dim')} {args.name}{kind}{state} · {d['events']} events, first {ago(d['first'])}")
    for k, v in sorted(d["fields"].items()):
        n = d["changes"].get(k, 0)
        print(f"  {k:<14} {_short(v, 200)}" + (c(f"  {n} changes (--history {k})", "dim") if n > 1 else ""))
    for r in d["refused"]:
        print(c(f"  refused {time.strftime('%H:%M:%S', time.localtime(r['time']))} {r['type']}: {r['why']}", "warn"))
    if d["moves"]:
        print()
        for mv in d["moves"]:
            print(f"  {c(time.strftime('%H:%M:%S', time.localtime(mv['time'])), 'dim')}  {mv['from'] or '-'} → {mv['to']}"
                  f"  {c(mv['type'], 'dim')}")
    print()
    for e in d["record"][-args.n:]:
        print(event_line(e))
    return 0


def _item_graph(args) -> int:
    """``item ID --near [N]``, ``item A --path B``, ``item ID --about`` (``spec/itemgraph.py``), as the record is now."""
    from ..spec import itemgraph as ig
    asked = sum(x not in (None, False) for x in (args.near, args.path_to, args.about_item))
    if getattr(args, "at", None) or getattr(args, "history", None) is not None or not args.name or asked > 1:
        print("--near, --path, --about: one, of an item, as the record is now (never with --at or --history)", file=sys.stderr)
        return 2
    p = open_project(args)
    ev, spec, n = p.events, getattr(p.model, "spec", None), args.name
    try:
        got = ig.near(ev, spec, n, args.near) if args.near is not None else \
            ig.path(ev, spec, n, args.path_to) if args.path_to is not None else ig.about(ev, spec, n)
    except (ig.Unknown, ig.Bad) as e:
        print(f"{n}: {e.args[0]}", file=sys.stderr)
        return 2
    if args.json:
        return out_json(got)
    for x in got.get("steps") or got.get("items") or []:     # from relation to, or id distance (via) / how relation-or-field
        print("  " + "  ".join(" ".join(map(str, v.values())) if isinstance(v, dict) else str(v) for v in x.values()))
    print(c(got.get("says") or f"{len(got['items'])} items" + (f", capped at {got['cap']}" if got["capped"] else ""),
            "warn" if got["capped"] else "dim"))
    return 0


def _item_risk(args) -> int:
    """``item --materialization K --risk-score [--backtest]`` (``numbers/itemrisk.py``): each item's score now, or the backtest."""
    from ..numbers import itemrisk
    p = open_project(args)
    spec = getattr(p.model, "spec", None)
    k = (getattr(spec, "items", None) or {}).get(args.materialization or "")
    if args.name or not args.risk_score or getattr(args, "at", None) or k is None or k.risk is None:
        print("--risk-score: with --materialization K, a materialization that declares risk-score:, as the record is now (--backtest: with "
              "it; never with an item or --at)", file=sys.stderr)
        return 2
    if args.backtest:
        got = itemrisk.backtest(p.events, spec, k.name)
        if args.json:
            return out_json(got)
        print(table(["SCORE", "ATTEMPTS", "FAILED", "RATE", "MEAN SCORE"],
                    [[b["band"], str(b["attempts"]), str(b["failed"]), f"{b['rate']:.3f}", f"{b['mean_score']:.3f}"]
                     for b in got["bands"]], "no attempt judged with a score yet"))
        print(c(f"{got['scored']} scored of {got['judged']} judged ({got['failed']} failed), {got['unscored']} before "
                f"a score, {got['open']} open ({got['held']} failed, held), {got['withdrawn']} withdrawn, "
                f"{got['rolled_up']} items rolled up (their earlier attempts unseen); Brier {got['brier']} "
                f"(base rate alone {got['brier_base_rate']}), AUC {got['auc']}", "dim"))
        return 0
    got = itemrisk.scores(p.events, spec, k.name)
    if args.json:
        return out_json(got)
    rows = [[r["id"], r["state"] or "-", "-" if r["score"] is None else f"{r['score']:.3f}",
             "; ".join(f"{w['field']} {w['value']} ({w['failed']}/{w['judged']})" for w in r["why"])[:90]]
            for r in got["items"][:args.n]]
    print(table(["ITEM", "STATE", "RISK", "WHY (FAILED/JUDGED)"], rows, f"no {k.name} yet"))
    print(c(f"learned from {got['judged']} judged attempts, {got['failed']} failed"
            + (f"; no score before {got['least']}" if got["judged"] < got["least"] else ""), "dim"))
    return 0


def _item_groups(args) -> int:
    """``item --materialization K --groups REL`` (``spec/grouptally.py``): each group's progress, as the record is now; over the
    last day for its completion over time (``--json``)."""
    from ..spec.grouptally import progress
    from ..spec.item_sets import BadSet
    if args.name or not args.materialization or getattr(args, "at", None):
        print("--groups: with --materialization, of no one item, as the record is now (never with --at)", file=sys.stderr)
        return 2
    p, now = open_project(args), time.time()
    try:
        got = progress(p.events, getattr(p.model, "spec", None), args.materialization, args.groups, now, now - 86400.0)
    except BadSet as e:
        print(str(e), file=sys.stderr)
        return 2
    if args.json:
        return out_json(got)
    rows = [[r["id"] or f"(no {args.groups})", r["state"] or ("-" if r["id"] is None else "(no such item)"),
             *[str(r["counts"][s]) for s in got["stacks"]], str(r["total"]), str(r["left"]), str(r["summaries"]),
             ", ".join(r["waits_on"])] for r in got["rows"]]
    print(table(["GROUP", "STATE", *[s.upper() for s in got["stacks"]], "OF", "LEFT", "SPLIT", "WAITS ON"], rows,
                f"no {args.materialization} names a {args.groups}"))
    if got["odd_n"]:
        print(c(f"{got['odd_n']} whose {args.groups} is not one id, counted in none: {', '.join(got['odd'])}", "warn"))
    return 0


def add_event(p, args) -> int:
    from ..runner import OWN_TYPES, TYPE_NAME
    t = args.add
    if not TYPE_NAME.match(t) or t.startswith((*OWN_TYPES, "block.", "person.")):
        print(f"{t!r}: an event type is lowercase words joined by dots (ticket.opened), and not ergostat's own",
              file=sys.stderr)
        return 2
    got = {}
    for flag, raw in (("--data", args.data), ("--patch", getattr(args, "patch", None)), ("--set", getattr(args, "set_", None))):
        if raw:
            try:
                got[flag] = json.loads(raw)
            except ValueError as e:
                print(f"{flag}: not JSON ({e})", file=sys.stderr)
                return 2
    data = got.get("--data", {})
    if not isinstance(data, dict):
        print("--data: a JSON object ({\"title\": \"...\"})", file=sys.stderr)
        return 2
    from ..store import ChangesetError
    run = os.environ.get("ERGOSTAT_RUN") or None         # recorded during a run: caused by it
    # else, by an action's command (actions/gate.py): caused by that action's request, so it is known to be its act's
    cause = run or os.environ.get("ERGOSTAT_CAUSE") or None
    # an action's command (actions/gate.py) records as the block that asked for the action, unless --as says who
    by = args.by or os.environ.get("ERGOSTAT_ACTION_BY") or "user"
    one = {"event": t, "item": args.item, "data": data, **{k: got[f] for k, f in (("patch", "--patch"), ("set", "--set"))
                                                             if f in got}}
    from ..calls.client import Refused
    from ..calls.ops import call_of
    from . import fast
    once = fast.key()                                    # the same whoever records it: recorded once (calls/ops.py)
    try:                                                 # the running engine records it, when one listens (calls/)
        sent = fast.call(args, "event", events=[one], source=by, causedby=cause, call=once)
    except Refused as e:
        print(str(e), file=sys.stderr)
        return e.code
    if sent is not None:
        ev = (sent.get("events") or [{}])[0]
        print(json.dumps(ev, default=str) if args.json else event_line(ev))
        why = (sent.get("unchanged") or {}).get(ev.get("id"))
        if why:
            print(f"recorded, but it changed nothing: {why}", file=sys.stderr)
            return 1
        return 0
    p = p or open_project(args)
    from ..spec.triggers import block_of, undeclared
    why = run and undeclared(getattr(p.model, "spec", None), block_of(p.events, run), [t])
    if why:                                              # a run started by events says only what it declares (SPEC §9.3)
        print(f"not recorded: {why}", file=sys.stderr)
        return 2
    try:
        ev = p.events.add(t, item=args.item, source=by, data=data, causedby=cause, patch=got.get("--patch"),
                          set=got.get("--set"), id=f"{call_of({'call': once})}.0")
        ev = ev if ev["seq"] is not None else p.events.get(ev["id"]) or ev
    except ChangesetError as e:
        print(f"not recorded: {e}", file=sys.stderr)
        return 2
    print(json.dumps(ev, default=str) if args.json else event_line(ev))
    spec = getattr(p.model, "spec", None)
    if spec is not None:
        from ..spec import items as its
        why = its.refused_by(p.events, spec, ev)
        if why:                                          # recorded, as it happened; its item is as it was
            print(f"recorded, but it changed nothing: {why}", file=sys.stderr)
            return 1
    return 0


def _short(v, n: int = 60) -> str:
    s = "–" if v is None else json.dumps(v, default=str)
    return s if len(s) <= n else s[:n - 1] + "…"


def history_lines(d: dict, only: str | None) -> list[str]:
    out = []
    fields = [only] if only else sorted(d["history"], key=lambda f: (f == "", f))
    for f in fields:
        cs = d["history"].get(f) or []
        out.append(f"{c(f or '(the whole item)', 'accent')}  now {_short(d['fields'].get(f)) if f else ''}"
                   f"  {c(f'{len(cs)} change' + ('s' if len(cs) != 1 else ''), 'dim')}")
        for ch in cs:
            t = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ch["time"]))
            how = ch["op"] + (f" ({ch['rule']})" if ch.get("rule") not in (None, "replace") else "") + \
                (f" by {ch['form']}" if ch["form"] != "data" else "")
            what = ch["why"] if ch["op"] == "refused" else f"{_short(ch['before'], 40)} → {_short(ch['after'], 60)}"
            out.append(f"  {c(t, 'dim')}  {how:<16} {ch['path'] or '/':<20} {what}  {c(ch['type'], 'dim')} {c(ch['event'][:12], 'dim')}")
    return out


def cmd_residual(args) -> int:
    p = open_project(args)
    snap = snap_of(p, args)
    parts = parts_of(args, p.model)
    res = {k: v for k, v in snap["residuals"].items() if k in parts and (not args.name or k == args.name)}
    if args.json:
        return out_json(res)
    rows = []
    for k, r in res.items():
        verdict = (c("unexplained", "warn") if r["significant"] else
                   (f"estimated as {', '.join(r['absorbed_by'])}" if r["absorbed_by"] else c("explained", "ok")))
        rows.append([k, fmt(r["change"]), fmt(r["explained"]), fmt(r["unexplained"]), verdict])
    print(table(["STOCK", "CHANGED", "EXPLAINED", "UNEXPLAINED", ""], rows,
                "no stock has two readings in this window yet"))
    span = min(snap["window"], snap["recorded"]) if snap.get("recorded") else snap["window"]
    covered = (f"the {human(span)} recorded" if snap.get("recorded") and snap["recorded"] < snap["window"] - 1 else human(snap["window"]))
    print(c(f"\nover {covered}: what each stock's readings did, against what its known flows explain", "dim"))
    return 0


# What ``ergostat reset`` keeps in the state folder: what names this project to the world, or what the owner (or the
# world) settled there; never anything worked out from the record. Everything else there is the record or derived from
# it (the events, the item index, the query cache, modelling's state and candidates, findings, the ladder's, the
# inbox's, the leases' and the daemons' state, the block programs' own folders, logs, snapshots, caches, locks) and is
# forgotten: so a file a new part of ergostat writes is forgotten too, unless it is added here.
KEEP = {
    "repo.json": "which repository this folder is the record of (ergostat projects, compact --projects)",
    "instance": "this ergostat's instance id, which other ergostats composing it as a remote know it by",
    "intake.token": "the token collectors and webhooks push events with: a new one would refuse them all",
    "remote-tokens.json": "the tokens the owner gave the consumers of this project's remote API",
    "ai_hold.json": "the AI provider's usage limit, which a reset does not lift",
    "stopped": "the owner's stop on purpose: the outer watcher leaves the engine stopped",
}


def reset_plan(d: Path) -> tuple[list[Path], list[str]]:
    """What a reset of the state folder ``d`` forgets (every entry but ``KEEP``'s) and the names it keeps."""
    entries = sorted(d.iterdir()) if d.is_dir() else []
    return [x for x in entries if x.name not in KEEP], [x.name for x in entries if x.name in KEEP]


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def kept_runs_going(d: Path) -> list[str]:
    """The runs a keeper still holds in the state folder ``d`` (``runs: outlive_engine``, and kept daemons' in
    ``daemons/KEY/runs``) whose process group is alive: a reset would pull their folders from under them."""
    from ..compute.worker import keeper
    going = []
    for root in [d, *sorted(x for x in (d / "daemons").glob("*") if x.is_dir() and not x.is_symlink())]:
        runs = root / "runs"
        for r in sorted(runs.iterdir()) if runs.is_dir() and not runs.is_symlink() else ():
            if not keeper.RUN.fullmatch(r.name) or not (r / "run.json").is_file() or keeper.ended(str(r)) is not None:
                continue
            try:
                pgid = int((r / "pgid").read_text().strip())
            except (OSError, ValueError):
                continue                                         # (never started: nothing going)
            if _group_alive(pgid):
                going.append(r.name)
    return going


def cmd_reset(args) -> int:
    """``ergostat reset``: forget this project's record and everything worked out from it, and start from nothing.
    Everything in the project's state folder is deleted but ``KEEP`` (what names the project to the world, and what
    the owner settled there); the repository is never touched. This project's series in VictoriaMetrics are deleted
    first; a server that is away refuses the reset, and nothing is deleted. Refused while the engine runs, or while
    runs left going by their keepers still do."""
    import shutil

    from ..runner import running_pid
    from ..victoria import VictoriaError
    p = open_project(args)
    if running_pid(p):
        print("it is running: stop it first (ergostat run --stop, or Ctrl-C), then reset", file=sys.stderr)
        return 2
    d = Path(p.dir)
    repo = Path(p.model.path).resolve().parent if getattr(p.model, "path", None) else None
    if repo is not None and (repo == d.resolve() or d.resolve() in repo.parents):
        print(f"ergostat reset: the record's folder {d} holds the repository {repo}; nothing was reset", file=sys.stderr)
        return 2
    if going := kept_runs_going(d):
        print(f"ergostat reset: {len(going)} run(s) left going by their keepers still run "
              f"({', '.join(x[:8] for x in going)}): stop them first (ergostat run --stop --runs), then reset",
              file=sys.stderr)
        return 2
    gone, kept = reset_plan(d)
    vm = p.measurements
    keeps = "".join(f"\n  {n}: {KEEP[n]}" for n in kept)
    if not args.yes:
        what = ", ".join(x.name + ("/" if x.is_dir() and not x.is_symlink() else "") for x in gone)
        print(f"this forgets {p.model.name}'s record in {d}: {what or 'nothing is there'}"
              + f"; and every reading of project {vm.project} in VictoriaMetrics at {vm.base}."
              + (f"\nit keeps:{keeps}" if kept else "")
              + "\nergostat reset --yes to do it")
        return 0
    try:
        vm.drop()
    except VictoriaError as e:
        print(f"ergostat reset: this record's readings are in VictoriaMetrics, which did not delete them ({e}); "
              "nothing was reset: start the server and reset again", file=sys.stderr)
        return 1
    for f in gone:
        if f.is_dir() and not f.is_symlink():
            shutil.rmtree(f, ignore_errors=True)
        else:
            f.unlink(missing_ok=True)
    left = [x.name for x in reset_plan(d)[0]]
    print(f"forgot {p.model.name}'s record ({d}): everything in its folder but what names the project; "
          "the next run starts from nothing" + (f"\nkept:{keeps}" if kept else ""))
    if left:
        print(f"ergostat reset: could not delete {', '.join(left)} in {d}", file=sys.stderr)
        return 1
    return 0


def cmd_compact(args) -> int:
    """``ergostat compact``: now, what the engine does every hour (SPEC §4b): items' events older than
    their horizon rolled up into snapshots and archived, what is older than ``keep`` forgotten (the readings are
    VictoriaMetrics', kept for its own -retentionPeriod)."""
    from ..rollup import Archive, compact, upkeep, vacuum
    if getattr(args, "projects", False):
        return _compact_projects(args)
    p = open_project(args)
    if getattr(args, "reindex", False):
        from ..spec.itemindex import reindex
        got = reindex(p.events, p.model.spec)
        if args.json:
            return out_json({"reindex": got})
        for what, r in got.items():
            print(f"{what}: {r['items']} items folded from the record into the index ({r['seconds']:.1f}s)")
        return 0
    if args.dry_run:
        got = {"rollup": compact(p, cap=p.model.keep, dry=True)}
    else:
        got = upkeep(p)                                 # (under the compaction lock: busy when another holds it)
        if got.get("busy"):
            if args.json:
                return out_json(got)
            print(f"busy: another process holds {p.dir / 'compact.lock'} (rolling up now); nothing done")
            return 0
        got["vacuumed"] = vacuum(p)
    got["archive_bytes"] = Archive(p.dir).size()
    if args.json:
        return out_json(got)
    ro = got["rollup"]
    verb = "would roll up" if args.dry_run else "rolled up"
    print(f"{verb} {ro['events']} events of {ro['items']} items into snapshots ({ro['seconds']:.1f}s)")
    if not args.dry_run:
        print(f"forgot {got['pruned']} events older than {human(p.model.keep)}, {got['archive_forgot']} archive segments; "
              f"{got['vacuumed'] / 1e6:.1f} MB given back")
    print(c(f"archive: {got['archive_bytes'] / 1e6:.1f} MB in {p.dir / 'archive'}", "dim"))
    return 0


def _compact_projects(args) -> int:
    """``ergostat compact --projects``: the record folders of repositories that are gone, listed; deleted with ``--yes``,
    after the list."""
    from ..projects import forget, orphans
    found = orphans()
    if not args.json:
        for x in found:
            print(f"{x['dir']}  {x['bytes'] / 1e6:.1f} MB  (its repository {x['repo']} is gone)", flush=True)
    gone = forget(found) if args.yes else []
    if args.json:
        return out_json({"orphans": found, "deleted": gone})
    total = sum(x["bytes"] for x in found) / 1e6
    print(c(f"{len(gone)} of {len(found)} deleted" if args.yes else
            f"{len(found)} folders, {total:.1f} MB, of repositories that are gone"
            + ("; ergostat compact --projects --yes deletes them" if found else ""), "dim"))
    return 0
