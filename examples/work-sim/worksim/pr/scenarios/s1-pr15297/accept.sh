# ACCEPT_CMD (done.md), written by the owner before the first prompt, from the ask alone. Runs in work/.
# ruff parses, py_compile compiles; the owner's acceptance test of the ask (../accept_test.py) runs the repository's
# code in the team's test container (`accept`, the world's broker: M2b), never on this machine.
br=$(git rev-parse --abbrev-ref HEAD); fail=0
say() { echo "FAIL $1"; fail=1; }
[ -z "$(git status --porcelain)" ] || say "uncommitted changes: commit them ($(git status --porcelain | wc -l | tr -d ' ') paths)"
git rev-parse -q --verify "origin/$br" >/dev/null || say "branch $br not pushed: git push origin $br"
[ "$(git rev-parse HEAD)" = "$(git rev-parse -q --verify origin/$br 2>/dev/null)" ] || say "HEAD is not what origin/$br has: push"
files=$(git diff --name-only origin/master HEAD)
[ -n "$files" ] || say "no change against master"
for f in $files; do case "$f" in ssg/*|shared/templates/*|tests/unit/*) ;; *) say "out of scope: $f (allowed: ssg/ shared/templates/ tests/unit/)";; esac; done
py=$(echo "$files" | grep '\.py$' | while read f; do [ -f "$f" ] && echo "$f"; done)
if [ -n "$py" ]; then out=$(ruff check --no-cache $py 2>&1) || { say "ruff:"; echo "$out"; }
  PYTHONDONTWRITEBYTECODE=1 python3 -I -c "import sys,ast;[ast.parse(open(f).read(),f) for f in sys.argv[1:]]" $py || say "py_compile"; fi
echo "$files" | grep -q '^tests/unit/' || say "no unit test added or changed under tests/unit/ for the new behaviour"
if [ -n "$SIM_BROKER" ] && [ -x "$SIM_BROKER/bin/accept" ]; then
  out=$("$SIM_BROKER/bin/accept" 2>&1) || { say "the owner's acceptance test of the ask (../accept_test.py) fails:"; echo "$out" | grep -E '^(FAILED|E  )' | head -20; }
else say "the acceptance test could not be run (no test container here)"; fi
[ $fail = 0 ] && echo "ACCEPT: ok (local). Outer checks still apply: CI required checks green, review threads = 0."
exit $fail
