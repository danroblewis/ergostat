# Ad-hoc requests as questions

Status: **working notes (2026-12-15); nothing is built and nothing is decided.** From a design discussion with the owner
about the first reason ergostat exists: a loop that watches the human-in-the-loop work the owner is the human for
(requests in chat, tickets, pages), does the pre-work, and over time takes the human out of it. This file keeps the
list we arrived at; it is not yet a model or a design.

The systems are generic stand-ins: *chat* (where requests arrive), *tracker* (tickets, epics), *wiki*, *shared docs*,
*CI* (build and deploy jobs), *storage* (cloud buckets), *metrics and logs*, *paging* (alerts, on-call), *flag service*
(feature flags), *code* (repositories, pull requests), *calendar*, and a *bastion* host for production commands.

## The idea

Each kind of request is a set of **questions** to answer before acting. The questions repeat across kinds, so they are
gathered once, not once per kind. Answering is a feedback loop for one item:

- **setpoint**: the questions this request needs answered (decided by its kind);
- **measurement**: which are answered, and how well backed (authoritative, current, confirmed elsewhere, consistent);
- **error**: the questions still open or weakly answered;
- **controller**: picks the next search most likely to close one;
- **actuators**: the searches.

The target is *enough to decide the next action*, not an amount of information (decision analysis calls the stop the
value of information). "Correct" is not measurable directly, only its signs. The loop also needs a stop for "searching
no longer helps" (the last few searches found nothing new), kept apart from "answered", and saying what stays open.

The kind is an **estimate**, not a switch at the door: an answer can change it (a runbook and a customer account turn
"information" into "bastion"), which opens new questions.

## The kinds of request

As the owner described them, in short.

- **Run commands on the bastion.** Where the commands came from (which runbook); their `--help`; the related ticket;
  precedent in the tracker or chat; who did it before; what could go wrong and a rough rollback; run them and copy the
  output; resolve issues if any (a process of its own); log the output on the ticket; update or write the runbook.
- **Information.** Search the wiki, tracker, CI, chat, shared docs, storage, metrics and logs; why they ask; whether
  something is down; whether it belongs to a project; what tracker work the requester has been doing (a support case,
  project work, maintenance, an outage).
- **PTAL ("please take a look").** One entry point (a thread, a ticket, a doc). Walk everything related: epics,
  design docs, flag requests, wiki pages, people, teams, their on-call, recent pages, dashboards, monitors, SLOs and
  error budgets, current projects and OKRs, release cadence, recent commits and pull requests. Then work out why they
  asked, which kind of request it really is, and do that. Sometimes the answer is to nudge someone else.
- **Status of an ongoing process.** Identify the thing (often under-specified: "the most recent hotfix deployment"),
  whether it is running, done, or scheduled for later; mostly CI and the wiki.
- **Documentation.** A wiki search; they ask for the owner's authoritative answer, so keep a refined list of answers
  to common questions, tie wiki pages to them, and make them findable without asking.
- **Rules and policy.** A documentation search, plus where the policy is written in code. Could be solved by letting
  people simulate an action.
- **Readiness review meetings.** Find the review ticket or the project's epic; run the review automation if it has not
  run; check how complete the review ticket is; check the flags are listed on it and how they are implemented in code;
  schedule the meeting.
- **Feature flag ramp approval.** Usually from a ticket, sometimes a flag-service link. Current ramp levels in each
  production environment; the intended level; the readiness review done; the ramp on the schedule agreed there; the
  right approvals; the flag's implementation in code; the owning team's on-call; their SLOs, availability and error
  budget; maintenance windows and deploy freezes; time since the last ramp (bake time). Together: a risk assessment.

## Three things the list mixes

A control system keeps these apart:

- **Questions**, answered by looking (sensing). Below.
- **Actions**, which change something (valves): run the commands and copy the output; log on the ticket; create a
  ticket; schedule the meeting; run the review automation; reply; nudge someone; start resolving an issue (a new item).
