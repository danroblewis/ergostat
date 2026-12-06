#!/usr/bin/env python3
"""Fetch the public history a PR scenario replays, with `gh` (read-only GitHub API calls), into DATA/pr-N/.

    python3 -I fetch.py DATA_DIR OWNER/REPO PR [PR ...]   # one folder per PR
    python3 -I fetch.py DATA_DIR OWNER/REPO --ci-history 40   # check-run conclusions on the last 40 default-branch commits

Everything fetched is public. Nothing here runs code from the repository."""
import json, subprocess, sys
from pathlib import Path


def gh(*args):
    out = subprocess.run(["gh", *args], capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(f"gh {' '.join(args)}: {out.stderr.strip()}")
    return out.stdout


def ghj(*args):
    return json.loads(gh(*args))


def pages(path):
    """A REST list endpoint, every page (gh --paginate --slurp)."""
    return [x for page in json.loads(gh("api", "--paginate", "--slurp", path)) for x in page]


def fetch_pr(data, repo, n):
    d = data / f"pr-{n}"
    d.mkdir(parents=True, exist_ok=True)
    pr = ghj("pr", "view", str(n), "-R", repo, "--json",
             "number,title,body,createdAt,mergedAt,author,baseRefName,baseRefOid,headRefOid,mergeCommit,"
             "files,reviews,comments,commits,closingIssuesReferences,labels")
    (d / "pr.json").write_text(json.dumps(pr, indent=1))
    (d / "review_comments.json").write_text(json.dumps(pages(f"repos/{repo}/pulls/{n}/comments?per_page=100"), indent=1))
    (d / "timeline.json").write_text(json.dumps(pages(f"repos/{repo}/issues/{n}/timeline?per_page=100"), indent=1))
    head = pr["headRefOid"]
    checks = ghj("api", f"repos/{repo}/commits/{head}/check-runs?per_page=100")
    (d / "checks.json").write_text(json.dumps(
        [{"name": c["name"], "conclusion": c["conclusion"], "started_at": c["started_at"],
          "completed_at": c["completed_at"], "app": (c.get("app") or {}).get("slug")} for c in checks["check_runs"]],
        indent=1))
    for i in pr.get("closingIssuesReferences") or []:
        (d / f"issue-{i['number']}.json").write_text(gh("issue", "view", str(i["number"]), "-R", repo,
                                                         "--json", "number,title,body,createdAt,comments"))
    print(f"pr-{n}: {len(pr['reviews'])} reviews, {len(checks['check_runs'])} checks -> {d}")


def ci_history(data, repo, count):
    branch = ghj("api", f"repos/{repo}")["default_branch"]
    commits = ghj("api", f"repos/{repo}/commits?sha={branch}&per_page={count}")
    rows = []
    for c in commits:
        runs = ghj("api", f"repos/{repo}/commits/{c['sha']}/check-runs?per_page=100")["check_runs"]
        for r in runs:
            rows.append({"sha": c["sha"][:10], "name": r["name"], "conclusion": r["conclusion"],
                         "started_at": r["started_at"], "completed_at": r["completed_at"]})
    (data / "ci-history.json").write_text(json.dumps(rows, indent=1))
    print(f"ci-history: {len(rows)} check runs on {len(commits)} commits of {branch}")


def main():
    data, repo, *rest = sys.argv[1:]
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    if rest[0] == "--ci-history":
        ci_history(data, repo, int(rest[1]))
    else:
        for n in rest:
            fetch_pr(data, repo, int(n))


if __name__ == "__main__":
    main()
