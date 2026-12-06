#!/usr/bin/env python3
"""Triage (a program, no AI): on a comment's arrival, link it to the three sections of the document set it most likely
concerns (BM25 over the plant's sections). It records section ids and scores only: references, never text."""

from common import given, inbox_text, plant_index, say

ev = given().get("event") or {}
item = ev.get("item") or ""
ref = (ev.get("data") or {}).get("ref") or item
text = inbox_text(ref)
ranked = plant_index().rank(text, 3) if text else []
say("comment.triaged", item, {"sections": [s for s, _ in ranked], "scores": [x for _, x in ranked],
                              "docs": sorted({s.split('#')[0] for s, _ in ranked}), "by": "bm25"})
