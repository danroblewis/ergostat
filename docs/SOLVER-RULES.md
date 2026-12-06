# The page solver's rules

## Proposed rules (reader models)

Each is a term in the registry (`ergostat/web/ui/src/lib/layout/registry.ts`), listed in `lib/layout/readers/index.ts`,
with its status in `lib/layout/status/<id>.json` and its written proposal in `docs/solver/proposals/<id>.md`. A
proposed term is computed and explained on every solved page (the layout's `reader`) and votes only once its
validation gate has passed (`ergostat/layout/gate.py`) and the owner has admitted it (invariant 14).

| id | module | currency | level | status | says |
|---|---|---|---|---|---|
| m4.reading-order | M4 reading | hard | page | proposed | The order the boxes are read in (XY-cut) is the layout's own order, and every filter is read before what it narrows. ([proposal](solver/proposals/m4.reading-order.md)) |
