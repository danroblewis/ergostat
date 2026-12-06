"""The judging page's server (stdlib only): the page, the screenshots, the next pair, and the picks appended to
picks.jsonl (never edited: an undo is a record of its own).

    python3 serve.py --root DIR --port 18650 [--picks DIR/picks.jsonl]

GET /             the page (index.html beside this file)
GET /shots/P/V    a screenshot (DIR/pages/P/shots/V.png)
GET /api/next     {pair: {page, title, left, right, pair_id}, progress}
POST /api/pick    {page, left, right, choice: left|right|same, why, ms, pair_id} -> appended
POST /api/undo    {pick} -> an undo record appended
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge_model as jm  # noqa: E402

HERE = Path(__file__).resolve().parent
LOCK = threading.Lock()
STATE: dict = {}


def picked() -> list[dict]:
    """Every pick record (undone ones too: a pick seen once has been made)."""
    try:
        return [json.loads(x) for x in STATE["picks"].read_text().splitlines() if x.strip().startswith("{") and '"left"' in x]
    except (OSError, ValueError):
        return []


def refit() -> None:
    """The model the next pair is chosen by: refitted when the picks change."""
    # (pages added while it runs, as the variants are made, are taken in)
    pool_key = tuple(sorted((f.parent.name, f.stat().st_mtime) for f in (STATE["root"] / "pages").glob("*/variants.json")))
    if pool_key != STATE.get("pool_key"):
        STATE["pool"] = jm.load_pool(STATE["root"])
        STATE["pool_key"] = pool_key
        STATE["key"] = None
    if not STATE["pool"]:
        STATE.update(z=None, n=0, list=[])
        return
    picks = jm.load_picks(STATE["picks"])
    key = len(STATE["picks"].read_text().splitlines()) if STATE["picks"].exists() else 0
    if STATE.get("key") == key:
        return
    terms, base = jm.terms_of(STATE["pool"])
    rows = jm.rows_of(picks, STATE["pool"], terms)
    w0 = [base[t] for t in terms]
    STATE["z"] = jm.fit([r[0] for r in rows], [r[1] for r in rows], w0, iters=150) if rows else None
    STATE["key"] = key
    STATE["n"] = len(picks)
    STATE["list"] = picks


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str, cache: bool = False) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path.startswith("/shots/"):
            parts = path.split("/")
            name = parts[3][: -len(".explain")] if len(parts) == 4 and parts[3].endswith(".explain") else None
            # (a variant's explained shot only after a pick of a pair it was in: the explain view says which layout the
            # solver prefers and why, and must never bias a pick)
            if name is not None and not any(p.get("page") == parts[2] and name in (p.get("left"), p.get("right")) for p in picked()):
                return self._send(403, b"the explained shot is shown only after its pair is picked", "text/plain")
            if len(parts) == 4 and parts[2] in STATE["pool"] and all(c.isalnum() or c in "-_." for c in parts[3]) and ".." not in parts[3]:
                f = STATE["root"] / "pages" / parts[2] / "shots" / f"{parts[3]}.png"
                if f.exists():
                    return self._send(200, f.read_bytes(), "image/png", cache=True)
            return self._send(404, b"no such shot", "text/plain")
        if path == "/api/next":
            with LOCK:
                refit()
                if not STATE["pool"]:
                    return self._json({"pair": None, "progress": {"picked": 0, "pairs": 0, "session": STATE["session"]}})
                pair = jm.next_pair(STATE["pool"], STATE["list"], STATE["z"], STATE["rnd"])
                total = len(jm.candidates(STATE["pool"]))
                prog = {"picked": STATE["n"], "pairs": total, "session": STATE["session"]}
                if not pair:
                    return self._json({"pair": None, "progress": prog})
                pid, a, b = pair
                if STATE["rnd"].random() < 0.5:
                    a, b = b, a
                m = STATE["pool"][pid]
                return self._json({"pair": {"page": pid, "title": m.get("title", pid), "left": a, "right": b,
                                            "pair_id": uuid.uuid4().hex[:12]}, "progress": prog})
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json({"error": "bad json"}, 400)
        if self.path == "/api/pick":
            if body.get("choice") not in ("left", "right", "same") or body.get("page") not in STATE["pool"]:
                return self._json({"error": "bad pick"}, 400)
            ids = {v["id"] for v in STATE["pool"][body["page"]]["variants"]}
            if body.get("left") not in ids or body.get("right") not in ids:
                return self._json({"error": "bad variants"}, 400)
            rec = {"pick": uuid.uuid4().hex[:12], "t": time.strftime("%Y-%m-%dT%H:%M:%S"), "page": body["page"],
                   "left": body["left"], "right": body["right"], "choice": body["choice"],
                   "why": str(body.get("why") or "")[:300], "ms": int(body.get("ms") or 0), "pair_id": body.get("pair_id"),
                   "session": str(body.get("session") or STATE["session"])[:40], "set": STATE["set"]}
            with LOCK:
                with STATE["picks"].open("a") as f:
                    f.write(json.dumps(rec) + "\n")
            return self._json({"ok": True, "pick": rec["pick"]})
        if self.path == "/api/undo":
            with LOCK:
                with STATE["picks"].open("a") as f:
                    f.write(json.dumps({"undo": str(body.get("pick", ""))[:20], "t": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")
            return self._json({"ok": True})
        return self._json({"error": "not found"}, 404)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="the variants' folder (pages/*/variants.json, pages/*/shots)")
    ap.add_argument("--port", type=int, default=18650)
    ap.add_argument("--picks", default=None)
    a = ap.parse_args()
    root = Path(a.root)
    STATE.update(root=root, pool=jm.load_pool(root), picks=Path(a.picks) if a.picks else root / "picks.jsonl",
                 rnd=random.Random(), session=time.strftime("%Y%m%d-%H%M%S"), set=root.name)
    STATE["picks"].parent.mkdir(parents=True, exist_ok=True)
    STATE["picks"].touch()
    print(f"judging {len(STATE['pool'])} pages, {len(jm.candidates(STATE['pool']))} pairs on http://127.0.0.1:{a.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()


if __name__ == "__main__":
    main()
