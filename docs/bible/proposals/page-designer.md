# Proposal: a page designer in modelling

> **Status: PROPOSED (for the owner's decision), 2026-11-30.** A document only; nothing here is built. It adds no
> component and no data shape to the Bible. It proposes one AI block in the modelling template, one new kind of model
> change (a page), a few keys, and additions to the one page guide, DESIGNING-PAGES.md.

The owner, 2026-11-30: *"it might be good to have a system where an AI agent can help design the queries and charts,
maybe make it part of the modelling system because these would be written as yaml anyway. Especially if the AI agent
had a description of what questions the pages should answer, what user flows are likely, what human users would want
to know, what above-the-fold means, advice on how to structure visual data, and other good design rules, then a user
would review and approve a new panel definition and new dashboards. I think that a framework that would work best for
AI would also work well for humans."*

And: *"Grafana's UI is very nice because you can make a query and change the chart type ... your query would get
rendered in some way by every chart type ... you would continue adjusting it until it looks good."*

## 1. What it is

A **page designer**: a block of the modelling template that drafts pages as YAML and proposes them to the owner, the
way the drafter drafts materializations today.

- **Its rung.** It starts as an AI agent (rung 1), `type: ai`, like the drafter and the reviewer. Section 3 says which
  parts move down the ladder.
- **Present only when turned on** (invariant 12). It is off by default. It runs only with `ai: true` and a new
  parameter `pages:` set (`ask`, only when the owner asks on a page; or `auto`, built 2026-12-01: section 6b). Every call spends from
  `ai-daily`, modelling's one AI cap, and none starts past it. `model:` chooses its model, as for every other part.

  ```yaml
  uses:
    modelling:
      use: modelling
      with: {ai: true, ai-daily: 10, pages: ask}      # off | ask | auto (true, on: ask; all: auto)
  ```

- **Its goal and what measures it.** A new stock, `unanswered-questions`: the questions the project's pages say they
  answer, less those a panel actually answers (its query answers without error, in a shape its component draws, and
  its caption says the answer or "not measurable yet"). A new goal, `pages-answer`, keeps it at 0. A program counts it
  (rung 4), so the measure itself is not AI.
- **What it drafts, all as YAML the owner already writes:**
  - a page at any of the Save levels the page editor has: **for this one** (an owner's dashboard, or one
    materialization's list), **for every such page in the project** (`pages:` in the main `ergostat.yaml`, commit
    2ffc67603), and **the item level** (a materialization's items, in progress);
  - a new dashboard (`dashboards:`, with `nav: true` if asked);
  - a panel: a query, a Bible component and its `draw:` options.

  It never writes a component, a shape, React, or a built-in design set. When nothing fits, it says so in the draft,
  and a person follows Bible 4.4.

Each page says the questions it answers, and each panel which one (both keys proposed):

```yaml
dashboards:
  overview:
    questions:
      - Is my data getting in?
      - Is ergostat doing something with it, and how far along?
    panels:
      - {panel: stat, answers: 1, title: Events arriving, query: {model: "..."}, says: "..."}
```

## 2. Its brief

**What it reads:**

- **The stories** (`docs/stories/` in ergostat; in an owner's project, the pages' `questions:`): who reads the page,
  what they just did, the question they bring.
- **The model**, through the model query: its systems, stocks, flows, goals and blocks; its materializations and their
  schemas (fields, types, values); what the record holds, probed with small queries (`... | as table`, a few rows).
- **The page as it is now**, and which level it is drawn from (owner's, project's, design's).
- **The declines** on this page before (section 3), with their reasons.
- **The guide**: DESIGNING-PAGES.md, the Bible (shapes and components), DASHBOARDS.md.

**The guide's additions.** Humans and the AI read the same guide, so each rule goes into DESIGNING-PAGES.md, not into
a prompt. DASHBOARDS.md already says some of this (its sections 1 to 4 and 8); those move into DESIGNING-PAGES or are
linked from the place named.

| Addition | What it says | Where in DESIGNING-PAGES |
|---|---|---|
| **The questions a page answers** | One to five questions, in the reader's words, from the story. Each panel answers one; a panel that answers none is removed (DASHBOARDS §1: a panel with no decision). | new §1a, after *What a page is* |
| **Likely user flows** | Where the reader comes from and goes next: first visit or return, the story step before and after. Each next step is one click: a `link` column or an `on: click`. | §1a |
| **Above the fold** | At 1280×900, under the header, with no scroll: the answer to question 1, whole. Count a diagram as tall. If question 1 needs scrolling, the page is wrong. | new §2a, *The order of a page* |
| **The order of a page** | Answer first (a stat, a diagram, a sentence), then the evidence for it (the series, the breakdown), then detail (tables to look things up). Six to twelve panels; more is a second page. | §2a (moves DASHBOARDS §2's layout here) |
| **Data-ink** (invariant 13) | Every mark carries data. One series: no legend. Label lines at their end, not in a box. No second axis: two units are two panels. Stack only parts of a whole. Bars start at zero. Many series: small multiples, not one tangle. Nothing drawn twice. | §2 *The look*, items 9 onward |
| **Choosing a component from the answer** | "How many now?" a stat. "Over time?" a time chart. "Which is biggest?" bars. "Which ones?" a table. "How long?" bars of ranges, or a distribution. "When, for how long?" spans. "How does it flow, what drives what?" a diagram. "What happened?" a log. "What must I decide?" decisions. | §3, before the shapes table |
| **Captions that say the answer** | Every panel that answers a question has `says:`: a conclusion with its number ("3 sources' events no materialization takes yet"), not a description ("Events by source"). Last in its list, the words for when nothing can be said. | §1, under `says:` |
| **When to say "not measurable yet"** | No rows, no reading yet, a sensor too new, a part the record has not exercised (MODELLING §9, quiet is not absent). Every panel has `empty:` words, in grey. Never a 0 for "no data", never red. | §2 *The words* |

The checks of section 3 become DESIGNING-PAGES §7's list, so "done" means the same for a person and the designer.

## 3. The loop

The same loop as a drafted materialization, with a page in place of the materialization:

1. **Drafted.** The designer writes a draft for one page: its questions, its panels, why each panel answers its
   question. One open draft per page at a time.
2. **The judge checks it.** For a page, the judge's test is not the fit (a page does not change the replay). It is:
   - `check` passes (the YAML loads, every option exists);
   - each panel's query answers, without error, in a shape its component draws;
   - every question has a panel, and every panel a question;
   - the page renders with no page error, and is screenshotted at 1280×900 in light and dark, the first screen and
     the whole page;
   - the **lint** (the guide's mechanical rules, below) passes.
3. **The reviewer** (the existing model-reviewer, with `page` added to its kinds) reads the screenshots and the YAML
   against the guide: does the first screen answer question 1, does each caption say its answer, is it a textbook
   figure. It passes it, sends it back with findings, or rejects it.
4. **The Inbox**, as a model change: before and after screenshots, the YAML diff, the questions with the panel that
   answers each, the lint's and the reviewer's notes.
5. **The owner** accepts, edits, or declines.
   - **Accept** writes the YAML at the draft's level.
   - **Edit** opens the draft in the page editor; the owner's Save is the accept, and their changes are kept as a
     lesson the same way a decline's reason is.
   - **Decline** asks for a reason (one line, optional). The reason stays on the change, and the designer reads every
     decline on that page before drafting it again. A reason given three times becomes a proposed guide rule, for the
     owner to accept like any change.

**Moving down the ladder** (invariant 5):

- **Rules (rung 5), from the start:** the lint. Words not in NOTES.md, an id shown as text, the `chip` format, a panel
  with no `says:` or no `empty:`, more than twelve panels, two units on one axis, a stack of things that are not parts,
  a legend on one series, question 1 not on the first screen (from the panels' sizes). It runs on every page, the
  owner's hand-made ones too, as `check` findings.
- **Programs (rung 4):** the measure; choosing a component from the answer's shape (the defaults of section 4);
  a first `says:` written from the column names.
- **A decision (rung 3):** the screenshot review as a fixed checklist with fixed answers (yes or no a rule), once the
  reviewer's findings settle into a short list.
- **Retired (rung 6):** a page whose questions are answered and whose drafts the owner stops declining is left alone.
  When every page is so, the designer has no work; that is shown as a success.

## 4. Every component draws any table answer (the pivot idea)

The owner's Grafana point: a query's answer should be drawable by every chart type, so you can switch and keep
adjusting until it reads well.

- **Any table answer** (the table shape: columns that are dimensions or measures) is drawn by every general component
  with defaults: the first time column is the x axis, the first text dimension the category or lane, the measures the
  values.
- **It says what it assumed**, in edit mode: "drew `state` as the category and `items now` as the bar; set
  `draw.category` to choose". Saving writes those assumptions out as `draw:` options, so a later change of defaults
  never moves a saved page.
- **Only special components refuse**, and say what they need: a diagram needs a model query `as dynamics`,
  `as control` or `as process`; spans need a start and an end column; decisions need a `verbs` column; a transcript
  needs a session's log.

**Why it helps both.** The AI can try several components on one query, render each, look, and keep the one that reads
best, rather than guessing from a table of rules. A person does the same: change the component, keep adjusting. It is
one loop for both, as the owner said.

**Being built separately** (the query panel folded into the components). The designer depends on it: without it, the
designer must pick a component ahead from the Bible's matrix (2.15) and cannot cheaply try another. It adds nothing to
it.

## 5. Costs, limits and risks

**Costs.**

- AI: one draft is one session of a few calls and renders; a `pages.budget` a draft (say $0.50), all within `ai-daily`.
- The block, its run command (`modelling pages`), the change kind `page`, the judge's page test, the lint, the keys
  `questions:` and `answers:`, and the Inbox drawing a page change (its screenshots: files in the project's state
  folder, read by a document panel as D4 allows).
- **A browser at runtime.** The render and the screenshots need Playwright and Chromium; ergostat's runtime is the
  standard library only. See question 3.

**Risks, and the limits that answer them.**

- **The owner's edits are never overwritten.** The designer only proposes; nothing it makes is written without the
  owner, unless a policy says so (question 4). A draft made against a page that has since changed is superseded, as a
  model change is today. A page the owner saved by hand is drafted only when they ask on it.
- **Pages churning.** One open draft per page. No new draft of a page after a decline without something new: a new
  question, a new materialization, a model change the page reads, or the owner asking.
- **Gaming the measure.** A panel can "answer" a question trivially. So the count is a floor, and the reviewer and the
  owner judge whether it really answers.
- **Sameness.** Every page drafted to one guide may look alike. That is mostly wanted (a textbook is consistent); the
  owner's edits and declines are what move the guide.

**What is measured** (flows of the modelling template, as its other parts have): drafts made, passed, sent back,
accepted, edited, declined (with reasons), superseded; the owner's edits to an accepted page within a week (a partial
miss); its AI spend. The owner's accept rate is the designer's quality.

## 6. Open questions for the owner

1. **Where the questions live**: on each page (`questions:`), or in the project's own story files that the pages name?
2. **Part of modelling**, as you suggested (a parameter `pages:` of the template), or a template of its own used
   beside it?
3. **The browser at runtime**: an optional extra (`ergostat[pages]`, Playwright), the designer's own Claude Code
   session taking the screenshots, or screenshots left out (the judge checks queries only)?
4. **`accept: all`**: should it write page changes too, or should a page always wait for you?
5. **Hand-made pages**: may the designer propose changes to a page you saved yourself without being asked?
6. **The fold**: is 1280×900 your screen, or is there another size the first screen should be judged at?
7. **Designs**: may it propose a built-in design set (as *Copy as a design* does by hand), or only the project's pages?

## 6a. Built first: a question answered with a page (2026-11-30)

The owner's next step was smaller than this proposal and came from use, not from stories: *"just have AI make a
dashboard to help answer questions ... Maybe we don't even need to find the user stories: we generate the UI as people
use it and they save certain queries parametrically, and we learn what is worth having as a UI"*, and then *"something
that eventually converges on the dashboards that solve the problem without needing AI"*. It is built as modelling's
`pages: ask` loop (NOTES.md, *A question answered with a page*; pending the owner's review): each question asked on a
page is an item of `ergostat.question`, answered by the lowest rung that can, and the owner's Save is the accept.

**Question 1, *where the questions live*, is answered by use**, pending the owner: the questions are the ones asked on
the pages, kept in the record (`ergostat.question`: the words, the place, what was drafted and at which rung, what was
kept and at which level). That record is what this designer would later learn from: which questions recur, at which
place, and which pages were kept for them. This proposal's designer does not act on it yet; the loop itself does,
down the ladder: a page kept is offered again for an alike question (program), adapted (narrow AI), served by the page
saved where it applies (rule), and proposed for every such page once it is asked again (`page-promoter`, the owner's
Accept). Its readings (`questions-without-ai`, `regenerations-per-kept`, `kept-share`, `cost-per-question`) are the
measure section 1 asked for, from use rather than from declared `questions:`.

## 6b. Built next: `pages: auto` (2026-12-01)

The owner: *"We have `accept: all` and `pages: ask`. Why is it ask? Can I do `pages: all`?"* The words are now
`off | ask | auto` (`true` and `on` mean ask, `all` means auto). Under `auto` the designer also works unasked, as the
block `page-designer` (a program, every 10 minutes; ergostat/query/pagedesigner.py), each draft down the ladder as an
asked one and recorded as a question asked by the page designer, never as the owner's:

1. **A page where there is none**: a materialization's list and item pages, an Inbox entry kind's page, a goal's page, once
   each.
2. **Investigations**: each new Inbox entry, and each goal stuck (at most once a day), investigated at once, so its
   panels are drawn when the owner opens it (unsaved; their Save keeps it).
3. **Questions asked again**: the owner's questions asked alike at one place twice with no page kept, and a query an
   agent ran in two recorded sessions (the understanding sensors of docs/research/user-understanding-metrics.md are
   not built; these read the item views): a new page there.
4. **The promoter's moves**: proposals, as before.

Under `accept: all` a drafted page is written at the level that fits, recorded by policy and taken back by the
page's Revert (question 4 above, answered by the owner's `all`); otherwise it waits as a proposal in the Inbox. A page
the owner saved by hand is never replaced unasked (question 5): it is proposed, or under `all` the draft is saved
beside it as a new page. At most `pages-daily` (10) drafts a day, and only while more than a fifth of `ai-daily` is
left: skipped and counted when tight, never queued.

## 7. Review

Not yet reviewed. Bible 4.4 asks for a reviewer who did not write it; this proposal adds no component or shape, so
that review is of the loop and the guide's additions.
