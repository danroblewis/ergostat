# Who is on which team: one research question per person, answered the ACH way

The plans are [docs/proposals/research-system.md](../../docs/proposals/research-system.md) (a dataset held to goals on
its quality) and [docs/proposals/research-as-control.md](../../docs/proposals/research-as-control.md) ("People and
teams"). Kubernetes stands in for a company: its contributors are the people, its SIGs (special interest groups) the
teams, its enhancement proposals (KEPs) the projects. Nobody keeps an exact list of who is on which team, so it is
inferred from what people do.

Each person is a **research question**: *which team is this person on?* Its **hypotheses** are every team some
evidence names, and "on none". Its **documents** are the KEPs they wrote or reviewed, the code their pull requests
changed, and the team labels on their pull requests. Each **cell** is mechanical: a piece of evidence is consistent
with the team it names and inconsistent with every other hypothesis. The hypotheses are ranked by Heuer's
inconsistency count (as in [examples/crab-kb](../crab-kb/README.md)); the **margin** is how far the runner-up is behind
the leader. While a person is under the bar and has **leads** left (lookups that could separate the top two), the
system makes the most valuable lead, ranks again, and so on, until the person reaches a **verdict**.

## The programs: one thing each

Every program in `bin/` reads or looks up **one thing** and prints what it found as events. None loops over items,
retries, sleeps or decides what comes next (the iteration is `git`'s, `jq`'s and `awk`'s, or ergostat's: a run per
item). What to read, when, and what the evidence adds up to is the model's.

| Program | What it does | Run |
|---|---|---|
| `list-prs` | lists the pull requests merged since its last look (git) | every 10 min |
| `list-keps` | lists every KEP and the version of its `kep.yaml` (git) | every hour |
| `list-truth` | lists the project's own team lists, `OWNERS_ALIASES`, each login in the calibration or the test half (held out: see *Accuracy*) | daily |
| `read-pr` | one pull request: the part of the code its merge changed most, and the email on its last commit | per PR |
| `read-kep` | one KEP: its team, stage, milestone, last change (git), authors and reviewers; each author and reviewer a dated piece of evidence | per KEP, again when it changes |
| `rank` | one person: the ACH arithmetic over their evidence, weighted by the measured weights and halved for every half-life of its age; the leader, the runner-up, the margin, and each team's cells | per person, when their evidence, the weights or the clock make it out of date |
| `pr-labels` | one lead: the team labels on one pull request (GitHub); gives it back uncounted when GitHub does not answer | per lead, most valuable first |
| `commit-author` | whose GitHub says one email is (GitHub) | per email seen with two logins |
| `tick` | says what every verdict shares now: the time, whether GitHub answers, the bar, the measured weights | every 5 min |
| `fetch` | one HTTP GET, through a cache in `data/http-cache` (a URL fetched again only after a day) | used by the GitHub lookups |
| `fetch-limit` | whether GitHub's hourly limit for this client has anything left (asked live) | every 2 min |

Two rules turn pull requests into evidence without a program (`type: emit` blocks):

- **credit-area**: a pull request by someone who wrote KEPs counts toward the team they wrote **the most** KEPs for
  owning the area it changed (none when two teams tie). An area's owner is the team with the most such pull requests.
- **credit-member**: a pull request that changed an area T owns is a piece of evidence its author is on T.

## The data

Everything is folded from events (invariant 10): the record is the only store.

| Materialization | One item is | Key |
|---|---|---|
| `contributor` | a person, and the question "which team?": their evidence, leader, runner-up, margin, leads left, and verdict (its state) | login |
| `membership` | a hypothesis: person P is on team T; its cells (each kind of evidence and what it counts for now), its support, inconsistency and rank | login/team |
| `pr` | a merged pull request: its author, area and email; a **lead** while its author is being researched and its labels are unread, valued `1 / (margin + 0.5)` | `pr/NUMBER` |
| `kep` | a KEP: team, stage, milestone, last change; `stale` when its `kep.yaml` changed since it was read | `kep/NAME` |
| `team` | a team: its KEPs, their authors and reviewers, the people whose pull requests changed code it owns, the people it now leads for, its areas | team |
| `area` | a part of the code and the team inferred to own it, with the counts behind it | path |
| `account` | an email and the login it belongs to: linked, contested, resolved or absent | email |
| `truth` | the project's own team lists, held out, each login in the calibration or the test half | `truth/login/alias` |

### The verdicts (a person's states)

| State | When |
|---|---|
| `open` | not ranked yet |
| `researching` | under the bar, with leads left (pull requests whose labels are unread) |
| `blocked` | the same, but GitHub's hourly limit is spent: the leads wait and spend no attempt |
| `answered` | the leader's margin is at the bar or over it |
| `contested` | under the bar and nothing left to look up: the top two (a team and another, or a team and "on none") too close to call |
| `absent` | no evidence for any team, and nothing left to look up |

### The weights are measured, not chosen

What each kind of evidence is worth (its diagnosticity) is an auxiliary read by SQL from the record: on the
**calibration half** of the held-out team lists, the share of the person-team cells holding that kind whose team the
lists name (Laplace-smoothed), as log-odds over the prior (the share of all person-team pairs the lists name). Six
kinds: one KEP written for the team, two or more, reviewing its KEPs, its label on a pull request, one or two pull
requests into code it owns, three or more. `rank` reads them as `${aux.w-...}`; when one moves by 0.1 the `tick`
says so and every person is ranked again. So the margin is in log-odds: a margin of 1.4 says the leader is about four
times as likely as the runner-up.

### Evidence fades

Every piece of evidence is dated (a KEP by the last change to its file, a pull request by its merge) and counts half
as much for every `half-life` (a year) of its age. A ranking is worked out again at least daily (`recheck`), so a
person who moved teams drifts under the bar, back to `researching`, and their newer pull requests become leads.

## The goals

| Goal | Holds | When off |
|---|---|---|
| `prs-read-in` | pull requests not read ≤ 0 | `read-pr` reads them |
| `keps-read-in` | KEPs not read ≤ 0 | `read-kep` reads them, and re-reads a KEP whose file changed |
| `ranked-in` | people whose ranking is out of date (new evidence, new weights, or a day old) ≤ 0 | `rank` ranks them |
| `settle` | active people (a pull request merged in the window) without a verdict ≤ 5% | `research-labels` makes the most valuable lead: the labels on one pull request of the person whose top two are closest |
| `identity` | emails seen with two logins and not researched ≤ 2% | `research-login` asks GitHub whose each is: **resolved**, or **absent** |
| `contested` | active people contested ≤ 10 | the owner (a person block) decides |
| `accuracy` | of the **test half**'s answered people, the share whose leader the lists do not name ≤ 15% | `adapt` steps the **bar**, the margin an answer needs |

The research waits when GitHub's limit is spent: `github-up` reads 0, the research blocks take nothing new
(`faults: {healthy: stock.github-up}`), and the people waiting on a lead read `blocked`.

**Accuracy** is measured against something outside the inference: `OWNERS_ALIASES`, which the inference never reads.
Its logins are split in two halves by their characters; the calibration half sets the weights, the test half only
the accuracy goal. Its loop moves the bar: more disagreement raises it (only a clearer lead counts as an answer),
which leaves more people unsettled. The two goals pull against each other, and the bar settles where both can be met,
or shows that they cannot.

## Running it

Needs `git`, `jq` and VictoriaMetrics. The data is cloned once into `data/` (ignored by git):

```bash
mkdir -p data && cd data
git clone --filter=blob:none --no-checkout --shallow-since=<90 days ago> https://github.com/kubernetes/kubernetes.git
git clone --filter=blob:none --sparse https://github.com/kubernetes/enhancements.git
(cd enhancements && git sparse-checkout set --no-cone '/keps/**/kep.yaml')
cd .. && ergostat check && ergostat run
```

(The KEP clone keeps its history, without file contents: about 11 MB. `read-kep` dates each KEP by its last commit.)
GitHub answers 60 requests an hour to a client with no token, so the research goes at that pace; the cache keeps each
answer a day. Set `GITHUB_TOKEN` to go faster.

## What a run showed

Run on 2026-12-15 from 03:42 to 05:45 (and left running) against the last 90 days of Kubernetes: 1,012 merged pull
requests, 687 KEPs, 902 people, 297 entries in the project's own lists (142 people: 73 calibration, 69 test). No AI;
$0. GitHub's limit (60 an hour, no token) was open twice, 04:21 and 05:22; 158 pull requests' labels were read in all
(the cache answered some of them), each the most valuable lead at the time.

**The verdicts at 05:45** (all 902 people; in brackets the 247 active, with a pull request merged in the window):
answered 367 (198), contested 516 (30), blocked 19 (19), researching 0, absent 0, open 0. The `settle` goal reads 7.7%
of active people without a verdict (setpoint 5%: the 19 waiting on GitHub's next hour); `ranked-in`, `prs-read-in`,
`keps-read-in`, `identity` and `accuracy` are met; `contested` (30 active people, setpoint 10) waits on the owner.
Most of the 516 contested are KEP authors and reviewers with no pull request in the window, whose evidence is a few
years old: under the bar between a team and "on none", with nothing left to look up.

**What the evidence is worth, measured** on the calibration half (log-odds over a prior of 0.057): two KEPs or more
for a team 3.24, three pull requests or more into code it owns 2.70, one KEP 2.25, reviewing its KEPs 2.18, its label
on a pull request 2.12, one or two pull requests into its code 1.95.

**Accuracy against the held-out lists, before and after.** Before (the model as it was at 03:20: one bar on a
hand-weighted score, each person's last KEP's team crediting code areas), on the same test half: 41 of 69 people had a
strongest team over the bar, and the lists name it for 29 (71%; 76% over both halves). After: 30 of the test half are
answered and the lists name the leader for 26 (**87%**; the accuracy loop holds the bar at 1.50 to keep disagreement
at or under 15%). The margin is what says how far to trust an answer, on the test half at 05:26:

| Margin (log-odds) | People | Leader named by the lists |
|---|---|---|
| 3 or more | 12 | 11 |
| 2 to 3 | 10 | 9 |
| 1.4 to 2 | 14 | 9 |
| 0.7 to 1.4 | 9 | 7 |
| under 0.7 | 12 | 3 |

Over every person with a leader (answered or not), the lists name it for 39 of 57 in the test half (68%): about what
the old model's strongest team scored. The gain is in knowing which answers to trust, not in a better guess for all.

**The area fix.** `staging/src/k8s.io/apiserver` had gone to sig-instrumentation (143 pull requests, one prolific
author whose last KEP was theirs); credited by the team each author wrote the most KEPs for it is sig-api-machinery's
(176 to sig-node's 11). Other areas: `pkg/kubelet` sig-node (41), `pkg/scheduler` sig-scheduling,
`staging/src/k8s.io/kubectl` sig-cli, `pkg/proxy` sig-network, `cmd/kubeadm` sig-cluster-lifecycle.

**People** (the cells are each kind of evidence and what it counts for now, weighted and decayed):

- `ndixita`, **answered sig-node**, margin 5.41 over sig-scheduling: for sig-node, two KEPs or more 2.81, three pull
  requests or more into its code 2.58, reviewing its KEPs 1.88; for sig-scheduling one pull request into its code 1.85.
  The lists name sig-node.
- `serathius`, **answered sig-api-machinery**, margin 5.33 over sig-instrumentation (KEPs 1.42, reviews 0.96) and
  sig-etcd: two KEPs or more 3.07, three pull requests or more into `staging/src/k8s.io/apiserver` and other
  api-machinery code 2.57, reviews 2.07. The lists name sig-instrumentation: a wrong answer with a wide margin, the
  kind the accuracy loop counts.
- `jdzikowski`, **answered sig-scheduling** after research: three pull requests or more into code each of
  sig-scheduling, sig-node and sig-storage own (2.44, 2.50, 2.55: a tie), then 17 labels read, sig-scheduling's on
  most of them (2.01 against sig-node's 0.23): margin 1.72, over the bar.
- `thc1006`, **contested** between sig-node and sig-api-machinery, margin 0.81: pull requests into code each owns
  (2.49, 2.54), and 17 labels read, sig-node's on more (1.18 against 0.32). No lead left: it goes to the owner.

**The team view** (`team` items): sig-api-machinery has 87 KEPs, 68 authors, 71 people whose pull requests changed
code it owns, 408 such pull requests, and leads for 78 people; sig-node 139 KEPs, 326 pull requests, leads for 261;
sig-scheduling 59, 124, 69; sig-storage 69, 52, 72; sig-network 62, 19, 71. Answered people by leader: sig-node 186,
sig-scheduling 48, sig-api-machinery 45, sig-storage 28, sig-cli 15, sig-auth 14. Of the answered people the lists can
check, sig-node's are right 21 times of 25, sig-storage's 6 of 6, sig-scheduling's 9 of 13, sig-api-machinery's 5 of 10.

### What did not work, or not yet

- **sig-node is too big.** It owns 28 areas, among them `vendor/golang.org`, `vendor/github.com`, `.go-version` and
  `test/e2e`, because its KEP authors bump dependencies and touch shared tests; anyone who does the same is credited to
  it. Two levels of path is too coarse for shared trees; the directories' own `OWNERS` files (`labels: sig/...`) would
  be a better area owner, and are not read.
- **The first research burst made dead letters.** When GitHub's limit ran out mid-burst, the highest-value lead was
  retried at once, three times in a second, before `github-up` (read every 2 minutes then) said so: 37 leads went dead
  and were redriven by hand (`ergostat lease ITEM --redrive`). `pr-labels` and `commit-author` now give the item back
  uncounted, put off 5 minutes, when GitHub does not answer, and `github-up` is read every 30 s. The second burst ended
  with no dead letter.
- **The bar wound up.** The first `adapt:` gain (-5, stepping each minute) raised the bar from 1.4 to 2.95 in five
  minutes, before the 10-minute tick could carry the new bar to anyone; gain -1 and a 5-minute tick settled it.
- **Leads on one person.** The first lead value (`1 / (margin + 0.5)`) kept choosing the same person while their top
  two stayed tied, 17 labels in a row, each adding the same presence of the same two teams. A label now counts by the
  share of their read pull requests that carry it, and a lead's value is divided by 1 + the labels already read.
- The test half is small (30 answered people): one person moves the disagreement by 3%, so the bar moves on noise.
- The half-life (a year) is chosen, not measured; `commit-author` resolves identities but is no lead for teams.

### What ergostat lacked

- **A materialization cannot read a live setting**, so a verdict that depends on the bar the accuracy loop sets cannot
  be a computed state. The `tick` program carries the bar (and the time, GitHub's state and the measured weights) to
  every person as a broadcast event every 5 minutes: it works, but a state lags the bar by up to 5 minutes, and that lag
  is what wound the integral up.
- **Nothing re-ranks when the measured weights move.** The tick carries the weights rounded to 0.1, and a person whose
  ranking used other weights is due again: all 902 are ranked again each time one weight crosses a step.
- **A failing run spends attempts until the health sensor next reads.** The faults gate needs a reading to know the
  source is down; until then a fast-failing queue burns its best items' attempts in a second.
- `item()` fields (a lead, its value) are not in the SQL views, so the leads wanted cannot be counted as a stock.

## Running it, the live copy

The run above is in `ERGOSTAT_HOME=/private/tmp/claude-501/s/228137683527/scratchpad/k8s/home` with its own
VictoriaMetrics on 127.0.0.1:18931, its page on port 8978. Stop it with `ergostat run --stop` under that home.
