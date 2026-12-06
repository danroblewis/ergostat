# Proposal: M4, reading and typography (three terms)

Status: `m4.legibility` and `m4.text` **component-validated** (their gates passed on held-out public data; not
admitted: that is the owner's decision); `m4.measure` **proposed** (declared; no data ties line length to
understanding). All three are computed and explained on every solved page, weight zero. Module M4 of the reader
model (the layout research's ARCHITECTURE §4.3 M4 L1 and H2, reading.md §1–2). Code:
`ergostat/web/ui/src/lib/layout/readers/m4-reading.ts`, parameters `readers/m4-params.json` (with datasets and
licences). The offline fitting and validation scripts live in the m4-reading work folder (`py/fit_provo.py`,
`py/fit_mnread.py`, `py/geco_check.py`, `py/gate_m4.py`), not in the repository; the data they read is never
committed. M4's fourth rule, reading order, is `m4.reading-order` (its own proposal).

## The principle

A page asks to be read in two ways: labels, numbers and titles are glanced at, prose is read word by word. Both cost
looks, and the layout sets part of that cost: the size a run of text is drawn at (below the critical print size
reading slows steeply, then stops), the width prose wraps to (each line's start costs the return sweep's corrective
look; very short or very long lines are hard to follow and uncomfortable), and how many words stand between a reader
and each answer. A page is better when the words it needs read are legible at their size and take fewer looks to
read, counted in the reader model's unit (fixations).

General, not about any page: the terms read only the skeleton's text runs (role, font, box), panel titles and a
document's length. None names a panel kind other than "document" (whose length is known), a page or a project.

## Why the existing terms cannot express it

No placeholder counts text. `redundancy` (the only M4 placeholder) counts the same answer drawn twice. `waste` and
`stretch` see a wide paragraph as white space, not as an unreadable measure. Nothing knows that a title of nine words
takes four looks and one of one word takes one, or that a font may fall below what a reader can read.

## The terms

| id | currency | level | what it counts |
|---|---|---|---|
| `m4.legibility` | hard | cell | text runs below their floor: a read run (prose, a title, a note) below 0.8 of full reading speed, a glanced run (labels, ticks, numbers) below 0.5; prose wrapped to under 25 or over 100 characters a line |
| `m4.measure` | C | cell | prose wrapped outside 45–75 characters a line: `((45 − cpl)/20)²` below, `((cpl − 75)/20)²` above, summed over runs |
| `m4.text` | F (per question) | page | the fixations to read the words of the panel answering each question: its title as a scanning reader takes it (first run), and the prose it shows as a reader who means to understand it, each slowed by its speed factor |

## Formulas

- Speed factor (MNREAD-shaped): `xh = font_px × 0.52 × 0.0213°`; `s = 1` if `xh ≥ CPS`; `s = ((log xh − log A)/(log CPS
  − log A))^γ` between the acuity limit `A` and CPS; `0` below `A`. Fitted: `CPS = 0.105°` (logMAR 0.10), `A = 0.033°`,
  `γ = 2`. `readerScale` multiplies CPS and A for an older reader (1 until the owner says).
- Word fixations: `E(L, fn, start) = σ(a + b·min(L,14) + f·fn) × (1 + max(0, c + d·min(L,14))) + s·start`, `L` the
  letters and digits of a whitespace token, `fn` a closed-class English word. Fitted on Provo (all data):
  read `a −0.50, b 0.344, f −0.51, c −0.011, d 0.082, s 0.163`; glance (first run) the same `a, b, f`, `c −0.087,
  d 0.053, s 0.170`.
- Prose whose words are not known: `chars × 0.163 + lines × 0.163` (read), the model's rate over Provo's characters.
- `m4.text` per question: `Σ_runs fixations / max(0.05, s)` for its first answering panel.

## Evidence

**m4.text** (gate: `ergostat/layout/gate.py`, status `status/m4.text.json`). Fitted on the Provo Corpus (Luke &
Christianson 2018; 84 readers, 55 texts, 2,743 words; CC BY 4.0), 70/30 split by text (seed `m4.text`). Metric: mean
squared error of each word's fixation count (mean over readers), per held-out text.

| | model | baseline: a fitted constant per letter | ceiling: reader noise | gain ± SE | passed |
|---|---|---|---|---|---|
| Provo, 15 held-out texts | 0.0545 | 0.0739 | 0.0061 | 0.0194 ± 0.0024 | yes |
| GECO English, 14 readers of a novel (transfer, never fitted; no licence stated, internal only) | 0.0948 | 0.1162 | – | 0.0215 ± 0.0009 | yes |

The architecture's own rule of thumb, one fixation per word (H2), scores 0.200 on Provo: 3.7 × the model's error.
Over 50 random text splits: word-level R² 0.72 ± 0.02 (per-letter 0.63, one per word −0.01; split-half reader
reliability 0.97); a sentence's total fixations within 8.4% (one per word 12.3%); on GECO word-level R² 0.55 (per
letter 0.44; GECO's own split-half reliability 0.82), sentence totals R² 0.92, the model 10% high (a novel reads more
easily than Provo's expository texts).

Reading rate, against the published one: the fitted rate (0.163 fixations a character, 5.86 characters a word) at the
exchange rate's 250 ms a fixation gives 248 words a minute at 66 characters a line; Brysbaert 2019 gives about 238
for silent reading of English non-fiction and 260 for fiction (from memory, to check).

**m4.legibility** (status `status/m4.legibility.json`). Fitted on mnreadR's normal-vision data (18 young adults,
regular and reverse polarity, print sizes −0.5 to 1.3 logMAR at 40 cm; GPL-2), leave one reader out. Metric: RMSE of
log10 reading speed at print of 0.3 logMAR and smaller, the reader's maximum speed taken from its large print only.

| | model | baseline: no size effect (today) | ceiling: test-retest (the other polarity) | gain ± SE | passed |
|---|---|---|---|---|---|
| MNREAD, 36 held-out reader × polarity curves | 0.233 | 0.471 | 0.165 | 0.238 ± 0.018 | yes |

The research's declared prior (CPS 0.2°, acuity CPS/3, γ 1) scores 1.35, worse than no size effect: young normal
readers read at full speed well below 0.2°. Polarity changes nothing (maximum 196 against 194 words a minute), so dark
theme needs no other floor. Not transferred: no second public MNREAD set was at hand.

**m4.measure**: declared (Bringhurst 1992; Dyson 2004). Its validated part is in `m4.text`: each line's first word
costs 0.16 more fixations (the return sweep), so prose over more, shorter lines takes more looks. That predicts
26-character lines read 2.6% slower than 80-character ones; published speed effects range from none (Bernard et al.
2002) to 28% (Duchnicky & Kolers 1983), so the comfort band stays a declared preference, not a fitted cost.

## What it would make worse

- `m4.text` favours short titles and fewer shown words: a page could drop prose that is worth reading. It must be
  read together with M8's coverage (what the words answer), never alone.
- `m4.legibility` with `readerScale` 2 (a reader whose critical print size is twice the young adults', near the
  research's 0.2°) marks every 14 px title and 11–12 px label on chirp's Overview below its floor (17 read runs and
  21 glanced of 52); with 1 or 1.5, none. Which reader the page is for is the owner's decision.
- Words are counted from titles and a document's length only: text runs of unknown length (notes, a stat's "said")
  cost nothing yet.

## What only the owner can decide

The reader profile (`readerScale`), whether `m4.text`'s title cost should vote at all before pages write their
questions, and admission.
