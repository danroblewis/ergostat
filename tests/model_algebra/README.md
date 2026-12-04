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
   named `ERGOSTAT_*` because each test's home fixture clears those. `ALGEBRA_MODELS` and `ALGEBRA_SEED` (0) set
   the laws' generated models: the fast run by default, the full one when you ask (*Fast and full*, below).
3. **Against today's engine, everything passes**: the known failures are listed (`known.py`) or xfail(strict). As
   your engine lands a construct, its xfail turns into an XPASS, which fails: take the mark off (`new=False` in
   `test_new_syntax.py`'s row) or the entry out of `known.py`. Against any other engine, nothing is excused.
4. **When the saved queries change** (a design, a preset, a template), write the goldens again with today's engine:
   `scripts/in_container.sh uv run python -m tests.model_algebra.record saved` (or `querying`, or `all`), and
   `python -m tests.model_algebra.record report` for the summary. Goldens are only written by today's engine.

## Fast and full

The laws are the corpus's cost: each asks every one of its models dozens of queries.

- **Fast** (the default, in the unit suite): 12 models from seed 0 (`test_laws.FAST`), every law. 12 is the fewest
  on which every failure `known.LAWS_TODAY` lists shows (the last, L2's `loops`, first shows on the eleventh), so
  against today's engine each check still says whether a known failure is gone. About 5 to 10 s a law.
- **Full**: `ALGEBRA_MODELS=50` (section 8.2's unit-suite run; your loop as an implementer), or 200 with any
  `ALGEBRA_SEED` (the doc's full run, by hand). 50 is about 40 s for the laws at `-n 8`:

  ```
  scripts/in_container.sh env ALGEBRA_MODELS=50 uv run python -m pytest -q -n 8 --dist worksteal tests/model_algebra/test_laws.py
  ```

  With another seed, ask for 50 or more: on fewer, a known failure may not show, and the check that it is gone fails.

## What it costs

Measured in the container at `-n 8` on `tests/model_algebra` alone (2026-12-03, the algebra's engine): 90 s and
430 MB at most in a worker with 50 models; 30 to 33 s and 330 MB with the fast run. What the corpus must not do to the rest of the unit suite:

- **Keep worlds.** Story 1's world is built once a worker (session); the generated ones once a module (`generated`),
  let go when the worker leaves `test_laws.py`. Each is built under a home of its own (`conftest.session_home`), never
  in the home of the test that first asked for it, which is removed when that test passes.
- **Add serial tests.** A serial test holds its worker until no other test of the run is running (tests/conftest.py),
  minutes in the unit suite; each one more is another worker held. The budgets of 12.4 are one serial test
  (`test_each_section_within_its_budget`, every section measured and each one over named); the bare slice's two are
  serial only against an engine that has one (today they fail before they time anything).
- **Take 10 s without** `@pytest.mark.slow`, so a parallel run starts it first.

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
| `test_latency.py` | 12.4's budget: each section's query (one serial test), and the bare `all` |
| `test_spelling.py` | the rewrite rules, one before and after a rule |
| `saved.py`, `record.py`, `show.py` | where saved queries live; writing the goldens; a generated model's YAML by seed |

The worlds are Story 1's fixture (`tests/fixtures/story1`, `held=True`, the page's words bound as
`tests/test_querying_doc.py` binds them) and the generated models, each built in the run's own folders under the run's
ERGOSTAT_HOME, with the run's own VictoriaMetrics (`record.py` starts one of its own).

A failing law prints the seed and the two queries; `python -m tests.model_algebra.show SEED` prints the model, so the
case can be kept as a plain test.
