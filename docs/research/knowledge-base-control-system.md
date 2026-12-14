# A knowledge base as a control system: a brainstorm

Research and brainstorm, written 2026-12-04. Nothing is built and nothing here is decided: it is a wide list of
ideas, then a ranking, for the owner to choose from. YAML below is marked **sketch**: it is written in the model's
words as they stand in `docs/SPEC.md` where they exist, and says *proposed* where it needs something ergostat does not
have. Prices are assumptions to be checked against the provider's current price list before anyone relies on them.

Contents: 0 summary · 1 the ask and the frame · 2 the objects · 3 the dynamics · 4 control loops · 5 AI-light by
design · 6 using it day to day, mapped onto ergostat · 7 self-improvement, failure modes and guards · 8 ideas worth
borrowing · 9 three starter designs · 10 the ranking · 11 open questions and the first step.

## 0. Summary

A knowledge base is a plant with stocks (sources, notes, claims, questions, gaps), flows (ingestion, extraction,
linking, synthesis, decay, merging, retirement) and disturbances (new sources arriving, the world changing under old
claims, questions people ask). The loops that keep it good are mostly counting and comparing, and nearly all of them
can be run by rules and programs: classic information retrieval (BM25, MinHash, link graphs) and simple statistics
(Wilson scores, entropy, half-lives) cover ingestion, matching, deduplication, staleness, coverage and ranking. AI is
worth its price in three places only: writing a synthesis from notes a program already chose, extracting claims from
text that patterns cannot parse, and judging a contradiction a program has already found. Metered there, a year of an
SRE's incident knowledge base costs tens of dollars of AI, not a thousand.

**The ten strongest ideas** (grouped by theme here; section 10 ranks them and says why):

1. **The question is the unit of demand.** Every question asked is an item; questions with no accepted answer are the
   stock that drives everything else.
2. **Demand-weighted coverage.** Coverage measured against what is asked (questions per topic) and not against an
   abstract ideal: the gap between where questions fall and where knowledge is, as one number (a divergence).
3. **Every claim names its sources, checked by a rule.** A claim with no primary source is a stock a goal holds at
   zero; "why does it think this" is the claim's relation to its sources, plus ergostat's `set in`.
4. **Freshness by half-life per kind of knowledge.** Each claim's confidence decays at its kind's half-life; a stock of
   claims past their re-verify date, held low by a loop that re-checks them, cheapest check first.
5. **The ACH matrix as a table of items, and its empty cells as work.** Hypotheses × evidence; each empty cell that
   could change the ranking is a research item, ordered by its value of information.
6. **Deduplication by MinHash, with the owner's preference as the label.** A program proposes pairs; the owner (or a
   vote) picks the survivor; the threshold adapts to hold the share of proposals accepted.
7. **Votes ranked by the Wilson lower bound, trimmed with hysteresis.** Retire below one bound, restore above a
   higher one, never on a handful of votes.
8. **AI only behind a cheap screen, under a cap, priced per useful note.** A budget goal and a measure of cost per
   note reused within 30 days; the screen's thresholds are what the loop tunes.
9. **Incident knowledge first.** Pages, tickets and threads already collected become sources; a resolved incident with
   no linked note is the first gap; a repeat incident whose note existed is the first measure of value.
10. **Retrieval recipes raced on the owner's own past questions.** BM25 settings, synonym lists and boosts compared on
    the same questions (`champion:`), so the base gets better at answering without any AI.

**Recommended first step** (section 11): the incident-knowledge loop (starter design A) with no AI at all: incidents,
tickets and threads as sources; one rule-made note per resolved incident from a template; questions as items with BM25
matching; three goals (incidents without a note, questions without an accepted answer, claims without a source). Run
it for two weeks, read the numbers, then decide where AI is worth adding.

## 1. The ask and the frame

What the owner said (and nothing more about anyone else's system):

- They want **feedback loops that don't use AI** that do research for them: a knowledge base that catalogues, indexes
  and ingests, organises, and tracks key things; AI after the base is good.
- Coworkers built a system where an AI agent writes knowledge-base reports from questions people ask; people and
  agents vote on usefulness; similar articles are put to people to prefer one or the other; the base is trimmed. The
  owner sees that as a control system and a dynamics system with quantities worth modelling, and as a challenge: a
  **self-improving knowledge base that keeps track of quality and information distribution.** Not to be recreated.
- Their own past practice: small, unique Zettelkasten notes in a structured, PRISMA-like format, and ACH (Analysis of
  Competing Hypotheses), whose matrix of hypotheses and evidence always showed more research to do: research agents
  produced the notes, ACH drove a loop that raised research coverage. Every claim could be tied to its primary
  sources, and the base was used to build predictive models. Not to be recreated either.
- The cost lesson: about **$1000 of AI for a modest amount of research**, because it was easy.
- The setting: an SRE; ergostat should be useful at work, where incidents, tickets and chat threads are the natural
  first corpus.

**The frame.** In ergostat's words a knowledge base is work: change in the world over time (what is known, and how
well), seen as stocks and flows. The sources, notes, claims and questions are items the owner defines as materializations
(invariant 1: ergostat ships no unit of work, so all of this would be the owner's model or a template, never
built in). Sensors count and score items; controllers decide what to research, re-check, merge or retire; valves are
the only way anything is written outside the record (a note to a wiki, a message in a channel). Agents fill those
roles at the lowest rung that does the work well, and the design should make each move down the ladder visible
(invariant 5).

## 2. The objects

### 2.1 The list

