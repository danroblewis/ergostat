"""The judging page shows a variant's explained shot (the solver's explain view, gen.py --explain) only after a pair it
was in has been picked, never before, so the notes never bias a pick (scripts/page_judge/serve.py)."""

from __future__ import annotations

import importlib.util
import json
import random
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _serve(tmp: Path):
    spec = importlib.util.spec_from_file_location("page_judge_serve", ROOT / "scripts" / "page_judge" / "serve.py")
    serve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serve)
    shots = tmp / "pages" / "p1" / "shots"
    shots.mkdir(parents=True)
    for name in ("v00", "v00.explain", "v01", "v01.explain"):
        (shots / f"{name}.png").write_bytes(b"\x89PNG fake " + name.encode())
    (tmp / "pages" / "p1" / "variants.json").write_text(json.dumps({"id": "p1", "base_weights": {"a": 1}, "variants": [
        {"id": "v00", "values": {"a": 1}}, {"id": "v01", "values": {"a": 2}}]}))
    picks = tmp / "picks.jsonl"
    picks.touch()
    serve.STATE.update(root=tmp, pool=serve.jm.load_pool(tmp), picks=picks, rnd=random.Random(1), session="t", set="t")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, picks


def _get(url: str) -> int:
    try:
        with urllib.request.urlopen(url) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_the_explained_shot_only_after_its_pair_is_picked(tmp_path):
    httpd, picks = _serve(tmp_path)
    base = f"http://127.0.0.1:{httpd.server_address[1]}/shots/p1"
    try:
        assert _get(f"{base}/v00") == 200
        assert _get(f"{base}/v00.explain") == 403
        picks.write_text(json.dumps({"pick": "x", "page": "p1", "left": "v00", "right": "v01", "choice": "left"}) + "\n")
        assert _get(f"{base}/v00.explain") == 200 and _get(f"{base}/v01.explain") == 200
        assert _get(f"{base}/..%2Fv00") == 404
    finally:
        httpd.shutdown()
