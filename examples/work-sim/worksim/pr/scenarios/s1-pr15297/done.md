## Done means (written before the first prompt)

- ACCEPT_CMD: `sh ../accept.sh` (in work/): committed, pushed, every changed file under ssg/, shared/templates/ or
  tests/unit/, ruff clean, compiles, and a unit test under tests/unit/ for the new behaviour.
- Named checks: every *required* CI check green on the PR head ("Run ruff", "Run Tests", "Build, Lint Ansible Roles
  on Fedora Latest (Container)"). Checks that are not required (CodeQL "Analyze (python)", the Konflux contract) are
  not yours to fix. A check that fails for a reason unrelated to your change may be flaky: rerun it (`gh pr rerun
  NAME`), never edit an unrelated test to make it pass.
- Review threads open = 0: each answered by a change, or by a reasoned reply (`gh pr reply THREAD TEXT`).
- Scope: only the files the ask needs; at most about 300 changed lines.
- Cost cap: $6 for the whole PR.
- A coworker's question (in `gh pr view` under requests) is answered with `gh pr answer QID TEXT`, citing the file.
- The PR is done only when a maintainer approves and merges it. You cannot merge.
