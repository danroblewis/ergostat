#!/usr/bin/env python3
"""Fetch the public sources of the whole-job simulator's seed scenario (W1, "the review week").

Everything is public: quicwg/base-drafts (issues, the PRs that closed them, their patches, the drafts at the base
commit and at each PR's base), quicwg/wg-materials (the Feb 2020 interim minutes), FedRAMP/rules (consolidated rules
JSON and CHANGELOG), usnistgov/oscal-content (800-53 Rev5 Moderate resolved catalog). Each source lands in its own new
folder under DATA (argv[1]); nothing here executes downloaded content. Uses `gh` (any logged-in account; read-only).

    python3 -I fetch.py DATA
"""

import json
import subprocess
import sys
from pathlib import Path

REPO = "quicwg/base-drafts"
BASE = "6c011b9efad2b5511d28f4bca2b6300505cc3af0"  # last commit before 2020-01-13: the plant's revision
WINDOW = "2020-01-13..2020-02-21"
DRAFTS = ["transport", "tls", "recovery", "http", "qpack", "invariants"]
MINUTES_ISSUES = [3294, 3126, 3215, 3333, 3373, 3332, 3216, 3348, 3304, 3350, 2923, 3161, 3335, 3078, 3094, 3259,
                  3272, 2223]

ISSUE_FIELDS = """number title body createdAt closedAt stateReason author{login} labels(first:10){nodes{name}}
 comments(first:40){totalCount nodes{author{login} createdAt body}}
 timelineItems(first:30,itemTypes:[CLOSED_EVENT,CROSS_REFERENCED_EVENT]){nodes{__typename
  ... on ClosedEvent{createdAt closer{__typename ... on PullRequest{number mergedAt} ... on Commit{oid}}}
  ... on CrossReferencedEvent{source{__typename ... on PullRequest{number merged mergedAt baseRefOid}}}}}"""


def gh(*args: str, raw: bool = False) -> str:
    cmd = ["gh", "api", *args]
    if raw:
        cmd += ["-H", "Accept: application/vnd.github.raw"]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def graphql(query: str, **vars_: str) -> dict:
    args = ["graphql", "-f", f"query={query}"]
    for k, v in vars_.items():
        args += ["-F", f"{k}={v}"]
    return json.loads(gh(*args))["data"]


def search_issues(q: str) -> list[dict]:
    out, after = [], None
    query = ("query($q:String!,$after:String){search(query:$q,type:ISSUE,first:50,after:$after){pageInfo{hasNextPage "
             "endCursor} nodes{... on Issue{" + ISSUE_FIELDS + "}}}}")
    while True:
        v = {"q": q} | ({"after": after} if after else {})
        d = graphql(query, **v)["search"]
        out += [n for n in d["nodes"] if n]
        if not d["pageInfo"]["hasNextPage"]:
            return out
        after = d["pageInfo"]["endCursor"]


def one_issue(n: int) -> dict:
    q = "query($n:Int!){repository(owner:\"quicwg\",name:\"base-drafts\"){issue(number:$n){" + ISSUE_FIELDS + "}}}"
    return graphql(q, n=str(n))["repository"]["issue"]


def main() -> None:
    data = Path(sys.argv[1]).resolve()
    issues_dir, prs_dir, plant_dir, min_dir, fr_dir, oscal_dir = (
        data / f"whole-{x}" for x in ("quic-issues", "quic-prs", "quic-drafts", "quic-minutes", "fedramp-rules",
                                      "oscal"))
    for d in (issues_dir, prs_dir, plant_dir, min_dir, fr_dir, oscal_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. issues: the window, plus those the interim discussed
    issues = {i["number"]: i for i in search_issues(f"repo:{REPO} is:issue created:{WINDOW}")}
    for n in MINUTES_ISSUES:
        if n not in issues:
            issues[n] = one_issue(n)
    (issues_dir / "issues.json").write_text(json.dumps(sorted(issues.values(), key=lambda i: i["number"]), indent=1))
    print("issues", len(issues))

    # 2. the PRs that closed them or were cross-referenced and merged: files, patches, base
    prs = set()
    for i in issues.values():
        for t in i["timelineItems"]["nodes"]:
            if t["__typename"] == "ClosedEvent" and (t.get("closer") or {}).get("__typename") == "PullRequest":
                prs.add(t["closer"]["number"])
            if t["__typename"] == "CrossReferencedEvent" and (t.get("source") or {}).get("merged"):
                prs.add(t["source"]["number"])
    for n in sorted(prs):
        f = prs_dir / f"pr-{n}.json"
        if f.exists():
            continue
        pr = json.loads(gh(f"repos/{REPO}/pulls/{n}"))
        files = json.loads(gh(f"repos/{REPO}/pulls/{n}/files?per_page=100"))
        f.write_text(json.dumps({"number": n, "title": pr["title"], "body": pr["body"], "merged_at": pr["merged_at"],
                                 "created_at": pr["created_at"], "base_sha": pr["base"]["sha"],
                                 "user": pr["user"]["login"],
                                 "files": [{"filename": x["filename"], "patch": x.get("patch", "")} for x in files]},
                                indent=1))
    print("prs", len(prs))

    # 3. the drafts at the plant revision, and at each PR's base (for mapping hunks to headings)
    shas = {BASE} | {json.loads(p.read_text())["base_sha"] for p in prs_dir.glob("pr-*.json")}
    for sha in sorted(shas):
        for name in DRAFTS:
            f = plant_dir / sha / f"draft-ietf-quic-{name}.md"
            if f.exists():
                continue
            f.parent.mkdir(parents=True, exist_ok=True)
            try:
                f.write_text(gh(f"repos/{REPO}/contents/draft-ietf-quic-{name}.md?ref={sha}", raw=True))
            except subprocess.CalledProcessError:
                pass
    print("draft revisions", len(shas))

    # 4. the interim minutes (a real meeting with per-issue outcomes)
    (min_dir / "interim-20-02-minutes.md").write_text(
        gh("repos/quicwg/wg-materials/contents/interim-20-02/minutes.md", raw=True))

    # 5. FedRAMP rules (research questions) and the 800-53 Moderate catalog (the ODP plant, stage B)
    for name in ("fedramp-consolidated-rules.json", "CHANGELOG.yml"):
        (fr_dir / name).write_text(gh(f"repos/FedRAMP/rules/contents/{name}", raw=True))
    cat = "nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_MODERATE-baseline-resolved-profile_catalog.json"
    (oscal_dir / Path(cat).name).write_text(gh(f"repos/usnistgov/oscal-content/contents/{cat}", raw=True))
    print("done")


if __name__ == "__main__":
    main()
