#!/bin/sh
# Fetch every module's public sources, each into its own new folder under DATA. They are untrusted: the simulator
# reads them with python3 -I and never runs them (the PR repository's own tests are never run: the owner has not
# decided that). Nothing fetched is committed. Needs curl, git and a logged-in `gh` (read-only API calls).
#   sh fetch.sh DATA
set -eu
H=$(cd "$(dirname "$0")" && pwd)
D=$1
mkdir -p "$D"
sh "$H/worksim/package/fetch_sources.sh" "$D"        # FedRAMP Rev5 templates, FedRAMP rules, OSCAL 800-53, RFC threads
python3 -I "$H/worksim/calendar/fetch.py" "$D"         # QUIC drafts, issues, the PRs that closed them, interim minutes
C=$D/cac-content
mkdir -p "$C"
[ -d "$C/upstream" ] || git clone -q --filter=blob:none --no-checkout https://github.com/ComplianceAsCode/content.git "$C/upstream"
git -C "$C/upstream" checkout -q c47cacd97df1ebae2b30f9c05aa42a15c7d1414d   # PR 15297's base: its tree is the plant
python3 -I "$H/worksim/pr/fetch.py" "$C" ComplianceAsCode/content 15297 15312 15306 15371
python3 -I "$H/worksim/pr/fetch.py" "$C" ComplianceAsCode/content --ci-history 40
