"""Near-duplicate notes by MinHash: each live note's word 3-shingles (title and body) hashed 128 ways; locality-
sensitive hashing (32 bands of 4) finds the candidate pairs, and a pair whose estimated Jaccard is at or over the
threshold is proposed: the note with fewer sources (else the newer) to merge into the other. A pair the owner kept
apart is not proposed again. Linear in the notes; no AI."""

from __future__ import annotations

import argparse
import hashlib
from collections import defaultdict

from kbase import f, ids, items, say, words

HASHES, BANDS = 128, 32
ROWS = HASHES // BANDS


def shingles(text: str) -> set[str]:
    w = words(text)
    return {" ".join(w[i:i + 3]) for i in range(max(1, len(w) - 2))}


def signature(sh: set[str]) -> list[int]:
    sig = []
    for k in range(HASHES):
        salt = k.to_bytes(2, "big")
        sig.append(min(int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8, salt=salt).digest(), "big")
                       for s in sh))
    return sig


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.5)
    args = ap.parse_args()
    notes = [n for n in items("note") if n["state"] == "linked"]
    sig = {n["id"]: signature(shingles(f"{f(n, 'title', '')} {f(n, 'body', '')}")) for n in notes}
    buckets = defaultdict(set)
    for nid, s in sig.items():
        for b in range(BANDS):
            buckets[(b, tuple(s[b * ROWS:(b + 1) * ROWS]))].add(nid)
    pairs = {tuple(sorted((a, b))) for ids_ in buckets.values() if len(ids_) > 1 for a in ids_ for b in ids_ if a < b}
    byid = {n["id"]: n for n in notes}
    proposed = set()
    for a, b in sorted(pairs):
        est = sum(x == y for x, y in zip(sig[a], sig[b])) / HASHES
        if est < args.threshold or a in proposed or b in proposed:
            continue
        if b in ids(f(byid[a], "kept_apart")) or a in ids(f(byid[b], "kept_apart")):
            continue
        na, nb = byid[a], byid[b]
        key = lambda n: (len(ids(f(n, "sources"))), -n.get("first", 0))
        keep, drop = (na, nb) if key(na) >= key(nb) else (nb, na)
        say("kb.note.duplicate-proposed", drop["id"], {"duplicate_of": keep["id"], "similarity": round(est, 2)})
        proposed |= {a, b}


if __name__ == "__main__":
    main()
