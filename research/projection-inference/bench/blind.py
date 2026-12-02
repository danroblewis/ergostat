"""The name-blind condition: every field name replaced by a stable hash, so a method can work from values alone.

The record's envelope (``id``, ``time``, ``seq``, ``type``, ``source``, ``item``, ``causedby``, ``data``) is
ergostat's, not the source's, and is kept. Under ``data`` the nesting is kept and every key (each segment of a path) is
replaced by ``f`` and 7 hex digits of a salted SHA-256 of it, the same name always the same hash. With ``values``
(the default), the values of ``type`` and ``source`` are hashed too (``t...``, ``s...``), and so is the kind before the
first ``/`` of an ``item`` (``ergostat.goal/x`` becomes ``k.../x``): their words name things as well. Values are never
touched otherwise: an id stays the id.

The answer key is mapped the same way (``blind_key``): its key and attribute paths, and its ``SOURCE/TYPE`` names. The
truth (event id -> objects) needs no mapping: event ids and object ids are values.
"""

from __future__ import annotations

import hashlib
import re

SALT = "projbench"
ENVELOPE = ("id", "time", "seq", "type", "source", "item", "causedby", "data")
SEG = re.compile(r"^(.*?)((?:\[\]|\[0\])*)$")


class Blind:
    def __init__(self, salt: str = SALT, values: bool = True):
        self.salt, self.values = salt, values
        self._memo: dict = {}

    def h(self, prefix: str, s: str) -> str:
        k = (prefix, s)
        x = self._memo.get(k)
        if x is None:
            x = self._memo[k] = prefix + hashlib.sha256(f"{self.salt}|{prefix}|{s}".encode()).hexdigest()[:7]
        return x

    def tree(self, v):
        if isinstance(v, dict):
            return {self.h("f", str(k)): self.tree(x) for k, x in v.items()}
        if isinstance(v, list):
            return [self.tree(x) for x in v]
        return v

    def event(self, e: dict) -> dict:
        out = {k: e.get(k) for k in ENVELOPE if k in e}
        out["data"] = self.tree(e.get("data"))
        if self.values:
            for k, p in (("type", "t"), ("source", "s")):
                if isinstance(out.get(k), str):
                    out[k] = self.h(p, out[k])
            it = out.get("item")
            if isinstance(it, str) and "/" in it:
                kind, rest = it.split("/", 1)
                out["item"] = self.h("k", kind) + "/" + rest
        return out

    def path(self, p: str) -> str:
        """A flattened path (``data.invoice.id``, ``data.ref[]``, ``data.msg~text``) under the same hashing."""
        suffix = ""
        if "~" in p:
            p, suffix = p.split("~", 1)
            suffix = "~" + suffix
        parts = p.split(".")
        if parts[0] != "data":                 # the envelope's own
            return p + suffix
        out = ["data"]
        for seg in parts[1:]:
            name, marks = SEG.match(seg).groups()
            out.append(self.h("f", name) + marks)
        return ".".join(out) + suffix

    def family(self, fam: str) -> str:
        """``SOURCE/TYPE`` as the blinded record names it."""
        if not self.values or "/" not in fam:
            return fam
        src, typ = fam.split("/", 1)
        return self.h("s", src) + "/" + (self.h("t", typ.split(" ")[0]) + typ[len(typ.split(" ")[0]):] if typ else typ)

    def key(self, key: dict) -> dict:
        types = {}
        for name, t in key.get("types", {}).items():
            types[name] = {**t, "keys": {self.family(f): [self.path(p) for p in ps] for f, ps in t.get("keys", {}).items()},
                           "attributes": [self.path(p) for p in t.get("attributes", [])]}
        return {**key, "types": types, "non_objects": {self.family(f): w for f, w in key.get("non_objects", {}).items()}}
