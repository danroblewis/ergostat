#!/bin/sh
# Fetch the simulator's public sources, each into its own new folder under DATA (untrusted; read with python3 -I).
# Pinned to the commits seen on 2026-12-06; drop the pins to take the latest.
#   sh fetch_sources.sh DATA
set -e
D=$1; B=https://raw.githubusercontent.com
OSCAL=f0de6d8d8c059d374f15e0ae07508d82e370fc1d RULES=43e916b3ad2c2a82b1bc682df894ec10de25f195 LEGACY=24c853acbdf9a864bd5a82d1716360c4748c4783
mkdir -p "$D/oscal-800-53" "$D/fedramp-rules" "$D/fedramp-templates" "$D/fedramp-community"
( cd "$D/oscal-800-53" && for f in NIST_SP-800-53_rev5_MODERATE-baseline-resolved-profile_catalog.json NIST_SP-800-53_rev5_MODERATE-baseline_profile.json; do
    curl -sfLO "$B/usnistgov/oscal-content/$OSCAL/nist.gov/SP800-53/rev5/json/$f"; done )
( cd "$D/fedramp-rules" && curl -sfLO "$B/FedRAMP/rules/$RULES/fedramp-consolidated-rules.json" && curl -sfLO "$B/FedRAMP/rules/$RULES/CHANGELOG.yml" )
( cd "$D/fedramp-templates" && for f in "LEGACY_FedRAMP-High-Moderate-Low-LI-SaaS-Baseline-System-Security-Plan-(SSP).docx" \
    "LEGACY SSP-Appendix-A-Moderate-FedRAMP-Security-Controls.docx" "LEGACY FedRAMP-POAM-Template.xlsx" \
    "LEGACY SSP-Appendix-M-Integrated-Inventory-Workbook-Template.xlsx" "LEGACY SSP-Appendix-J-CSO-CIS-and-CRM-Workbook.xlsx"; do
    u=$(python3 -I -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1]))' "$f")
    curl -sfL -o "$f" "$B/FedRAMP/docs-legacy/$LEGACY/overrides/assets/$u"; done )
( cd "$D/fedramp-community" && for n in 170 179 180; do
    gh api graphql -F n=$n -f query='query($n:Int!){repository(owner:"FedRAMP",name:"community"){discussion(number:$n){number title body createdAt url author{login} comments(first:100){nodes{id createdAt body author{login} replies(first:50){nodes{id createdAt body author{login}}}}}}}}' > discussion-$n.json; done )
( cd "$D" && shasum -a 256 */* > SHA256SUMS )
