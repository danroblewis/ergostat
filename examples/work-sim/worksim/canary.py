"""The one canary scan: every planted marker must be absent from everything a run leaves outside its world.

Files are read as bytes, and a zip (.docx, .xlsx, .zip) is also read member by member, since deflated text hides from
a plain search. VictoriaMetrics' storage is compressed too, so a home's metrics are scanned through its HTTP API:
every label name, every label's values, and every series' labels (``/api/v1/export``). A scan with no positive
control proves nothing, so ``positive_control`` writes a canary into a scratch file and expects the scan to find it.
"""
from __future__ import annotations

import gzip
import io
import json
import os
import urllib.parse
import urllib.request
import zipfile


def _blobs(path: str):
    try:
        with open(path, "rb") as f:
            b = f.read()
    except OSError:
        return
    yield path, b
    if b[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                for n in z.namelist():
                    yield f"{path}!{n}", z.read(n)
        except (zipfile.BadZipFile, OSError, RuntimeError):
            pass
    elif b[:2] == b"\x1f\x8b":
        try:
            yield f"{path}!gunzip", gzip.decompress(b)
        except (OSError, EOFError):
            pass


def scan_files(paths, canaries) -> dict[str, list[str]]:
    """{canary: [where]} for each canary found under ``paths`` (files or folders)."""
    found: dict[str, list[str]] = {}
    cs = [(c, c.encode()) for c in canaries if c]
    for p in paths:
        if not p or not os.path.exists(p):
            continue
        files = [p] if os.path.isfile(p) else [os.path.join(r, f) for r, _, fs in os.walk(p) for f in fs]
        for fp in sorted(files):
            for where, blob in _blobs(fp):
                for c, cb in cs:
                    if cb in blob:
                        found.setdefault(c, []).append(where)
    return found


def _get(url: str, timeout: float = 10.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 (a local VictoriaMetrics only)
        return r.read()


def scan_vm(base: str, canaries) -> dict[str, list[str]]:
    """{canary: [where]} for each canary in a VictoriaMetrics' label names, label values or series (``base`` like
    ``http://127.0.0.1:18467``). Refuses the owner's own instance."""
    if "127.0.0.1:8428" in base or "localhost:8428" in base:
        raise ValueError("never the owner's VictoriaMetrics at 127.0.0.1:8428")
    found: dict[str, list[str]] = {}
    cs = [c for c in canaries if c]
    window = "&start=0"
    names = json.loads(_get(f"{base}/api/v1/labels?{window[1:]}")).get("data") or []
    texts = [("labels", "\n".join(names))]
    for n in names:
        vals = json.loads(_get(f"{base}/api/v1/label/{urllib.parse.quote(n)}/values?{window[1:]}")).get("data") or []
        texts.append((f"label {n}", "\n".join(map(str, vals))))
    q = urllib.parse.urlencode({"match[]": '{__name__=~".+"}', "start": "0"})
    texts.append(("export", _get(f"{base}/api/v1/export?{q}", timeout=60).decode("utf-8", "replace")))
    for where, t in texts:
        for c in cs:
            if c in t:
                found.setdefault(c, []).append(f"vm:{where}")
    return found


def positive_control(scratch: str, canary: str = "WORKSIM-CANARY-POSITIVE-CONTROL") -> bool:
    """Write the canary into a deflated zip member and expect the scan to find it there."""
    os.makedirs(scratch, exist_ok=True)
    p = os.path.join(scratch, "positive-control.zip")
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", ("x" * 500) + canary + ("y" * 500))
    try:
        return any(w.endswith("!word/document.xml") for w in scan_files([p], [canary]).get(canary, []))
    finally:
        os.remove(p)