- **Improvements**, which reduce future requests (for the group loops, later): refine the authoritative answers; make
  docs findable; write or update runbooks; let people simulate a policy.

## The questions

**A. The request**
- A1 What exactly is asked (vague references resolved to specific things)
- A2 Why they ask: support case, project, maintenance, outage
- A3 What the requester has been working on (their tickets and threads)

**B. Linked work**
- B1 The ticket this is about
- B2 The epic, project and design docs
- B3 The readiness review, and how complete it is
- B4 The feature flags involved, and whether they are listed on the ticket

**C. People**
- C1 The owning team
- C2 Who is on call for it
- C3 Who has done this before
- C4 Who approved it, and who should have
- C5 Who needs a nudge

**D. Live state**
- D1 Is something down (recent pages, incidents)
- D2 The process's state (running, done, scheduled) and where that state lives
- D3 Current and intended ramp levels, per environment
- D4 The team's SLOs, availability, error budget
- D5 Maintenance windows and deploy freezes now
- D6 Time since the last change (bake time)
- D7 The team's recent commits, pull requests, release cadence
- D8 The team's dashboards and monitors

**E. Procedure and policy**
- E1 The runbook the commands come from
- E2 What the commands do (`--help`)
- E3 Precedent: has this been done before
- E4 The rules that apply, in docs and in code
- E5 The authoritative doc answer to this question
- E6 How it is implemented in code (flags, policy)
- E7 The ramp schedule agreed in the readiness review

**F. Judgement**
- F1 What could go wrong; how to roll back
- F2 The overall risk (computed from other answers)
- F3 The team's current projects, OKRs, priorities

## Which kinds need which

● always, ○ sometimes.

| | bastion | info | PTAL | status | docs | rules | readiness | ramp |
|---|---|---|---|---|---|---|---|---|
| A1 what exactly | ● | ● | ● | ● | ● | ● | ● | ● |
| A2 why asking | ○ | ● | ● | ○ |  |  |  |  |
| A3 requester's work | ○ | ● | ● | ○ |  |  |  |  |
| B1 ticket | ● | ○ | ● | ○ |  |  | ● | ● |
| B2 epic, design docs |  | ○ | ● |  |  |  | ● | ○ |
| B3 readiness review |  |  | ○ |  |  |  | ● | ● |
| B4 flags listed |  |  | ○ |  |  |  | ● | ● |
| C1 owning team |  | ○ | ● | ○ |  |  | ○ | ● |
| C2 on call |  |  | ● |  |  |  |  | ● |
| C3 done before by | ● |  |  |  |  |  |  |  |
| C4 approvals | ○ |  |  |  |  |  |  | ● |
| C5 who to nudge |  |  | ● | ○ |  |  |  |  |
| D1 something down |  | ● | ● | ○ |  |  |  | ○ |
| D2 process state |  | ○ | ○ | ● |  |  |  |  |
| D3 ramp levels |  |  | ○ |  |  |  |  | ● |
| D4 SLO, error budget |  |  | ● |  |  |  |  | ● |
| D5 windows, freezes | ○ |  |  | ○ |  |  |  | ● |
| D6 bake time |  |  |  |  |  |  |  | ● |
| D7 commits, cadence |  |  | ● | ○ |  |  |  |  |
| D8 dashboards |  |  | ● |  |  |  |  | ○ |
| E1 runbook | ● |  |  |  |  |  |  |  |
| E2 what commands do | ● |  |  |  |  |  |  |  |
| E3 precedent | ● |  |  |  |  |  |  | ○ |
| E4 policy | ○ |  |  |  |  | ● |  | ○ |
| E5 authoritative doc |  | ● |  |  | ● | ● |  |  |
| E6 code implementation |  |  |  |  |  | ● | ● | ● |
| E7 agreed schedule |  |  |  |  |  |  |  | ● |
| F1 rollback | ● |  |  |  |  |  |  | ● |
| F2 risk | ○ |  |  |  |  |  |  | ● |
| F3 team priorities |  | ○ | ● |  |  |  |  |  |

