# Vendored: sdlab's kalman_lna

`sdlab/` here is a copy of part of the owner's sdlab repository (`~/.sdlab/pool/planner/sdlab`), at commit
`ca7b69f82` (`ca7b69f8272a5ef58aee665babe9b57593c8cb21`), with sdlab's own file layout and nothing edited. Do not
edit it: copy it again from sdlab, and say the new commit here.

**What was copied**: the import closure of `sdlab.discovery.strategies.kalman_lna` and `sdlab.discovery.api` (89
files), found by reading every `import` in them and in what they import, the ones inside functions too, and
checked by running the search: every sdlab module it loads comes from this copy (88 on the tests' cases; the 89th,
`discovery/hinges.py`, is imported only on a path those cases do not take).

**What was left out**: every other strategy (sdlab's `strategies/` holds about seventy; only `kalman_lna`, with its own
`_vendored/` copies of `combined`, `lna` and the rest, is here), the rest of `sdlab/discovery/` that the closure does
not reach, the page, the server, the ladder, sdlab's tests (`tests/test_kalman_lna_*.py`) and its docs
(`docs/DISCOVERY*.md`, `OPERATIONALIZATION.md`, `docs/research/kalman_lna.md`).

**How it runs**: `run.py` beside this folder, run with ergostat's own interpreter in a process of its own. Its numpy,
scipy and numba are the optional extra `ergostat[discover]` (pyproject.toml, pinned), installed with ergostat
(`uv tool install 'ergostat[discover]'`), never at runtime. Ergostat never imports any of it: its runtime is the standard library, and
nothing under `ergostat/` outside this folder imports numpy. `ergostat/numbers/discovery.py` builds the request,
runs this as a program with a timeout, and reads its one line of JSON.

The complexity measures leave it out (`dev/bin/complexity.py`, `VENDORED`).
