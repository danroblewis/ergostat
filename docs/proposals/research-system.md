# A research system in ergostat: people, teams and projects, inferred and kept current

Status: **a plan for discussion (2026-12-15); nothing is built and nothing is decided.** It follows
[requests-as-questions.md](requests-as-questions.md): the owner's real need is an inferred, current dataset of people,
teams and projects, held by goals on its data quality, with an automated system doing the research to meet them.
This plan builds that first on public data, a large open-source project, so the same design can later be pointed at a
company's own systems.

## Why an open-source project

It has the same hard parts as the work problem, in public:

- **It changes daily**, so freshness loops have work to do.
- **Teams must be inferred** from weak signals that disagree: who commits where, who reviews whom.
- **One person has many names**: a GitHub login, several commit emails, a display name.
- **Independent truth exists**: the project publishes its own ownership files and team lists, so the accuracy goal can
  be measured. Every disagreement is either an inference error or a stale ownership file; both are findings.

Proposed: the Kubernetes organisation. Its teams are SIGs (special interest groups), listed with their leads in
`kubernetes/community` (`sigs.yaml`); its directories name approvers and reviewers in `OWNERS` files; its larger pieces
of work are KEPs (enhancement proposals) in `kubernetes/enhancements`, each with an owning SIG, a stage and a target
release. (Facts about these repositories to be checked before building.)

| At work | Here |
|---|---|
| person | contributor |
| team | SIG |
| paging on-call rotation (strongest signal) | none public; the nearest is SIG leads and OWNERS approvers, kept as **truth**, not as signals |
| commits to the team's code, reviewed by the team | commits and reviews in the directories a SIG owns |
| project | KEP, with its pull requests and issues |
| ramps and readiness reviews | KEP stages (alpha, beta, stable) and release milestones |

## Sources

All read-only, no account needed:

- **Commits**: `git clone` of the organisation's main repositories; new commits by `git fetch`.
- **Pull requests, reviews, issues, comments**: GH Archive (public hourly files of GitHub events), filtered to the
  organisation.
- **KEPs**: `kubernetes/enhancements`, each KEP's metadata file.
- **Truth**: `sigs.yaml` and `OWNERS` files. Held out: never a signal for the inference, only what it is checked
  against. Otherwise the accuracy goal would measure the inference against itself.

## The items (materializations)

```mermaid
erDiagram
    PERSON ||--o{ ACCOUNT : "is known as"
    PERSON ||--o{ MEMBERSHIP : "has"
    TEAM ||--o{ MEMBERSHIP : "has"
    TEAM ||--o{ OWNERSHIP : "owns"
    OWNERSHIP }o--|| PATH : "of"
    TEAM ||--o{ PROJECT : "runs"
    PROJECT ||--o{ CHANGE : "lands as"
    PERSON ||--o{ CHANGE : "authors or reviews"
    CHANGE }o--o{ PATH : "touches"
```

- **account**: a login or commit email, as it appears in a source.
- **person**: one human, resolved from accounts.
- **team**: a SIG.
- **membership**: person to team, a **claim** with a grade, its evidence and when it was last checked.
- **ownership**: team to a directory (path), also a claim.
- **project**: a KEP, its stage, target release, owning team, and the changes that belong to it.
- **change**: a commit or pull request, with its author, reviewers and paths.

## Claims, grades and verdicts

A membership or an ownership is never stored as a fact. It is a claim, researched by its own small loop, and ends in
one of four verdicts (from [requests-as-questions.md](requests-as-questions.md)):

| Verdict | Means | Example |
|---|---|---|
| answered | the evidence meets the required grade | 40 commits in SIG Node's directories in 90 days, 30 reviewed by people already in SIG Node |
| absent | searched every expected source; not enough evidence | active in issues, no commits or reviews anywhere |
| contested | strong evidence for two answers | reviews moved from SIG Node to SIG Storage over two months |
| blocked | a source needed cannot be read | an account that cannot be tied to a person |

**Grade** from the signals, weighted (starting guesses, later learned from how the signals agree, as in weak
supervision):

| Signal | Weight |
|---|---|
| commits in the team's paths, reviewed by team members | strong |
| reviews given on the team's paths | strong |
| pull requests merged in the team's paths | moderate |
| issues and comments with the team's labels | weak |
| leaving: no activity in the team's paths for 60 days | lowers the grade over time |

**Coverage**: whether every expected source was read for this person (commits, reviews, issues), and whether the last
searches still found anything new.

**Lifetime**: a membership is re-checked after 7 days, or at once when a new change by that person lands.

### One claim's loop

```mermaid
flowchart LR
    REQ["required grade"] --> SUM(("Σ"))
    GRADE["grade now"] --> SUM
    SUM -- "grade gap" --> CHOOSE["choose next source<br/>(controller)"]
    COVREQ["expected sources"] --> SUM2(("Σ"))
    COV["sources read"] --> SUM2
    SUM2 -- "coverage gap" --> CHOOSE
    CHOOSE -- "next search" --> SEARCH["search a source<br/>(program)"]
    SEARCH -- "evidence" --> GRADER["grade the evidence<br/>(program)"]
    GRADER --> GRADE
    SEARCH --> COV
    CHOOSE -- "stop" --> VERDICT{"verdict"}
    VERDICT --> A["answered"]
    VERDICT --> B["absent"]
    VERDICT --> C["contested"]
    VERDICT --> D["blocked"]
```

### A claim's life

