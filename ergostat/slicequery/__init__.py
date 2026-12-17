"""The model query engine of docs/proposals/query-language-fresh.md (engine v2, Appendix G): slices, steps and the slice
picture. A new package beside ``ergostat/modelquery``, which it shares nothing with: it reads the same stores (the
compiled spec, the item index, the event log) and answers queries in the new grammar (section 1) exactly.

  meta.py      the metamodel as data: kinds, containment, relations, nouns
  graph.py     the typed temporal property graph G (section 2), members numbered in containment order
  store.py     G built from a project's stores (spec, item index, event log), kept until the record changes
  slice.py     the slice (held members, one window) and its context
  steps.py     noun, where, without, follow, between; the window (section 3)
  paths.py     path expressions: parse, Thompson NFA, product BFS; biconnected components (3.1, 3.2)
  parse.py     the grammar of section 1, and whether a text is in it
  picture.py   Pic(q), the slice picture's data (section 5)
  render.py    as: the eight renderings, each a Design Bible shape (section 6)
  reflect.py   meta and meta (Q) (section 7)
  api.py       one entry: ask(project, text, window) -> the picture or a drawing, the trail, notes
"""

from .parse import QueryError, is_new  # noqa: F401
