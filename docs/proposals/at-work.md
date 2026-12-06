# Ergostat at work: the proposals the pilots need, in order

Status: **an index of proposals for the owner (2026-12-06); none is built.** It comes from an expert panel and two
pilots on public material, run on 2026-12-06:

- **A comment ledger with a verified "applied".** NIST SP 800-63-4 public comments, AI off.
- **Pull-request side tasks that stop only when done.** Two public ComplianceAsCode PRs, three arms.

Both loops worked in ergostat, but did not beat a plain script: a CSV ledger with a 50-line verifier, or a Stop hook
with a 52-line watcher. Ergostat earns its place with many items over weeks. These gaps are what stand in the way.

## The order

Ranked by what unblocks the two use cases, the comment ledger (L) and pull requests (P). Each proposal is one file:
the job, the gap with file pointers, a design, alternatives, and what it would make worse.

| # | Proposal | Unblocks | Why this place |
|---|---|---|---|
| 1 | [A block that waits for evidence](wait-for-evidence.md) | L (and P) | Verification is "wait until the plant shows it". Without it, every claim made before the next revision is a dead letter (22 in the pilot), and the verifier must be a hand-written sweep. It is the central case for the ledger. |
| 2 | [A resident's stop-check](resident-stop-check.md) | P | The pilot's one owner intervention: a resident's turn ended unpushed, and `--restricted` lets no Stop hook reach it. It is small, and it also gives the "turn ended unchanged" sensor. |
| 3 | [One Inbox decision per item](inbox-per-item.md) | L | Without it, the Inbox says one decision waits while 67 do, and the owner decides in the spreadsheet. |
| 4 | [Local text by reference](local-text-reference.md) | L (and P) | Lets the owner decide on the page while the record stays reference-only. It makes 3 usable, and it is what lets the PR collector store hashes, not thread text. |
| 5 | [The pull-request example](pr-example.md) | P | The `pr` template, the gh collector, and push, reply and rerun valves. It needs 2, and should use 4. Until then, the plain hook and watcher is the advice. |
| 6 | [Ramp setpoints](ramp-setpoints.md) | L (readiness) | "Needed rate ≤ measured rate" by a due date. It matters once the ledger runs over weeks, and it needs goal timing on the run's clock (stated in the proposal). |

**The order of building, if the owner approves:** 1 and 2 are independent and can be built side by side. 3 before 4,
since 4 is shown on 3's entries. 5 after 2. 6 last.

## Not proposals: bugs, fixed separately

These break a stated rule, so they are fixed as bugs, not proposed:

- **A person who acts through files is shown as "has never run"** (`ergostat/stuck.py`). This breaks "something not
  broken is never shown as failing".
- **"Waiting on owner: <reason>" never reaches the Inbox** (`ergostat/resident/wrapper.py`). It matches only an exact
  `owner`/`you`, so "the Inbox says what waits on the owner" fails.
- **`check` does not warn about a fold that compares `item.state`**, which loops while the item is leased (142 bounces
  in the pilot).
- **A claim check races polled sensors** (`ergostat/claims/checks.py`): a true claim was marked contradicted.
- **Page errors:** item cost shown twice, $0 on Agents group rows, `why` telling the owner to fake `pr.pushed`, and
  "Likely next" for a sendback state.

## Left out on purpose

- **A world or replay clock for stall rules.** It is needed by 6 and by any bench of these loops. It is named there,
  not proposed here, because modelling and the benches need it more widely than at-work does.
- **The simulator bench** (a package, a PR module and a calendar replay on one engine). It is roadmap work, not a gap
  in the product, and it waits on the owner's decision whether it joins the modelling benches.
- **The work-install items** (an endpoint wrapper, a pinned install, 24 h runs that stay fast). These concern the
  install, not the model.
