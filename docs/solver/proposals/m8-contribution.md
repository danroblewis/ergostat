# Proposal: M8 contribution and coverage (m8.coverage, m8.unfold, m8.answer-looks, m8.redundancy)

Status: **proposed**, all four (computed and explained on every solved page, weight zero). Status files:
`ergostat/web/ui/src/lib/layout/status/m8.*.json`. Code: `lib/layout/readers/m8-contribution.ts`. Tests:
`tests/test_layout_m8_contribution.py`. ARCHITECTURE §4.3 M8; components.md §5.

**Principle.** A page is for its questions. A panel is worth what it answers that nothing else on the page answers,
as well as its form lets a reader answer it; a second panel that says the same thing is looked at and brings nothing
new; an answer in the folded row costs an unfold; an answer left off is a missing answer.

**Why the existing terms can't say it.** The placeholders count by panel: `coverage` asks whether each view has its
most important panel, `omitted` charges a folded or dropped panel its importance, `redundancy` fires only when two
panels have the same query text. None knows what a panel is *about*: three cost charts each answer a third of "what
does it cost over time", a drawing's parts each answer their elements' share of "how is it built", a table of the top
consumers does not answer "how does spend change over time", and two different queries can say the same thing.

**Formula.** Over the page's questions (questions.ts: candidates.py's views and each given panel's own; weights the
panels' importance, all inferred):

- *What a question is about*: things `(source, field, over time | over rows)` read from its panels' model queries (the
  steps' nouns after the slice; `show` fields, keys like name and id left out when other fields are shown; a series
  or a count by time is over time), or the model's elements a drawing draws (new facts `queries`, `elements` in
  facts.ts). A whole source (`*`) is expanded into the fields the page's panels show of it.
- *How well a panel answers a thing*: `q_p(a) = eff(form_p, kinds(u)) · match(p, a) · kept_p`; `match` 1 for the
  same field, 0.5 for a whole source against one field, ×0.25 for the same field over the other dimension, 0 for
  a whole source over the other; `kept = 1 / (1 + hidden)` from the chosen form; the kinds of question (Amar, Eagan
  & Stasko's ten) read from the query's verbs (`sort`, `first`, `where`, a series, `count by`, a state).
- *Coverage* `V = Σ_u w_u · mean_a max_{p shown} q_p(a)`: monotone and submodular (Nemhauser, Wolsey & Fisher 1978),
  so a duplicate adds nothing and greedy selection is within 1 − 1/e.
- Per question: `E_u = 1 − coverage by what is shown or folded` (**m8.coverage**, E); `A_u = the share only a folded
  panel gives` (**m8.unfold**, A); `F_u = F0 · ratio(form, kinds)`, F0 = 3 looks (**m8.answer-looks**, F; a question
  nothing answers is looked for: F0).
- *Redundancy* (**m8.redundancy**, F): for each shown panel, `share = 1 − (its marginal coverage) / (its coverage
  alone)`; value `Σ share · F0`, looks that bring nothing new.

`eff` and `ratio` are **flat** in the repository (every form alike: 1 and 1). The table fitted below is not shipped.

**Evidence.**

- *Quality by form and question* (the `eff` table): Saket, Endert & Demiralp 2019, 5 forms × 10 questions × 2
  datasets, 5,219 crowdsourced answers (github.com/gtvalab/ChartsEffectiveness, no licence stated: research only).
  Penalised logistic model `question + form + question × form`, interaction penalty by 5-fold CV inside the
  training dataset. Held out across datasets, in bits per answer (higher is better):

  | fit → scored | question × form | baseline: question alone (form never matters) | ceiling: 5-fold CV inside the scored set | gain ± SE |
  |---|---|---|---|---|
  | Cars → Movies (n 2,549) | −0.6278 | −0.6429 | −0.6281 | 0.0151 ± 0.0044 (3.4 SE) |
  | Movies → Cars (n 2,670) | −0.5892 | −0.6065 | −0.5879 | 0.0173 ± 0.0038 (4.5 SE) |

  It reaches the within-dataset ceiling (1.02 and 0.93 of the way from the baseline) and 37–44% of the way to the
  in-sample cell means. Rank of the five forms within a question, Spearman: 0.44 and 0.54 (the within-dataset CV
  gets 0.19 and 0.27). The SE is over answers; the data has no participant ids, so it is optimistic.
- *Looks by form* (the `ratio` table): the same study's answer times, as a ratio to the question's mean (log),
  Cars → Movies: rmse 0.091 against 0.182 for "form never matters", Spearman 0.85. Seconds to fixations is a
  declared conversion with no eye data behind it.
- *Coverage and redundancy*: declared (submodular coverage; the redundancy effect, Sweller 1994). No public data has
  several views answering one question; untested.

**The gate.** The `eff` table passes its component test (above, ergostat/layout/gate.py's paired bootstrap, two SE).
The terms stay **proposed**: (1) the table cannot ship until the owner decides on research-only data (ARCHITECTURE
§10.9), so the shipped terms run flat; (2) coverage, overlap and redundancy have no held-out test, only their unit
tests (a duplicate adds nothing, submodularity on random subsets, parts answer their shares); (3) no ergostat-native
check yet (the owner's picks between layouts that differ in what they show, or in duplicates).

**What it predicts on chirp's solved Overview** (main's solver, 2026-12-06 dump): the page covers 23.4 of the 33.1
its panels could; the heaviest unanswered question is "What waits for me to decide?" (2 decisions waiting, weight
3.0, offered and not placed), then the items, runs and events views; nothing shown is redundant once the three cost
charts are read as parts of one figure; the stock-and-flow drawing's third part, the top consumers and the
Modelling note are behind the fold (3.6 weighted unfolds).

**What it would make worse.** Voting, it pulls toward pages that answer more of the offered questions, so a page
grows unless another term (M7 complexity, M1/M2 reach) pushes back; question weights are the importance placeholders,
so it inherits their guesses; reading "what a panel is about" from query text misses equal things named differently
(`inbox` and `materializations where name = ergostat.inbox`) until scope facts say which model elements each query reads;
with flat tables it cannot prefer one form over another for the same answer (M3 does that).
