# Proposal: a diagram's segments and the scope graph (S6, S7, S8 extended)

> **Status: a prototype ahead of approval (2026-12-06).** Built so the owner can see it working
> (docs/proposals/model-shaped-pages.md, stage 1); the Bible is unchanged until the owner decides (4.4, step 4).
> Reviewer's verdict: *not yet reviewed.*

## What it is

A model query answered as a drawing (`as dynamics`, `as control`, `as process`, and a bare slice's drawing sections)
answers, beside its one drawing, **the drawing cut into the parts it draws apart** (`segments`) and **the scope graph of
the query's start** (`scope_graph`). The owner, 2026-12-06: *"a model query that has a data shape of a diagram may get
that part of its result set separated into several separate data shape items, several diagram data sets ... this is
generating another graph instead of a stricter hierarchy."*

## Why no new shape

Each segment **is** the diagram shape (S6, S7 or S8) over its nodes: the same answer, its `nodes` kept to the segment's
and its `edges` to those between them. So no component changes what it draws: the page already draws one part of a
drawing (`draw: {part: K}`, lib/layout/split.ts `drawingPart`), and now cuts it by the answer's segments rather than by
its own analysis. What is added is data on the answer, not a shape:

```json
"segments": [{"item": 0, "nodes": ["stock:a", "flow:b"], "elements": ["stock.a", "flow.b"],
              "scope": "dynamics:a", "label": "a", "jaccard": 0.83, "scopes": ["dynamics:a"],
              "parts": ["model:keep-a"], "rest": false, "context": false}],
"segments_loose": ["cloud:x:in"],
"scope_graph": {"scopes": [{"scope": "dynamics:a", "view": "dynamics", "name": "a", "ids": ["stock.a", "..."],
                            "parts": ["model:keep-a"], "...": "..."}],
                "overlaps": [{"a": "dynamics:a", "b": "control:keep-a", "shared": 3, "jaccard": 0.23,
                              "contains": "..."}],
                "context": ["budget.daily"], "loose": {"control": ["valve.x"]}, "hubs": [], "counts": {}}
```

If the reviewer reads a list of diagram data sets as a new shape (a *list of S6*), this is the proposal for it: the
result a list of items each of an existing shape, plus a graph (S5) over them.

## Two uses today

1. The page's solver (lib/layout): a drawing of several segments becomes one candidate panel a segment, each with its
   scope (element set and view) as a fact, so the terms can read which panels are about the same part of the model.
2. The model query's `scope NAME` step: any query narrowed to one segment's scope (`scope dynamics:a | stocks | as
   series`), and `scopes | as graph` drawing the scope graph (an S5 graph, Graph component).

## Cost

Python: `ergostat/modelquery/scopes.py` (the analysis, computed once a slice, cached on the model's graph), a few lines
in `answer.py`; tests in `tests/test_model_query_scopes.py`; QUERYING.md's *Scopes* section. No editor form changes.
Payload: the scope graph's element ids (a few kB on the example models).