```mermaid
stateDiagram-v2
    [*] --> researching: a person is seen
    researching --> answered
    researching --> absent
    researching --> contested
    researching --> blocked
    answered --> stale: lifetime passes
    absent --> stale: lifetime passes
    contested --> researching: new evidence
    blocked --> researching: source readable again
    stale --> researching: re-check
    answered --> researching: a new change by the person
```

## The goals on data quality

Group goals: each is a stock counted over the claims, held by a loop. The loops' actions are the per-claim research
loops above, started for the claims that break the goal, worst first.

| Goal | Stock | Setpoint (start) | When off, the loop... | Rung |
|---|---|---|---|---|
| identity | active accounts not tied to a person | ≤ 2% | matches commit emails, logins, names and co-activity; proposes merges | program |
| coverage | active people with no team at moderate grade or better | ≤ 5% | researches each one, most active first | program |
| freshness | memberships past their lifetime | 0 older than 1 day past due | re-checks, oldest first | program |
| conflicts | contested memberships | ≤ 10 open | gathers more evidence; past a week, lists them for the owner | program, then person |
| ownership | paths with merges in 30 days and no owning team | 0 | infers from who merges and who reviews there | program |
| projects | KEPs with recent changes not linked to them | ≤ 10% | links changes by their pull request references and paths | program |
| stability | memberships that flip back within 14 days | ≤ 2% | needs a stronger change before switching (hysteresis) | program |
| accuracy | inferred memberships that disagree with the truth files | ≤ 10% | adjusts the signal weights; lists each disagreement as a finding | program |

Accuracy is the only goal measured against something outside the inference. At work, its place is taken by the
owner's spot-checks, a few a week.

## The whole control system

```mermaid
flowchart TB
    subgraph SRC["sources (read-only)"]
        GIT["git: commits"]
        GHA["GH Archive: PRs, reviews, issues"]
        KEP["KEP metadata"]
        TRUTH["truth: sigs.yaml, OWNERS<br/>(held out)"]
    end

    subgraph REC["record"]
        EV["events<br/>(append-only)"]
    end

    subgraph ITEMS["items (materializations)"]
        ACC["account"]
        PER["person"]
        TEAM["team"]
        MEM["membership<br/>(claim)"]
        OWN["ownership<br/>(claim)"]
        PRJ["project"]
        CHG["change"]
    end

    subgraph SENSE["sensors: data quality"]
        S1["unlinked accounts"]
        S2["people with no team"]
        S3["stale claims"]
        S4["contested claims"]
        S5["unowned paths"]
        S6["disagreements with truth"]
    end

    subgraph CTRL["goals and controllers"]
        G["setpoints<br/>(the goals table)"]
        SUM(("Σ"))
        PICK["choose claims to research,<br/>worst first"]
    end

    subgraph ACT["actuators: research loops"]
        RES["per-claim research<br/>(one claim's loop)"]
        MATCH["identity matching"]
        TUNE["signal weights"]
    end

    GIT --> EV
    GHA --> EV
    KEP --> EV
    EV --> ACC
    EV --> CHG
    EV --> PRJ
    ACC --> PER
    PER --> MEM
    TEAM --> MEM
    TEAM --> OWN
    CHG --> PRJ

    ACC --> S1
    MEM --> S2
    MEM --> S3
    MEM --> S4
    OWN --> S5
    MEM --> S6
    TRUTH --> S6

    S1 --> SUM
    S2 --> SUM
    S3 --> SUM
    S4 --> SUM
    S5 --> SUM
    S6 --> SUM
    G --> SUM
    SUM -- "goals off, with the items breaking them" --> PICK
    PICK --> RES
    PICK --> MATCH
    S6 -- "disagreements" --> TUNE

    RES -- "claim researched (event)" --> EV
    MATCH -- "accounts merged (event)" --> EV
    TUNE -- "weights changed (event)" --> EV

    ARRIVE(["new commits, reviews, people<br/>(disturbance)"]) -.-> EV
    TIME(["time passing<br/>(disturbance)"]) -.-> S3
```

Read it as a textbook block diagram: the **plant** is the dataset (the items); the **sensors** count what is wrong with
it; the **goals** are the setpoints; the **controller** picks which claims to research; the **actuators** are the
research loops, which change the dataset only by recording events; the **disturbances** are new activity arriving and
time making claims stale. Nothing acts outside ergostat, so it can run with no approvals.

## The pages (text mockups, for approval later)

**Data quality**: the goals table, each with its stock over time and the items breaking it.

```
 identity    unlinked accounts       1.4%   ≤ 2%    ok
 coverage    people with no team     7.9%   ≤ 5%    off · 212 people, most active first · researching 40
 freshness   stale claims            0              ok
 conflicts   contested               14     ≤ 10    off · 4 older than a week, listed
 accuracy    disagree with truth     12%    ≤ 10%   off · 31 findings: 19 stale OWNERS, 12 inference errors
```

**A person**: their accounts, memberships with grade and verdict, the evidence behind each, and a timeline of their
changes by team.

**A team**: members by grade, the paths it owns, its projects and their stages, and its merges to main over time.

## Doing it in ergostat

Ergostat ships none of this (invariant 12); it is a model, later perhaps a library template. It uses collectors,
events, materializations, goals on stocks (`per: item` for the worst items), and small standard-library programs.
Before building, check against `docs/SPEC.md` what is missing; likely candidates: a claim's grade and verdict as
fields every page understands, goals on a fraction of items, and identity merges as events.

## Open

- Kubernetes, or a smaller organisation to start (fewer events, faster loops)?
- The required grade for "answered": one value, or per team?
- How far back to read: 90 days, or the whole history?
- arXiv/OpenAlex as the second dataset, to test the same machinery on research literature.
