# The model algebra's corpus

The conformance suite for [docs/proposals/model-algebra.md](../../docs/proposals/model-algebra.md) (revision 4, section
20): what a new model query engine must answer, written before any of it is built. It runs today against
`ergostat/modelquery` and says exactly where today's language breaks the algebra.

## How an implementer uses it

1. **Point it at your engine.** Everything goes through `adapter.run(text, world, values)`. Choose the engine with
   `ALGEBRA_ENGINE`:
   - `current` (the default): today's `answer()`. Queries in the new words are spelled back to today's
     (`spelling.downgrade`); what today's language cannot say is `Unsupported`.
   - `direct`: the same `answer()` given the new words as written. Use this when you grow the new language inside
     `ergostat/modelquery`.
   - `MODULE:FUNCTION`: a new engine, called as `FUNCTION(text, world, values) -> dict`. It raises `adapter.Refused`
     (or anything with a `.reason`) for a query it refuses. Its answers keep today's form; a fork answers
     `{"shape": "fork", "members": [...]}` and a bare slice `{"shape": "slice", "sections": [{"section": "control",
     ...}, ...], "first_ms": ...}` (adapter.py's docstring has the contract).
2. **Run it**, in the container, one file at a time or all of it:

   ```
   scripts/in_container.sh uv run python -m pytest -q -n 4 --dist worksteal tests/model_algebra
   scripts/in_container.sh env ALGEBRA_ENGINE=direct uv run python -m pytest -q tests/model_algebra/test_new_syntax.py
   ```

   The container does not inherit the host's environment, so the settings go after `env` inside it. They are not
   named `ERGOSTAT_*` because each test's home fixture clears those. `ALGEBRA_MODELS` (50) and `ALGEBRA_SEED` (0) set
   the laws' generated models; the doc's full run is 200, by hand.
3. **Against today's engine, everything passes**: the known failures are listed (`known.py`) or xfail(strict). As
   your engine lands a construct, its xfail turns into an XPASS, which fails: take the mark off (`new=False` in
   `test_new_syntax.py`'s row) or the entry out of `known.py`. Against any other engine, nothing is excused.
4. **When the saved queries change** (a design, a preset, a template), write the goldens again with today's engine:
   `scripts/in_container.sh uv run python -m tests.model_algebra.record saved` (or `querying`, or `all`), and
   `python -m tests.model_algebra.record report` for the summary. Goldens are only written by today's engine.

## What is in it

| file | what |
|---|---|
| `adapter.py` | the one place an engine is called; `essentials()`, what is compared (never readings' values) |
| `spelling.py` | `rewrite(old)`: the migration's rules (7.5, 16), each named; `downgrade(new)`: back to today's words |
| `migration.py` | `verdict(text)`: keeps, changes (and which way: `within`, `beyond`, `answers`, `slice`, `differs`) or dropped, with the section |
| `gen_model.py`, `gen_query.py` | seeded generators: small models with an internal system and a record; queries by family (`FIXED`, `WALKING`, legacy) |
| `laws.py`, `test_laws.py` | L1 to L4 on generated models, L5 to L10 (groups, sub-queries, forks), the cover check (C1), the `WIDENING` guard (L8) |
| `goldens/querying.json`, `goldens/saved.json`, `test_goldens.py` | docs/QUERYING.md's queries and every saved model query, as today answers them on Story 1; each with its rewrite and verdict |
| `test_new_syntax.py` | each new construct, table-driven, against a reference both languages keep |
| `test_latency.py` | 12.4's budget: each section's query, and the bare `all` (serial) |
| `test_spelling.py` | the rewrite rules, one before and after a rule |
| `saved.py`, `record.py`, `show.py` | where saved queries live; writing the goldens; a generated model's YAML by seed |

The worlds are Story 1's fixture (`tests/fixtures/story1`, `held=True`, the page's words bound as
`tests/test_querying_doc.py` binds them) and the generated models, each built in the run's own folders under the run's
ERGOSTAT_HOME, with the run's own VictoriaMetrics (`record.py` starts one of its own).

A failing law prints the seed and the two queries; `python -m tests.model_algebra.show SEED` prints the model, so the
case can be kept as a plain test.