| Object | What it is | States (lifecycle) | Key relations |
|---|---|---|---|
| **source** | something that says something: an incident, a ticket, a thread, a runbook, a dashboard, a paper, a vendor doc, a person's answer | `found → ingested → extracted → (superseded \| gone)` | `from_system`, `author` (person), `cites` (source), `supersedes` (source) |
| **source kind** (a field, not an object) | primary (the thing itself: a log, a postmortem's timeline, a config, a measurement) or secondary (someone's account of it), with a reliability prior per kind | | |
| **note** | one small, unique, atomic idea in a fixed template (Zettelkasten); its own words, short | `draft → linked → cited → (stale → re-verified) → (merged \| retired)` | `from` (sources), `links` (notes), `about` (topics, entities), `merged_into` (note) |
| **claim** | one checkable statement ("service X's p99 rises when the cache is cold"), with a kind, a confidence and a re-verify date | `made → supported → (contested ↔ supported) → (stale → re-verified) → (retracted \| superseded)` | `evidence` (sources, with a stance: supports, refutes, neutral), `in_note` (note), `about` (entities), `contradicts` (claim) |
| **question** | something someone asked, in their words, with who asked and where | `asked → matched → answered → accepted` or `→ unanswered → researching → answered` or `→ unanswerable` | `asked_by` (person), `answered_by` (notes, articles), `same_as` (question), `about` (topics) |
| **hypothesis** | one of several competing explanations (ACH) for a question that has no settled answer | `open → (leading \| eliminated) → (accepted \| rejected)` | `for` (question), `competes_with` (hypotheses) |
| **evidence link** | the cell of an ACH matrix: one source's or claim's bearing on one hypothesis (consistent, inconsistent, neutral; and how diagnostic) | `empty → judged → (re-judged)` | `hypothesis`, `evidence` (source or claim); an association with facts (`from:` and `facts:`, SPEC §5a *Relations*) |
| **article** (synthesis) | a longer piece written from notes for a reader: a runbook, a "how X works", an answer to a family of questions | `draft → published → (stale → revised) → (merged \| retired)` | `built_from` (notes), `answers` (questions), `about` (topics), `supersedes` (article) |
| **topic** | a cluster or a named area (a service, a subsystem, a failure mode) | `emerging → active → (dormant \| split \| merged)` | `parent` (topic), `contains` (notes, by a relation from the notes) |
| **entity** | a thing in the world claims are about: a service, a host class, a dependency, a library version, a team | `known → (renamed \| gone)` | `part_of`, `depends_on`, `owned_by` (team) |
| **person or team as a source** | who knows: who answered, who resolved, who wrote | `active → (moved \| left)` | `knows_about` (topics, by counting what they answered) |
| **vote** | one judgment of usefulness by a person or an agent on a note, claim or article, with the question it was used for | an event only, never an item of its own | `on` (note, claim, article), `for` (question), `by` (person or agent, with its rung) |
| **merge proposal** | two or more near-duplicates put to a person to prefer one | `proposed → (merged \| kept-apart \| expired)` | `candidates` (notes or articles), `survivor` |
| **decision** | something decided, with the claims it rested on (an architecture choice, a postmortem action) | `made → (reviewed \| reversed)` | `rests_on` (claims), `about` (entities) |
| **prediction** | a claim that says what will happen, with a date and a probability | `open → (came-true \| came-false \| void)` | `from` (claim), `scored` (Brier, below) |

### 2.2 Notes on the shapes

- **One object, one materialization.** A claim is not a field of a note; the owner wants each claim tied to its primary
  sources, so the claim is the object and the note is where it is said. A note can carry many claims; a claim can be
  said in several notes (which is one signal of duplication).
- **A vote is an event, not an item.** Votes fold into the note's or article's fields (`up: add`, `down: add`, and
  `voters: union`), so no vote is a stock of one (invariant 10: the event is kept as it was; the counts are a fold).