## What the table shows

- **Most questions are "find X related to Y"**: ticket → epic → design doc → flags → team → on-call → pages → SLOs →
  OKRs → commits. They are walks over one graph of the company's information. PTAL walks the whole neighbourhood of its
  entry point; the other kinds walk part of it.
- **One context graph per request, questions as queries over it.** An answer found for one request ("who is on call for
  team X") stays answered for the next request that touches team X, until it is stale. That is where the duplicated
  work goes.
- **Some answers are computed from others.** F2 (risk) takes D3–D6, E7, C4, B3 and F1: a block whose inputs are other
  answers, with its own target (every input answered, recent enough).
- **The ramp is the most complete control loop**: many live inputs, a computed risk, a decision.

## The owner's goals in this work

Drafted in the same discussion, for the owner to correct. *Item*: judged on each request; *group*: over many requests
or over time. The kinds of goal: **reach** (a condition each item reaches once), **never/always** (a constraint never
traded), **hold** (a level within a limit), **improve** (a trend), **balance** (two goals traded against each other).
Ergostat's goals today are mostly *hold*; `per: item` covers some *reach*; *improve* and *balance* do not exist as goals.

1. **Requests get resolved.** The problem behind each goes away (item, reach); nobody asks twice (item, never); no
   request sits without moving (item, hold); each kind resolves in its usual time (group, hold).
2. **Production stays safe and auditable.** No production command without a ticket and a justified reason; nothing
   touches customer accounts without consent; commands come from a runbook or the difference is recorded; every
   command's output is on its ticket; nothing sent or run through a valve not granted (all item, never/always).
3. **Answers are good.** Cited, current, authoritative (item, reach); status from where it lives (item, reach);
   proposals accepted unchanged (group, hold then raise); the kind guessed right (group, hold then raise).
4. **The owner's time.** Pre-work done before they look (item, reach); minutes per request down (group, improve); no
   one needs to contact them directly (group, improve); interrupts leave room for projects (group, balance).
5. **Fewer human steps (the ladder).** Fewer steps per request need the owner; valves granted when a step's record
   earns it; repeated requests automated or designed out; cost per request reasonable (group).
6. **The organisation needs fewer requests.** Every piece of work has a ticket; epics have tickets and milestones;
   repeated command requests have runbooks; docs are findable; managers see project status without asking in chat;
   obligations are met on time; priorities are set explicitly (group).
7. **The work itself.** Flag ramps go up while health holds and back off when it does not (item, hold: the most
   classical loop here); readiness reviews happen before launch (item, reach); toil stays under a cap (group, hold).

Where they conflict: speed against safety (2 wins); automation against consent; answering each request against fixing
why it is asked (1 against 6); interrupts against projects.

## States of one request

The loop never waits for the owner: it works until only steps it may not take remain, and holds a proposal (prepared
commands, a draft reply, a ticket's text). The human-in-the-loop points are exactly the valves not yet granted; granting
them one at a time is the ladder.

| State | Means |
|---|---|
| working | some step can still reduce what is missing |
| waiting on a valve | only steps it may not take remain; a proposal is ready |
| waiting on the world | it acted, and watches for the effect |
| resolved | the problem is gone, by the owner, the loop, or something else |
| obsolete | enough time passed that it stopped mattering |

There is no "abandoned"; a request long in the first three states is the warning. Resolution is judged by rule or
statistics, not by the owner.

## Open

- The rung of each question: which a program can answer, which need AI.
- What "problem gone" is, per kind (and per runbook for the bastion).
- The order valves are granted in.
- Related: [at-work.md](at-work.md) (proposals from the 2026-12-06 pilots, notably
  [a block that waits for evidence](wait-for-evidence.md)), [knowledge-graph.md](knowledge-graph.md).