- **Name clash to avoid.** `ergostat.claim` is a built-in materialization already (SPEC §12, *Every claim is an item*: a
  block's claims, checked and scored as trust). A knowledge base's claim needs another name in the model (`assertion`,
  `kb-claim`, or under a system's prefix). The idea overlaps usefully, though: ergostat already checks claims and keeps
  a trust measure per block and per rung. The knowledge base could reuse that measure for its own extractors.
- **Declared and inferred stay apart** (invariant 11): a relation the owner or a person wrote (`links`) and one a
  program inferred (`similar_to`, a topic from clustering) are kept as different relations, the inferred one marked
  as inferred, so a later improvement to the inference rewrites nothing a person said.

### 2.3 A sketch of three materializations

```yaml
# sketch: the materializations of a knowledge base; field names are invented for this sketch
materializations:
  source:
    description: something that says something, as found
    query: type.startswith('kb.source.')
    fields:
      state: {values: [found, ingested, extracted, superseded, gone]}
      kind: {values: [primary, secondary]}
      system: text                      # incidents, tickets, chat, docs, web
      title: text
      url: text
      fingerprint: text                 # a MinHash signature, written by the ingesting program
      found_at: {type: time, fold: first}
    relations:
      supersedes: source
    events:
      found:     {when: type == 'kb.source.found', state: set('found'), kind: data.kind, system: data.system,
                  title: data.title, url: data.url, found_at: time}
      ingested:  {when: type == 'kb.source.ingested', state: set('ingested'), fingerprint: data.minhash}
      extracted: {when: type == 'kb.source.extracted', state: set('extracted')}

  assertion:                            # a claim; not "claim", which is ergostat's own materialization
    description: one checkable statement, tied to its sources
    query: type.startswith('kb.assertion.')
    fields:
      says: text
      kind: {values: [config, behaviour, cause, number, procedure, prediction]}
      verified_at: time
      half_life_days: number            # from its kind (a table in the model's parameters)
      state:
        values: [made, supported, contested, stale, retracted]
      primary_sources: integer          # counted by the extractor from the stance links
      up: {type: integer, fold: add}
      down: {type: integer, fold: add}
    relations:
      evidence: {materialization: source, from: kb.evidence.linked, facts: [stance, weight]}   # an association with facts
      in_note: note
      contradicts: {materialization: assertion, precedence: false}
    events:
      made:      {when: type == 'kb.assertion.made', says: data.says, kind: data.kind, state: set('made')}
      verified:  {when: type == 'kb.assertion.verified', verified_at: time, state: set('supported')}
      contested: {when: type == 'kb.assertion.contested', state: set('contested')}
      aged:      {when: type == 'kb.assertion.aged', state: set('stale')}
      voted:     {when: type == 'kb.voted', up: data.up, down: data.down}

  question:
    description: something someone asked, and what answered it
    query: type.startswith('kb.question.')
    fields:
      state: {values: [asked, matched, answered, accepted, unanswered, researching, unanswerable]}
      words: text
      asked_by: text
      asked_at: {type: time, fold: first}
      topic: text
      best_score: number                # the retrieval score of the best match (BM25)
    relations:
      answered_by: {materialization: [note, article], precedence: false}
      same_as: {materialization: question, precedence: false}
    final: [accepted, unanswerable]
```

## 3. The dynamics: stocks and flows

### 3.1 The main chain

```
                         new sources (disturbance: the world writes)
                                   │
   questions asked ──▶ [questions open] ──answered──▶ [questions answered] ──accepted──▶ (out)
   (demand: a disturbance)   │      ▲                        │
                             │      └──── matched to an existing note/article (cheap)
                             ▼
                      [research wanted] ──research──▶ [sources found] ──ingest──▶ [sources ingested]
                                                                                  │ extract
                                                                                  ▼
                 ┌──────────────── link ◀── [notes, draft] ◀────────────── [claims made]
                 ▼                                                          │ verify
           [notes, linked] ──synthesise──▶ [articles]                       ▼
                 │                            │                     [claims supported] ──decay (half-life)──▶ [claims stale]
                 │ duplicate found             │ votes, use                   ▲                                    │
                 ▼                            ▼                               └──────────── re-verify ◀───────────┘
           [merge proposals] ──merge──▶ (notes merged)        [articles stale] ──revise / retire──▶ (retired)
```

Every box is a **count across objects** (items of a materialization in a state, or matching a condition), never a stock
of one object. The stocks of one object's quantities (a note's votes) are fields of the item and become aggregates
(sums, shares, percentiles) before they are stocks.

### 3.2 Stocks

| Stock | Counted as | Unit |
|---|---|---|
| sources waiting to be ingested | `source` in `found` | sources |
| sources ingested, not yet extracted | `source` in `ingested` | sources |
| claims supported | `assertion` in `supported` | claims |
| claims stale (past their re-verify date) | `assertion` in `stale`, or a computed field `due` | claims |
| claims contested | `assertion` in `contested` | claims |
| claims with no primary source | `assertion` where `primary_sources == 0` | claims |
| notes (live) | `note` not in `merged`, `retired` | notes |
| orphan notes | `note` with no links in or out | notes |
| merge proposals waiting | `merge` in `proposed` | proposals |
| questions open | `question` in `asked`, `unanswered`, `researching` | questions |
| empty ACH cells | `evidence-link` in `empty` (for open hypotheses) | cells |
| articles stale | `article` whose `built_from` notes changed since it was written, or whose claims went stale | articles |
| AI budget left today | ergostat's `budget` | USD |
| research items open | the research materialization's open items (whatever the owner names them) | items |

### 3.3 Flows

| Flow | From → to | What drives it | Rung that can run it |
|---|---|---|---|
| ingestion | world → sources found → ingested | collectors, webhooks (`intake: hooks:`), a crawler on a schedule | program |
| extraction | sources → claims made, notes draft | templates per source kind, patterns, an extractor | rule, program; AI on hard text |
| verification | claims made → supported or contested | citation checks, a second source found, a person confirms | program, person |
| linking | notes draft → linked | shared entities, BM25 neighbours, explicit references | program |
| synthesis | notes linked → articles | a cluster with enough notes and demand and no article | AI (metered), person |
| decay | claims supported → stale | time past half-life; a source superseded; a related change (a deploy of the entity) | rule |
| re-verification | stale → supported, contested or retracted | re-run the check that made it; read the newest source | program, then person, then AI |
| contradiction | supported → contested | two claims about the same entity and attribute disagree | rule (structured claims), AI (prose) |
| merging | notes, articles → merged (survivor kept) | similarity above a threshold, a person's preference | program proposes, person decides |
| retirement (trimming) | notes, articles → retired | low score with enough votes, no use in a long time, superseded | rule with hysteresis |
| demand | world → questions open | people ask | disturbance (measured) |
| answering | questions open → answered → accepted | a match above threshold, a new note, a person | program, person, AI |

### 3.4 Measurable quantities

Each is an aggregate over items, so it can be a stock or an auxiliary and a goal can hold it.

| Quantity | Definition (plainly) | Healthy direction |
|---|---|---|
| **answer rate** | questions accepted ÷ questions asked, over a window | up |
| **time to answer** | median and p90 of asked → accepted | down |
| **match rate** | questions answered by an existing item (no new research) ÷ questions | up: the base already knew |
| **coverage (ACH)** | judged cells ÷ (hypotheses × evidence items) for open questions; better, the share of *diagnostic* cells judged | up |
| **coverage (demand-weighted)** | 1 − D(demand ‖ supply), where demand is questions per topic and supply is supported claims per topic; D a divergence (Jensen–Shannon, bounded 0..1) | up |
| **information distribution** | Shannon entropy of notes over topics, normalised by log(topics); or its exponential, the effective number of topics | not too low (all in one place) |
| **concentration** | the Herfindahl index (sum of squared shares) of notes over topics, or of answers over people (bus factor) | down |
| **duplication** | pairs of live notes with estimated Jaccard ≥ θ (MinHash) ÷ live notes | down |
| **citation density** | evidence links per claim; share of claims with ≥ 1 primary source | up, to a point |
| **source diversity** | per claim, the effective number of independent sources (exp of the entropy over source systems or authors) | ≥ 2 for important claims |
| **orphan share** | notes with no link in or out ÷ notes | down |
| **freshness** | share of claims verified within their half-life; mean age ÷ half-life | up |
| **reuse** | times a note or article was used in an accepted answer, per week; share of notes reused in 30 days | up |
| **quality** | the Wilson lower bound of up ÷ (up + down) per item; its distribution over the base | up |
| **claims per source** | the extraction yield: low means sources are skimmed, very high means sources are being over-split | in a band |
| **contradiction backlog** | contested claims open, and their age | down |
| **cost per useful note** | AI dollars ÷ notes reused at least once within 30 days | down |
| **value per dollar** | accepted answers (or minutes saved, estimated) ÷ AI dollars | up |
| **prediction skill** | Brier score of claims that predict, against a base rate | down |

## 4. Control loops

### 4.1 The catalogue

Each loop says what it measures, the setpoint, what decides, the valve, and the rung that can fill the controller.
Goal types named are SPEC §8's (`adapt:`, `anneal:`, `champion:`, `drift:`); `tournament:` and `seek:` are proposed
in `docs/proposals/learning-systems.md`.

| # | Loop | Measure (sensor) | Setpoint | Controller (decides) | Valve (acts) | Rung |
|---|---|---|---|---|---|---|
| L1 | **coverage** | empty diagnostic ACH cells for open questions | ≤ N per question | order cells by value of information (§8) | open a research item for the cell | rule |
| L2 | **freshness** | claims stale | ≤ 5% of claims | pick the stalest, most-used first | re-run the claim's check; else ask its last confirmer | rule → program → person |
| L3 | **dedupe pressure** | near-duplicate pairs | ≤ 2% of notes | MinHash above θ, ranked | a merge proposal to a person (prefer one) | program; person decides |
| L4 | **quality and trimming** | items under the Wilson bound with ≥ n votes | 0 live | hysteresis: retire under b₁, restore over b₂ > b₁ | retire, or restore | rule |
| L5 | **demand** | questions unanswered, by topic | ≤ k per topic, none older than d days | rank topics by unanswered count × age | raise research priority for that topic | rule |
| L6 | **contradiction** | contested claims | 0 older than d days | the pair, with both claims' sources | a check (rerun, read newer source), then a person | program → person; AI on prose |
| L7 | **distribution** | demand-weighted coverage gap per topic | gap ≤ g | under-covered topics first | research items, synthesis items for that topic | rule |
| L8 | **budget** | AI dollars today | ≤ cap | spend where the marginal value is highest (§5.3) | allow or hold each AI run | rule (ergostat's budget) |
| L9 | **linking** | orphan notes | ≤ 10% | the program's nearest neighbours | propose links; write those above a high threshold | program |
| L10 | **citation integrity** | claims with no primary source | 0 among claims used in answers | the claim's sources by kind | a research item: find the primary | rule |
| L11 | **ingestion backlog** | sources found, not ingested | ≤ a day's arrivals | oldest first, by system | run the ingester | program |
| L12 | **synthesis trigger** | clusters with ≥ m linked notes, ≥ q questions, and no article | 0 | the cluster with most demand | draft an article (AI, metered) | AI, under L8 |
| L13 | **size (carrying capacity)** | live notes ÷ notes reused in 90 days | ≤ r | lowest-value items first | propose retirement | rule |
| L14 | **source diversity** | important claims (cited in ≥ 3 answers) with one source | 0 | by use | research item: a second, independent source | rule |
| L15 | **calibration** | Brier score of predictions, over a rolling window | ≤ base rate's | lower the confidence of the claim kinds that miss | adjust the prior per kind (`adapt:`) | rule |
| L16 | **matching threshold** | share of matched questions later marked wrong | ≤ 10% | integral action on the BM25 score threshold | the threshold (a setting) | rule (`adapt:`) |
| L17 | **reviewer load** | the owner's review items waiting | ≤ 10, done in ≤ 15 min a day | batch size and how many proposals are let through | the pool of merge, trim and contradiction proposals | rule (a pool set by a controller) |
| L18 | **repeat incidents** (the value loop) | incidents whose cause matched an existing note | down over months | none directly: the outer measure every other loop serves | none: it judges the rest | sensor only |
| L19 | **extraction yield** | claims per source, by source kind | within a band | widen or tighten the extractor's patterns; flag sources outside the band for a look | the extractor's settings | rule; person |
| L20 | **supersession** | claims about an entity whose config or version changed since verified | 0 | a deploy or change event marks claims about that entity due | mark stale early (feedforward) | rule |
| L21 | **people's load** | questions routed to one person ÷ all routed | ≤ 30% | route the next to the second-best knower | who is asked | rule |
| L22 | **template conformance** | notes missing required template sections | 0 | the missing section | ask the note's writer, or fill from the source | rule → person |

### 4.2 Cascades

- **Demand sets coverage targets.** The outer loop (L5) measures questions per topic; it sets L1's and L7's setpoints
  per topic: more questions, more required coverage. In ergostat, a setpoint an outer block sets (`sets: goal.X` on
  `adapt:`), held per group with `per:` (SPEC §8, *Per item or per group*).
- **Use sets freshness.** A claim used often gets a shorter re-verify interval (its half-life divided by a factor of
  its use); a claim never used is allowed to go stale and is a retirement candidate instead of a re-check.
- **Budget sets the rung.** When the AI budget is tight (L8), synthesis (L12) and hard extraction are held and the
  programs' cheaper paths run alone; the page says so rather than showing the loops as failing.
- **Quality sets trimming.** L4's bounds are themselves held to keep the share of retirements a person reverses
  under a few percent (`adapt:` on the bound).

### 4.3 Learning-loop families (docs/proposals/learning-systems.md)

| Family | Use here | In ergostat |
|---|---|---|
| **champion** | competing syntheses of the same cluster, or two answers to the same question: keep the one that wins on the same questions (votes and acceptance on the same set) | `champion:` (exists) |
| **tournament** | retrieval recipes (BM25's k1 and b, field boosts, a synonym list, a topic filter) raced on the owner's past questions with known accepted answers; the best share promoted | `tournament:` (proposed) or a pattern today |
| **drift** | answer rate or quality falling for good (a CUSUM), not on one bad day: reopen the matching or synthesis loop | `drift:` (exists) |
| **adapt** | the dedupe threshold θ held so that about 70% of merge proposals are accepted; the matching threshold held to a false-match rate | `adapt:` (exists) |
| **anneal** | how far research reaches outside known topics: wide early, narrowing, reheated when a new kind of incident appears | `anneal:` (exists) |
| **active learning** | ask the owner to judge the pairs and matches the program is least sure of (scores near the threshold) | `takes: order:` by margin (pattern) |
| **seek** | the AI cap that gives the most value per dollar: try a bit more, a bit less, keep the direction that pays | `seek:` (proposed) |

## 5. AI-light by design: the rung ladder

### 5.1 What rules, programs and classic IR do with no LLM

| Work | Rule or program, no LLM | Notes |
|---|---|---|
| **Ingestion and parsing** | per-source parsers: an incident's timeline, severity, services; a ticket's fields and comments; a thread's messages and reactions; Markdown headings; HTML to text | deterministic, versioned, re-runnable over the record |
| **Entity extraction** | dictionaries (the service catalogue, host classes, team names), regular expressions (versions, error codes, metric names, hostnames, URLs, ticket keys), the owner's own glossary | precision is high; recall grows by adding words, a ladder step a person can see |
| **Claim extraction from structured text** | templates: a postmortem's "root cause", "trigger", "resolution" sections; a runbook's steps; "X depends on Y" from config | only free prose needs a model |
| **Similarity and deduplication** | shingling + MinHash (estimated Jaccard) with locality-sensitive hashing for candidate pairs; SimHash for near-identical text; TF-IDF cosine for topical nearness | all in the standard library, linear time |
| **Search and question matching** | BM25 over notes, claims and articles, with field boosts (title, entities) and a synonym list | ergostat's item search is substring-only today (SPEC §5a, *Search*): BM25 would be the owner's program |
| **Link graph and importance** | links from shared entities, explicit references, co-citation (two notes cited by the same answer) and bibliographic coupling (two notes citing the same source); PageRank or HITS for importance | a note's in-links from answers are its usefulness without a vote |
| **Clustering into topics** | connected components over a similarity threshold, label propagation, or k-medoids on TF-IDF; a topic's label from its top terms and entities | topics are inferred, marked so (invariant 11), renamed by a person |
| **Templates (PRISMA-like)** | a fixed note template (question, sources searched, included, excluded and why, finding, confidence, re-verify date); a rule checks each section is filled | the structure is what makes later counting possible |
| **Citation checks** | every claim has ≥ 1 source; the source exists and is reachable; the quoted text is in the source (substring or fuzzy match); the source's date is before the claim's | the check that most often catches a fabricated citation |
| **Staleness timers** | half-life per claim kind; a change event about the entity (a deploy, a config change) marks its claims due early | rule |
| **ACH matrices** | a table of hypotheses × evidence, each cell consistent, inconsistent or neutral with a weight; scoring by the count of inconsistencies (Heuer's rule) or by Bayesian log-likelihood ratios | the matrix is a query over the evidence-link association |
| **Votes and ranking** | Wilson lower bound; a Bayesian average with a prior; a time decay of old votes | rule |
| **Contradiction among structured claims** | two claims about the same entity and attribute with different values | rule; only prose needs a model |
| **Routing a question to a person** | who answered most accepted questions on that topic, with a load limit | rule |

**Small local models, only where needed.** A small sentence-embedding model on the owner's machine improves matching
when wording differs (a paraphrase BM25 misses), and a small classifier can label a source's kind. Both are optional
extras, never installed at run time (the owner's rule on runtime installs). Each is a ladder step to try only when the
numbers show BM25 missing: the match rate with and without it, on the same questions, decides (`champion:`).

### 5.2 Where AI genuinely pays

| Work | Why a program falls short | How to meter it |
|---|---|---|
| **Synthesis** (an article from 10 to 30 notes) | writing for a reader is the one thing a template cannot do | only on clusters L12 flags (enough notes, enough questions, no article); one draft per cluster per revision; judged by reuse |
| **Hard extraction** (claims from free prose: a long chat thread, an informal postmortem) | patterns miss claims phrased freely | only on sources the cheap extractor yields too few claims for, given their length (L19's band) |
| **Contradiction judgment in prose** | "is this the same claim, and do they disagree?" | only on pairs the program found (same entity, high similarity, opposite polarity words) |
| **Answering a question no item matches** | composing an answer from several notes | only after BM25 found candidates but none scored above the threshold, and only from those candidates (no open-ended research) |
| **Writing a report for a manager** | narrative | once a month, from the numbers ergostat already has |

**The cheap screen.** The rule throughout: a program computes a score, and AI is asked only about items the score
flags. The screen's thresholds are settings the loops tune (L16, L19), so the share of items sent to AI is itself a
measure the owner can see and a goal can hold.

**Metering.** Three measures, each over the last 30 days:

- **cost per useful note**: AI dollars on notes and articles ÷ those reused at least once;
- **value per dollar**: accepted answers that cited an AI-written item ÷ AI dollars;
- **AI share**: items written with AI ÷ items written. The refactor direction says this falls over time as templates
  and patterns take over what AI did first.

### 5.3 Spending where the marginal value is highest

Each candidate AI run gets an expected value before it runs: (questions it would serve, from the cluster's or the
question's demand) × (the probability it produces a reused item, from the history of similar runs) ÷ (its expected
cost). The budget controller runs the best until the cap is met. This is a knapsack done greedily, which is fine at
this size. Runs that are never worth their cost show as such, and their kind can be moved to a program or dropped.

### 5.4 Costs, against the owner's $1000

Assumptions, to be checked against current prices: a small model at about $1 per million input tokens and $5 per
million output; a mid model at about $3 and $15; a large model at about $15 and $75. Agentic research sessions
re-read their growing context every turn, which is where most of the money goes.

| Pattern | Tokens per unit (rough) | Cost per unit | Units for $1000 |
|---|---|---|---|
| **Open-ended agentic research** (an agent searches, reads pages, writes notes; 20 to 40 turns) | 300k to 2M input, 10k to 30k output | $1 to $5 (mid), $5 to $30 (large) | 30 to 1000 sessions |
| **Synthesis of one article** from 20 chosen notes | 15k input, 2k output | about $0.08 (mid) | about 12,000 |
| **Hard extraction of one flagged source** | 4k input, 500 output | about $0.007 (small) | about 140,000 |
| **Contradiction judgment of one flagged pair** | 2k input, 200 output | about $0.003 (small) | about 300,000 |
| **Answer composed from candidates** | 8k input, 800 output | about $0.04 (mid) | about 25,000 |

**An SRE's incident base for a year, AI-light.** Say 500 incidents, 3000 tickets and 20,000 threads a year;
everything ingested and matched by programs; 10% of sources flagged for hard extraction (about 2,350 × $0.007 ≈ $16);
100 articles drafted and 200 revised (300 × $0.08 ≈ $24); 1,000 contradiction pairs (≈ $3); 1,500 composed answers
(≈ $60). About **$100 a year**, against $1000 for a modest amount of open-ended research. The difference is not
cleverness but structure: AI reads only what a program chose, gets only the context it needs, and is never asked to
search.

## 6. Using it day to day, mapped onto ergostat

### 6.1 The owner's day

| What the owner does | How it would work | What ergostat has today | What it would need |
|---|---|---|---|
| **Ask a question** | a question item is recorded; BM25 finds candidates; the best above threshold is shown with its claims and sources; else it is queued for research | items from events (`ergostat event --add`, `POST /api/events`, MCP `record_event`); the owner's own questions are already recorded as `ergostat.ask` when `record-use: true` (NOTES.md, *The sensors of understanding*), though those are questions about ergostat's pages, not the knowledge base | a way to ask from the page (a panel that records a question event); BM25 as the owner's program |
| **See the evidence behind a claim** | the claim's page lists its sources by stance and kind; each source opens; "why does it think this" goes from a field to the run that set it | item pages, relations with facts, `lineage` per field `set in` and the run's trace (SPEC §9, the trace) | nothing new for the record; a stance-grouped evidence table is a configured Table panel |
| **Build a predictive model from claims** | claims of kind `number` or `behaviour` about entities become parameters or relations in a model; predictions are items scored by Brier | ergostat's own models have parameters with provenance (declared, estimated, not known), and modelling drafts structure from the record | a claim that becomes a parameter would carry its claim's id as its provenance: a link, not a copy |
| **Review merge and trim proposals** | a short list in the Inbox, each with both candidates side by side and one choice each: keep A, keep B, keep both | the Inbox (decisions answerable on the page), `accept:` policies | proposals as decisions of the owner's model (they act only on the record, so `accept: all` could answer them by policy if the owner wants) |
| **See coverage gaps** | a dashboard: questions unanswered by topic; empty ACH cells; topics by demand vs supply; claims stale and contested | dashboards of panels with model queries (`materialization question \| states`, `items \| where`), goals with `per:` | the divergence and entropy measures as the owner's auxiliaries computed by a program, or as model-query aggregates if those grow to it |
| **Show value to a manager** | one page: answer rate, time to answer, repeat incidents that a note covered, minutes saved (estimated), AI dollars, cost per useful note; with its history | dashboards; the page designer can draft one from a question (`!!make`); history and time travel | a monthly report, written by AI once a month from the numbers (metered) |

### 6.2 The parts of ergostat each piece uses

| Piece | Ergostat part | Where it is described |
|---|---|---|
| sources, notes, claims, questions, hypotheses, articles | materializations with states, fields, folds, computed fields | SPEC §5a |
| sources ↔ claims, notes ↔ notes, questions ↔ answers | `relations:`; associations with facts (`from:`, `facts:`) for evidence links; `item('ID')` reads through a relation in a computed field | SPEC §5a, *Relations*; *A computed field that reads another item* |
| the incident, ticket and chat corpus | collectors as daemons; webhooks through `intake: hooks:` | SPEC §5c; `ergostat/intake/` |
| one event in, one event out (mark a claim due when its entity changes; open a research item for an empty cell) | `type: emit` blocks, on an event, a taken item, or a goal's miss | SPEC §9.3, *Saying an event* |
| counted stocks and goals per item and per group | `sensor: {materialization, state}`, `measure: oldest`, `per: item`, `per: parent` | SPEC §8 |
| hysteresis on trimming | `onoff` with `until:`, a goal's `tolerance:` | docs/CONTROL-PATTERNS.md, *Hysteresis* |
| adapting thresholds, keeping champions, reopening on drift | `adapt:`, `champion:`, `drift:`, `anneal:` | docs/CONTROL-PATTERNS.md; SPEC §8, *Goal types* |
| a queue of research items worked one at a time | `takes:` with a lease, `order:`, `to:` | SPEC §9.5 |
| a long-lived researcher or synthesiser | a resident `ai` block, woken by events, bounded by `turns-an-hour` and the budget | docs/proposals/resident-agents.md |
| designing the knowledge base's own loops with the owner | the Supervisor, through proposals only | docs/proposals/supervisor.md |
| AI spend | `budget: {daily, max-cost}`, `ai-daily`, the AI hold | SPEC §9.1, NOTES.md |
| trust in extractors | `ergostat.trust.contradicted@BLOCK` and `@rung:ai` | SPEC §12, *Trust, as a measure* |
| asking and exploring | the model query and the Query page; SQL for what it cannot say yet | docs/QUERYING.md |
| changes to the knowledge base's own model | the change pipeline (checked, judged, written by `accept:`, undoable) | SPEC §12, *Every change to the model is an item* |

### 6.3 What is missing in ergostat (not proposed for building here)

- **Ranked text search.** Item search is substring and unranked; BM25 would live in the owner's program over items
  read from the API. A ranked search built into ergostat would be a separate decision.
- **Aggregates like entropy and divergence** are not model-query aggregates today; an owner's sensor program can
  compute them from the item listing.
- **A question box on a page** that records an event: whether one exists as a configured panel was not checked here;
  if not, it would be a Design Bible question for the owner (a new component is the owner's decision).
- **Valves to the outside** (posting an answer in a chat thread, writing an article to a wiki) are ordinary
  `actions:`, gated as the owner chooses.

## 7. Self-improvement

### 7.1 What "improving" means, measurably

| Measure | Improving means | Loops that drive it |
|---|---|---|
| answer rate | more questions accepted | L5, L7, L12, L16 |
| match rate | more answered from what exists | L9, L16, the retrieval tournament |
| time to answer | shorter median and p90 | L5, L21 |
| reuse | more notes used in 30 days | L3, L4, L13 |
| contradictions resolved | backlog smaller and younger | L6 |
| coverage | fewer empty diagnostic cells; demand-weighted gap smaller | L1, L7 |
| quality | the base's Wilson-bound distribution shifts up | L4, `champion:` on syntheses |
| freshness | more claims inside their half-life | L2, L20 |
| cost per answer | AI dollars ÷ accepted answers falls | L8, the screen thresholds |
| repeat incidents | fewer incidents whose cause the base already knew without the responder finding it | all; the outer judge |

### 7.2 Failure modes and gaming, with guards

| Failure | How it happens | Guard |
|---|---|---|
| **votes gamed** | a person or agent upvotes their own; an agent votes in bulk | one vote per voter per item; votes by agents counted apart (their rung shown) and weighted lower; a vote counts only with the question it was used for; anomaly check on a voter's volume |
| **popularity loop** (rich get richer) | the top-ranked item gets seen, so voted, so ranked | rank by the Wilson bound (punishes few votes, not few views); a small share of exploration (show a newer candidate beside the best) |
| **duplication** | many agents or people write the same note | MinHash check at write time; a new note near an existing one becomes a proposed edit of it, not a new note |
| **low-quality AI notes flooding the base** | cheap generation outruns review | AI-written items start in a lower state and count toward nothing until reused or confirmed; the AI share and cost per useful note are measured; a cap on AI items per day; the trust measure on the AI extractor |
| **stale but popular** | a much-used claim that is no longer true | use shortens the re-verify interval (cascade in §4.2); a change event about the entity marks it due (L20) |
| **fabricated or drifting citations** | a claim cites a source that does not say it | the citation check (quoted text in the source); a failed check makes the claim contested at once |
| **Goodhart on answer rate** | lowering the match threshold "answers" more questions badly | the false-match rate is held as its own goal (L16); acceptance, not matching, is what counts |
| **trimming what is rare but vital** | a runbook for a once-a-year failure gets no votes | retirement needs both low score *and* low use, and never applies to items marked as procedures for severe incidents; a person confirms |
| **coverage theatre** | filling ACH cells with weak evidence | cells weighted by diagnosticity; a cell from a secondary source counts half |
| **one person as the base** | all answers come from one expert | concentration measured (L21); routing spreads questions; notes written from their answers keep the knowledge when they move |
| **review overload** | proposals pile up and are rubber-stamped | the reviewer-load loop (L17) throttles proposals to what the owner reviews in 15 minutes a day; or `accept:` by policy where the owner chooses |
| **the base grows without bound** | nothing is ever removed | the carrying-capacity loop (L13); merging; retirement shown as a success, as a retired role is |

## 8. Ideas worth borrowing

| Idea | From | Use here |
|---|---|---|
| **Entropy** | information theory | the spread of notes over topics; a sudden drop says one topic is flooding |
| **Divergence** (KL, Jensen–Shannon) | information theory | demand vs supply over topics, one number for "is the base where the questions are" |
| **Novelty and surprise** | information theory, Bayesian surprise | a new source scored by how far its terms or entities sit from the base (low probability under the base's term model): surprising sources are read first; unsurprising ones are likely duplicates |
| **Value of information** | decision analysis | an ACH cell or a research item scored by how much it could change which hypothesis leads, or a decision; research the cells that could flip the answer, not the ones that confirm |
| **Bayesian updating of hypotheses** | statistics | each evidence cell a likelihood ratio; the hypotheses' posteriors updated; ACH's inconsistency count as the cheap version |
| **Active learning** (uncertainty sampling) | machine learning | ask the owner about the pairs and matches nearest the threshold, where one answer teaches the threshold most |
| **Forecasting and Brier scores** | forecasting | claims that predict get a probability and a date; scored when due; each claim kind's calibration measured; a source's or a person's track record kept |
| **Citation analysis** (co-citation, bibliographic coupling, h-index-like measures) | science of science | links without reading text; importance of notes and sources; a source's "h-index" in answers |
| **Systematic review** (PRISMA: records found, screened, excluded with reasons, included) | evidence-based medicine | the note template; and a flow diagram that is literally a stock-and-flow chain (found → screened → included), so ergostat's Process view draws it |
| **ACH** (Heuer) | intelligence analysis | the hypothesis × evidence matrix as items; diagnosticity; eliminate by inconsistency |
| **Knowledge half-life** | bibliometrics (citation half-life), medicine (the half-life of facts) | re-verify intervals per claim kind, estimated from how often re-verification found a claim wrong |
| **Survival analysis** | statistics | how long a claim of each kind stays true; how long a note stays used; the half-lives fitted from the record |
| **Capture–recapture** | ecology | estimate how much is not yet in the base: if two independent extractors (or sources) find overlapping sets of claims, the overlap estimates the total, and so coverage without knowing the denominator |
| **Little's law** | queueing | questions open = arrival rate × time to answer; a check on the numbers and a forecast of the backlog |
| **Zipf and Heaps' laws** | linguistics, IR | vocabulary growth tells when a topic's sources are saturating (few new terms per source: stop ingesting more of the same) |
| **Inter-rater agreement** (Cohen's kappa) | measurement | agreement between the owner and a program (or an AI) on matches, merges and stances; a rung moves down only when agreement is high |
| **Retrieval evaluation** (precision@k, MRR, nDCG) | IR | the tournament's score for retrieval recipes, on past questions with known answers |

## 9. Three starter designs

### 9.1 Design A: the incident-knowledge loop (small; AI optional)

**The corpus.** Pages and incidents, tickets and chat threads, as collected today. A resolved incident is the
primary source; its tickets and threads are secondary.

**Stocks.** Incidents resolved with no note; questions open; claims with no primary source; notes past their
re-verify date; near-duplicate pairs waiting.

**Flows.** Incidents resolved (in), notes written from a template (out of "no note"); questions asked and accepted;
claims aged and re-verified.

**Goals.** No resolved incident without a note after 3 days; no question unanswered after 2 days; no claim used in an
answer without a primary source; ≤ 5% of claims stale.

**Rungs.** Notes drafted by a program from the incident's fields (timeline, services, cause and resolution if the
postmortem has those sections), finished by a person; matching by BM25; staleness by rule. AI: none at first; later,
hard extraction of long threads only, under a small cap.

```yaml
# sketch: design A; the collectors and the incident materialization are assumed to exist as in examples/supervisor-sre
materializations:
  incident-note:
    description: one note per resolved incident, drafted from a template and finished by a person
    query: type.startswith('kb.note.')
    fields:
      state: {values: [drafted, finished, stale, merged, retired]}
      services: {type: list, fold: union}
      cause: text
      resolution: text
      verified_at: time
    relations:
      incident: page                   # the incident it was written from
      links: {materialization: incident-note, precedence: false}

stocks:
  incidents-without-note:
    unit: incidents
    sensor: {run: python3 kb/count_unnoted.py, every: 10m}    # resolved incidents with no note naming them
  questions-open:
    unit: questions
    sensor: {materialization: question, state: [asked, unanswered, researching]}
  question-age:
    unit: hours
    sensor: {materialization: question, state: [asked, unanswered, researching], measure: oldest}

goals:
  every-incident-noted: {stock: incidents-without-note, hold: "<= 0", tolerance: 2}
  questions-answered:   {stock: question-age, hold: "<= 48", per: item}

blocks:
  draft-note:                          # a program: the template filled from the incident's fields
    type: program
    agent: kb-programs
    run: python3 kb/draft_note.py
    on: {event: page.resolved}
    out: flow.notes-drafted
  match-question:                      # BM25 over notes; writes kb.question.matched or kb.question.unanswered
    type: program
    agent: kb-programs
    run: python3 kb/match.py
    takes: {materialization: question, at: asked, to: [matched, unanswered]}
  mark-due:                            # feedforward: a deploy of a service makes its notes due for a look
    type: emit
    on: {event: deploy.finished}
    emit:
      event: kb.services.changed
      item: "'kb/services'"
      data: {service: data.service}
```

**AI budget.** $0 to start. If added: about $1 a week for hard extraction of the longest threads.

### 9.2 Design B: a question-driven research base (medium; AI metered)

**The corpus.** Questions people ask (in a channel, or on the page), and whatever sources research finds: internal
docs, tickets, vendor docs, papers.

**Stocks.** Questions open by topic; research items open; sources waiting; claims stale; articles stale; AI dollars
today.

**Flows.** Questions asked → matched (cheap) or researched; research → sources → claims → notes; clusters →
articles; votes → ranking → trimming.

**Goals.** Answer rate ≥ 80% over 30 days; median time to answer ≤ 1 day; demand-weighted coverage gap ≤ 0.2; cost
per useful note ≤ $0.25; the matching threshold adapted to hold false matches ≤ 10%; trimming with hysteresis.

**Rungs.** Matching and ranking by programs; research items worked by a person or a resident AI that may only read
sources the program found (no open web) and must cite each claim; synthesis by AI, only on flagged clusters.

```yaml
# sketch: design B's control parts; the materializations are as in section 2.3
stocks:
  unanswered-by-topic:
    unit: questions
    sensor: {materialization: question, state: [unanswered, researching]}
  false-match-share:
    unit: share
    sensor: {run: python3 kb/false_matches.py --days 14, every: 1h}

goals:
  topics-answered:
    stock: unanswered-by-topic
    hold: "<= 3"
    per: topic                         # each topic held apart: a field the question materialization folds (SPEC §8)
  matching-honest:
    stock: false-match-share
    hold: "<= 0.10"
    tolerance: 0.02
    adapt:
      setting: match-threshold         # BM25 score a match must reach: ${match-threshold}
      unit: score
      start: 8
      gain: 20                         # too many false matches: raise the threshold
  best-synthesis:
    hold: ">= 0.7"                     # the winning article's acceptance on the same questions
    champion:
      scored: kb.article.scored
      of: data.article
      data: data.question_set
      score: data.accepted_share
      better: higher

blocks:
  synthesise:
    type: ai
    agent: kb-writer                   # kind: ai; its rung shown
    prompt: prompts/synthesise.md      # write from these notes only; cite each claim by note id
    takes: {materialization: cluster, at: wanted, to: [drafted]}
    affects: goal.topics-answered
budget: {daily: 1, max-cost: 0.2}
```

**AI budget.** About $1 a day at most; most days less. Synthesis is the main spend.

### 9.3 Design C: an ACH research workbench (focused; AI optional)

**The corpus.** One hard question at a time ("why does the queue back up on Mondays?", "which of three causes explains
the latency regression?") with a few competing hypotheses.

**Stocks.** Hypotheses open; empty diagnostic cells; cells judged; leading hypothesis's margin; research items open.

**Flows.** Evidence found → cells judged; hypotheses eliminated; predictions made and scored.

**Goals.** Every open hypothesis has ≥ 1 inconsistent-or-consistent cell from a primary source; empty cells with high
value of information ≤ 0; the margin between the two leading hypotheses ≥ a threshold before the question is closed;
each hypothesis states one prediction that would tell it apart, scored when due.

**Rungs.** The matrix is a table query; value of information computed by a program (how much each empty cell could
move the posterior); cells judged by a person, or by a small model on primary text with the person checking.

```yaml
# sketch: design C; evidence links are an association with facts, folded from kb.cell.judged events
materializations:
  hypothesis:
    query: type.startswith('kb.hypothesis.')
    fields:
      state: {values: [open, leading, eliminated, accepted, rejected]}
      says: text
      log_odds: {type: number, fold: add}       # each judged cell adds its log likelihood ratio
    relations:
      for: question
      evidence: {materialization: [source, assertion], from: kb.cell.judged, facts: [stance, weight]}

stocks:
  valuable-empty-cells:
    unit: cells
    sensor: {run: python3 kb/voi.py --min 0.05, every: 15m}   # empty cells whose answer could change the leader

goals:
  matrix-covered: {stock: valuable-empty-cells, hold: "<= 0"}

blocks:
  open-research:                       # each valuable cell becomes a research item: one event in, one out
    type: emit
    on: {missed: matrix-covered}
    emit:
      event: kb.research.wanted
      item: "'kb/research/' + str(data.value)"   # illustrative; the program would name each cell
      data: {why: "'a cell that could change the leading hypothesis'"}
```

**AI budget.** Optional; a few dollars per question if a small model drafts cell judgments for the person to check.

## 10. The ranking

Ranked by how much each is worth for the least AI and the least building, for an SRE at work.

| Rank | Idea | Why it ranks here |
|---|---|---|
| 1 | Questions as items; unanswered questions as the driving stock | demand is the one thing that says what knowledge is worth; everything else can be set from it |
| 2 | Incident knowledge first (design A) | the corpus is collected already; the value (repeat incidents) is visible to a manager |
| 3 | Claims tied to primary sources, with a citation check | the owner's own past practice; the cheapest guard against wrong knowledge |
| 4 | Freshness by half-life, with change events as feedforward | stale-but-popular is the most damaging failure; deploy events make it cheap |
| 5 | Demand-weighted coverage (divergence of demand and supply) | one number for "information distribution" that means something |
| 6 | AI only behind a cheap screen, under a cap, priced per useful note | turns $1000 into about $100 a year, and shows where AI pays |
| 7 | MinHash dedupe with the owner's preference, threshold adapted | the coworkers' "prefer one" step, with no AI and a bounded review load |
| 8 | Wilson-bound ranking with hysteretic trimming | sound statistics for votes, robust to small counts and flapping |
| 9 | ACH matrix as items, research ordered by value of information | the owner's mathematical research loop, generalised |
| 10 | Retrieval recipes raced on past questions (`champion:`, later `tournament:`) | the base gets better at answering with no AI and no new knowledge |
| 11 | Reviewer load held by a controller | keeps the owner's part to 15 minutes a day |
| 12 | Brier scoring of predictive claims | turns the base into something that predicts, and measures how well |
| 13 | Capture–recapture to estimate what is missing | coverage without knowing the denominator |
| 14 | Concentration of answers over people (bus factor) | an SRE manager's real worry |
| 15 | Surprise-ordered reading of new sources | spends attention on what the base does not already know |

## 11. Open questions, and the first step

### 11.1 Open questions for the owner

1. **Which corpus first?** Incidents, tickets and threads (design A) is the recommendation. Or a research topic of the
   owner's own (design B or C)?
2. **Where are questions asked?** In a chat channel (a collector reads them), on ergostat's page (a panel would be
   needed), or both? Who may ask: only the owner, or a team?
3. **Where do answers go?** Shown only in ergostat, or posted back (a valve to a thread, a wiki page)? Posting is an
   action on the world and stays gated.
4. **Who votes?** The owner only at first, or teammates? Do agents' votes count, and how much?
5. **What is a primary source at work?** Proposed: the incident's own timeline, logs, configs, dashboards and code;
   postmortems and threads are secondary. Agree?
6. **Half-lives.** Starting values per claim kind (config: 30 days, behaviour: 90, cause: 180, procedure: 60)?
   Or start with one value and let the record estimate them?
7. **Merging and trimming by policy?** These act only on the record, so `accept: all` could answer them. Or should
   they always wait for the owner?
8. **AI cap.** $1 a day for the knowledge base, apart from modelling's `ai-daily`? And may AI ever search beyond what
   a program found?
9. **Note template.** The owner's PRISMA-like template, as it was, or a lighter one for incident notes?
10. **Is the knowledge base its own system** in the model (its own pages and loops), or part of the SRE system it
    serves?

### 11.2 The recommended first step

Build design A as a model of the owner's, **with no AI**, on a copy of the SRE example's collectors:

1. Three materializations: `incident-note` (a note per resolved incident, from a template a program fills), `assertion`
   (the claims in it, each with its source), and `question`.
2. Two programs: one drafts a note when an incident resolves; one matches each question by BM25 over notes. Both
   standard-library Python.
3. Three goals: incidents without a note ≤ 2 after three days; no question older than two days unanswered; no claim
   used in an answer without a primary source.
4. One dashboard: the three goals, questions by state, notes by state, and the match rate.

Run it for two weeks and read: the match rate, the time to answer, how many notes a person had to finish, and which
questions went unanswered and why. Those numbers decide where the second loop goes (freshness, dedupe or synthesis)
and whether any AI is worth adding. Nothing here needs ergostat to change.
