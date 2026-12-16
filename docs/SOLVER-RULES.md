# The page solver's rules

The accepted rule set of the page solver (`ergostat/web/ui/src/lib/layout/`), under invariant 14 (*solved, not
composed*; *the rules are mostly fixed*: CLAUDE.md, NOTES.md). The solver is given **facts** (what each candidate panel
is, what its answer looked like, the forms it can take, its scope in the model) and **rules** (hard constraints it never
breaks, and terms it minimises). This page lists the rules. Facts are added freely; rules are not.

`tests/test_solver_rules.py` holds the code to this page: it fails when `terms.ts` `TERMS` (each term's id, weight and
threshold), the registry's status files (an admitted term must be accepted here; a proposed or component-validated one
listed under the proposed rules with that status), `solve.ts` `HARD` (and its `// hard: <id>` comments, where each is
enforced), the critic's checks (`ergostat/layout/critic.py`, `ergostat check --layout`) or the constraint backends'
named rules (`asp/page.lp`, `ergostat/layout/z3page.py`) differ from the tables below.

Status: **accepted** (the owner has reviewed the solver as it stands, 2026-12-05 to 12-06), **flagged** (in the default
set and behaving as before, but found by the audit of 2026-12-06 to be too specific: the owner decides, see
[Flagged for review](#flagged-for-review)), **proposed** (written, off by default, waiting for the owner).

Every term is marked a PLACEHOLDER in the code: a count of a published regularity standing in for a reader model
(eye movement, memory, perception, reading, motor control) that the research phase is to bring. A placeholder replaced
by its model behind the same id, with the same principle, is still a changed rule: it goes through the process below.

## How a rule changes

1. **A proposal**, `docs/solver/proposals/<name>.md`: the general principle in plain words (what any good page does,
   never what this page should look like); why the existing rules and facts cannot express it (most wrong outcomes are
   a missing or wrong fact, or a model defect, and are fixed there instead); its formula; its evidence (a source, the
   owner's read of a solved page, a measured outcome on the benches); what it would make worse, and on which pages.
2. **A review** by someone other than the author (another agent, or a person), written under the proposal.
3. **The owner decides.** Until then the rule ships **off by default**: a term in the registry (`registry.ts`, listed
   in `readers/index.ts`) with its status file (`status/<id>.json`) saying `proposed` or `component-validated`,
   computed and explained but never voting, and listed under [Proposed rules](#proposed-rules-reader-models); a hard
   rule in `solve.ts` `HARD` with `proposed: true`, not enforced unless asked, listed below as proposed. Accepted: its
   status says `admitted` (or it moves into `HARD`), and its row here says accepted, in the same commit.

A changed weight or threshold is a changed rule. A rule may be removed the same way. What needs no proposal: a new
fact (a field of `PanelFacts`, a form a component offers, what a candidate is about), a bug fix that makes a rule do
what its row here says, and the search's method (`solve.ts`'s search is abstracted and replaceable).

**A test of a rule:** would you write it for any page of any model? A rule that names a panel, a kind of page, a
materialization, a model or an example, or that says "X comes first" or "Y is never folded", is if/then behaviour for the
case in front of you: give the solver the fact that makes X matter instead, and let the terms place it.

## The terms (soft: minimised, in demerits)

The fifteen placeholders (`terms.ts` `TERMS`; each `admitted` in its registry status file), which vote in the default
`weighted` scoring; and the proposed scope terms (`terms.ts` `PROPOSED`), off unless a page asks for them
(`solve(page, {proposed})`). A candidate's score is Σ weight × value (fixed point, ×1000). A candidate under every term's threshold is good enough
and taken at once (satisficing). Columns: id, kind, the principle, its formula in one line, weight, threshold, source,
status.

| id | kind | principle | formula | weight | threshold | source | status |
|---|---|---|---|---|---|---|---|
| `adequacy` | term | What a page varies on, a reader can narrow. | for each dimension some panel can write that 3 or more shown panels split on: (panels narrowed by nothing / panels) × log2(its distinct values) × 1.5; plus 0.5 per filter beyond 4 | 1 | 0.75 | Hick-Hyman (information of a choice); information foraging (Pirolli & Card) | accepted |
| `placement` | term | A filter is seen before, and next to, what it changes. | per filter: 0.3 (it must earn its place) + 0.5 per unrelated panel between its writer and its last reader + 0.25 per reader not under its writer's columns + (time axes under one range − 1) + 0.5 for a range writer of spans drawn whole when a strip would do | 1.5 | 1 | spatial contiguity (Mayer); Gestalt proximity | accepted |
| `position` | term | What matters most is where the eye lands first. | Σ importance × (1 − max(0.05, e^(−y / 1.5 screens)) × (1 − 0.15 × column / 12)) / Σ importance | 10 | 0.2 | the F-pattern (Nielsen); attention falls with scroll depth | accepted |
| `hidden` | term | A smaller form costs what it leaves out, as much as the panel matters. | Σ form's hidden demerits × max(0.5, importance) | 2 | 1.5 | the component contract's skeletons (what each form drops) | accepted |
| `waste` | term | White space that carries nothing is waste; a page is not padded. | 2 × (Σ (row height − panel height) × width + 0.5 × an unfilled row end) / a screen's area | 1 | 1.5 | Tufte, data-ink | accepted |
| `stretch` | term | A panel is no wider than its content needs. | 2 × Σ (width − natural width) × height / a screen's area, for a panel wider than 1.15 × its natural width | 3 | 0.4 | the owner's read, 2026-12-06 ("it's just wide because my window is wide"); Tufte | accepted |
| `family` | term | One figure in parts is read side by side. | Σ over figures in parts (rows it spans − 1) | 1.5 | 0 | Gestalt proximity; small multiples (Tufte); the owner's read of the costs, 2026-12-06 | accepted |
| `length` | term | A page is read in a glance: short, its weight on the first screen. | max(0, screens − 1.5) + 2 × (1 − share of the given panels' importance on the first screen) | 2 | 1 | the owner, 2026-12-05 ("these are very long"); scrolls are actions | accepted |
| `load` | term | A screen asks a reader to hold little. | 0.5 × max(0, chunks − 4)² + max(0, panels on the first screen − ⌊22 / 3⌋) | 0.5 | 1 | Cowan (about four chunks); the owner's glance budget (15 to 30 eye movements) | accepted |
| `motor` | term | Every gesture's target is easy to hit. | 3 per filter whose writer's form lost its gesture + 1 per target under 24 px | 1 | 0.5 | Fitts; WCAG 2.2 SC 2.5.8 | accepted |
| `stability` | term | What a reader learnt of where things are is kept. | moves since this viewer's last layout in this band: a row 2, a span 1, a form 1, the order 3, a panel shown or gone 1, a filter 2 | 3 | 0 | location memory (spatial memory in interfaces) | accepted |
| `author` | term | The YAML's sizes are preferences, a tie-break. | 3 × (panels whose span differs from the YAML's size) / panels | 0.1 | Infinity | the author's preference (invariant 14: everything in a page's YAML is a preference) | accepted |
| `redundancy` | term | The same answer is not drawn twice. | 1.5 per pair of panels of one query, narrowed alike, neither feeding the other nor a strip | 1 | 0 | redundancy (reading) | accepted |
| `omitted` | term | Folding or leaving out a panel the author wrote costs what it would have answered. | Σ importance of given panels folded (prose × 0.15, empty × 0.05) and left out (empty × 0.1) | 1 | 1 | contribution (what a panel answers) | accepted |
| `coverage` | term | A page answers the questions its query can answer. | Σ over the questions its query's plan and panels answer: 1 − (importance of the best shown panel answering it / the best possible; folded counts half) | 1 | 0.6 | coverage of questions; the owner, 2026-12-05 (pages are their base query) | accepted |
| `content-first` | modifier | On an item's page, what the item says comes before how it was made. | a panel's share of content c (1 for a `show … its content` query; 0 for any other panel of an item page but its head; else none): importance × (0.4 + 1.2c); prose not cut when c ≥ 0.5; `coverage`'s unanswered question × (0.4 + 1.2 × its panels' greatest c); `hidden` × (1 + c) | (in those terms) | | docs/solver/proposals/content-emphasis.md | accepted (owner: shipped on) |
| `together` | term | What the model joins, the page puts near; separable parts are not interleaved. | Σ over scoped panel pairs Jaccard(elements) × (reading-order distance − 1) / panels + 1 per panel of a disjoint part between a part's own | 0.5 | 0.5 | Gestalt proximity; Tufte ("adjacent in space"); [proposal](solver/proposals/scope-terms.md) | proposed |
| `multiples` | term | One question asked of several parts is drawn alike (small multiples). | per question over 2 or more scopes: (widths − 1) + 0.5 × (forms − 1) + 0.5 × panels off its column | 0.5 | 0.5 | Tufte, small multiples; [proposal](solver/proposals/scope-terms.md) | proposed |
| `spine` | term | A page covers the model's parts along the view that best organises it. | the least, over views cutting the slice into 2 or more parts, of the share of its parts no shown panel is about | 1 | 0.34 | `coverage` over the model's parts; [proposal](solver/proposals/scope-terms.md) | proposed |
| `sameParts` | term | The same answer is not drawn twice, judged by the parts it shows. | 1.5 per pair of one question and kind whose element sets overlap 0.9 or more (Jaccard) | 1 | 0 | `redundancy` over element sets; [proposal](solver/proposals/scope-terms.md) | proposed |

## The hard rules (never broken by a candidate)

| id | kind | principle | where enforced (solve.ts) | status |
|---|---|---|---|---|
| `legible-forms` | hard | A panel is drawn only in a form legible at its width that keeps every gesture its role needs. | `Rows.formsAt`; the vocabulary's ladder (built, fits, legal) | accepted |
| `grid` | hard | The textbook grid: twelve columns, each band's spans and most panels a row; a row never crosses a titled row. | `SPANS`, `MOST_IN_ROW`, `combos`, the runs in `Rows.lay` | accepted |
| `one-writer` | hard | One writer per name; a panel writes at most one click's name; a repeated row's panel writes none. | `hierarchyOk`, `optionsOf` | accepted |
| `writers-first` | hard | A filter's writer is read before every panel it narrows (the YAML's own links too). | `legal` | accepted |
| `reader-needs-writer` | hard | A panel narrowed by a name the YAML's gesture sets is never shown without that gesture's panel (relaxed, and said in the log, only when no candidate is legal). | `score` | accepted |
| `linked-stays` | hard | A panel that writes or reads a filter in force is never folded or left out. | the presence moves | accepted |
| `head-first` | hard | The page's heads (the query bar, then its title document) are first, before any other panel, alone in their rows, and on the page from the start. | `legal`, `Rows.lay`, the first adds | accepted |
| `lead-first` | hard | What the page is for (a panel marked lead) is read first after the head, and on the page from the start. | `legal`, the first adds | flagged |
| `no-empty` | hard | A panel with nothing to draw takes no place (left off; quiet and empty drawn as nothing, alone); when every panel is empty, the most important one says why. | `gone`, `Rows.lay` | accepted |
| `says-something` | hard | A page never says nothing when its query has something to show. | `score`, the first adds | accepted |
| `important-stays` | hard | A given panel of importance 2 or more is never folded or left out. | the presence moves (`givens`) | flagged |
| `adds-answer` | hard | A candidate is added only when coverage or filter adequacy falls, never for a side effect of laying the page out. | the first adds, the presence moves | flagged |
| `family-together` | hard | One figure in parts: a row never ends inside it, its parts in one row are one width, and they fold together. | `Rows.lay`, the presence moves | accepted |
| `separable-links` | hard | No filter link between two panels of truly separable parts of the model, except on time. | `optionsOf`, only when a page asks for the proposed rules ([proposal](solver/proposals/scope-terms.md)) | proposed |

The search itself (greedy start, coordinate descent over the filters, best-improvement presence moves, local search of
the order, kicks, the exhaustive race on small pages, `K_BEST`, `REORDER_MARGIN`, the work budget) is method, not
rule: replaceable without a proposal so long as the rules above are what it optimises.

## The critic's checks (`ergostat check --layout`)

The critic (`ergostat/layout/critic.py`) judges any layout, hand-written or solved, in findings; only what the
architecture marks ready votes (weight above 0). It is the outside check of the solver's outcome, so its list is held
the same way.

| id | kind | what it finds | weight | source | status |
|---|---|---|---|---|---|
| `label-floor` | critic | Text under 10 px. | 1 | Legge & Bigelow 2011 | accepted |
| `target` | critic | A gesture's target under 24 px, or a form that drops a declared gesture. | 1 (0.5 when spaced) | WCAG 2.2 SC 2.5.8 | accepted |
| `hidden` | critic | What the drawn form leaves out at this width. | 1 | the vocabulary's skeletons | accepted |
| `reading-order` | critic | A writer after a reader, or a writer no one reads. | 1 | reading order | accepted |
| `gap-ratio` | critic | A filter's group not told apart by a gap at least twice the gaps inside it. | 1 | Oyama 1961; ARCHITECTURE M3 | accepted |
| `machado` | critic | Red against amber for colour-vision deficiency. | 1 | Machado et al. 2009 | accepted |
| `apca` | critic | Muted and red text contrast in the dark theme. | 1 | APCA (apca-w3 0.1.9) | accepted |
| `empty` | critic | A panel with nothing to draw. | 2 | the owner's read, 2026-12-06 | accepted |
| `scroll` | critic | Data behind a sideways scroll. | 2 | the owner's read, 2026-12-06 | accepted |
| `stretch` | critic | Width with nothing in it. | 1 | the owner's read, 2026-12-06 | accepted |
| `prose` | critic | Words with no figure. | 0.5 | the owner's read, 2026-12-06 | accepted |
| `parts` | critic | A drawing of parts not connected, or wired to nothing. | 1 | the owner's read; invariant 8 | accepted |
| `glance` | critic | Panels reached within the glance budget. | 0 | the owner's parameter | accepted |
| `questions` | critic | The questions the page answers, inferred. | 0 | inferred | accepted |
| `wm3` | critic | A reader's distance from its writer, in degrees. | 0 | WM-3 (unverified) | accepted |
| `heer` | critic | Sparklines under Heer's 24 px knee. | 0 | Heer, Kong & Agrawala 2009 | accepted |

## The constraint backends (prototypes, behind a switch)

Two constraint models solve the same page as a constraint problem, each off unless `localStorage
ergostat.solver.backend` asks for it (docs/solver/proposals/solver-backends.md, constraint-model.md; docs/solver/MODEL.md,
THRESHOLDS.md). Their named rules are held to these tables the same way; the whole of each backend is proposed until
the owner makes one the default.

| id | kind | what it says | status |
|---|---|---|---|
| `grid` | asp | the textbook grid: the band's spans, a few panels a row, each row filling its twelve columns | proposed |
| `scope` | asp | a titled row's panels are one section, in rows of their own | proposed |
| `head` | asp | the page's head first, alone | proposed |
| `purpose` | asp | what the page is for is read first after the head, top left (as `lead-first`: flagged) | proposed |
| `purpose_first` | asp | what the page is for is on the first screen (as `lead-first`: flagged) | proposed |
| `family` | asp | one figure in parts stays together | proposed |
| `filters` | asp | a filter's panel is on the page, keeps its gesture, sets one name, and is read first | proposed |
| `axes` | asp | time charts under one range share their left edge and width | proposed |
| `once` | asp | the same answer is never drawn twice; a question is answered by its best panel | proposed |
| `glance` | asp | the first screen holds no more panels than a glance takes in | proposed |
| `important` | asp | every question of importance 2 or more is on the page, not folded (as `important-stays`: flagged) | proposed |
| `legible` | z3 | every panel is legible at its size: no words under 10 px, no plot under its floor | proposed |
| `dense` | z3 | every panel's data-ink is at least 50% of its ink and its density at least 3 data ink per 100 px^2 | proposed |
| `conveys something` | z3 | every panel conveys at least one takeaway at its size | proposed |
| `not redundant` | z3 | one answer drawn once: one component a section (by construction: a section has one place and one choice) | proposed |
| `more novel than shared` | z3 | every panel conveys more importance no other panel conveys than importance another panel also conveys (redundancy is soft) | proposed |
| `no overlap` | z3 | no two panels overlap | proposed |
| `shelves` | z3 | panels side by side start at the same top (the grid's rows; off: masonry) (off in the model) | proposed |
| `packed` | z3 | every panel rests on the page's top or on a panel above it, and its left and right edges touch the page's edges or a panel beside it | proposed |
| `first screen filled` | z3 | the first screen conveys at least 70% of the importance of the 4 most important takeaways (the owner's decision, 2026-12-07: importance, not area) | decided |
| `said once` | z3 | no proposition (takeaway key) said by two panels anywhere on the page; which one says it is the rest of the model's; never given up when the rules cannot all hold | decided (the owner, 2026-12-07: "yes, never show the same takeaway twice, choose the best option considering other things in the model"; first proposed for the first screen only) |
| `no holes` | z3 | the first screen's holes, measured by the packer after growing each panel within its height range, at most 5% of it, loosened 5% at a time to 75% covered (the owner's request, 2026-12-07: "we try to fill it if at all possible") | proposed |
| `page length` | z3 | the page is at most 4 screens long | proposed |
| `relevant` | z3 | every panel's part is at most 1 step from the subject in the scope graph | proposed |
| `takeaways on the page` | z3 | every takeaway of importance 5 or more is conveyed on the page (off in the model) | proposed |
| `takeaways first` | z3 | every takeaway of importance 8 or more is conveyed on the first screen, and the single most important one | proposed |
| `off shown first` | z3 | a part that is off, at the subject or one step from it, is on the first screen | proposed |
| `fits` | z3 | the first screen's panels fit on it (their area at most its area; then placed by the packer) | proposed |
| `first-screen load` | z3 | the first screen asks at most 60 chunks: its takeaways and the elements they rest on | proposed |
| `eyes: answer in the top band` | z3 | the top takeaway's answer element starts within 320 px of the page's top | proposed |
| `eyes: competing numbers` | z3 | at most 4 large numbers on the first screen | proposed |
| `no wider than needed` | z3 | a preference (soft, weight 1): a panel drawn no wider than the narrowest of its renderings that conveys the same takeaways (off; docs/solver/proposals/review-1.md) | proposed |
| `coverage counts what is so` | z3 | the aspirations (the page's and the first screen's coverage) count only takeaways drawn from data: not an absence ("held steady", "none off"), a bare count or a list of ids (off; docs/solver/proposals/review-2.md) | proposed |
| `earns its place` | z3 | every panel conveys at least one takeaway drawn from data, not only an absence, a bare count or a list of ids; given up just before `conveys something` (off; docs/solver/proposals/review-3.md) | proposed |
| `eyes: looks` | z3 | the top takeaway's answer is found within 6 looks (its panel alone, M1+M2 over its elements) (off in the model) | proposed |

## Facts and hard rules every page keeps

Facts are measured on each panel's answer at load (`lib/layout/facts.ts`); the hard rules below hold on every layout
the search may return (`lib/layout/solve.ts` `legal`, the presence rules). A test of a solved page checks these, never
a position the solver chooses.

| fact | where it comes from | the hard rule |
|---|---|---|
| `head` | a document with crumbs or the page's top heading; the page's query bar | the page starts with a head, full width, never folded |
| `query` | the panel is the page's query bar (kind `page-query`) | of the page's heads, the query bar is first, above any other head (the page's summary document after it): the page's query is first on every page (the owner's standing decision, `lib/pageQuery.ts`) |
| `lead` | what the page is for (a system's work done) | read first after the head |
| `empty` | its answer has nothing to draw (no rows, series, nodes or events; or no information: every shown cell blank, no reading) | never on the grid; a page whose every question is empty keeps its most important one to say why |
| `none` | the panel declares `none_is_answer: true` and its answer is empty now | not `empty`: its empty words are its question's answer, information like any other, on the page |
| `waits` | its query reads a name a panel of the page sets (a click's `set:`, read as `$name` or SQL's `:name`) | not `empty` at load: its answer waits on a choice made after the page is laid out |
| a diagram of another shape | a diagram panel whose model query answers as a table or series | not `empty`: it says what it needs (a fault its author must see) |
| writer before reader | a filter and the panels it narrows | the writer is read first |

**An answer of none is not nothing to draw.** "Nothing to draw", "not measurable yet", "no readings in the window yet"
are placeholders: the panel has nothing to say, and the solver leaves it off (the owner, 2026-12-06: an empty state is
"the opposite of information"). But some panels ask a question whose answer can be none, and their empty words say that
answer: the Inbox asks "what waits for me to decide?", and "Nothing waits for you." answers it. A panel says which it is
with `none_is_answer: true` (spec/dashboards.py `OPTIONS`): a fact about its answer, declared where the question is
written, never a special case in the solver. Today it covers:

- the Inbox page's `decisions` panel ("Waiting for you", `lib/designs/current.json`): "Nothing waits for you.";
- the Inbox materialization's own question `waiting` (modelquery/candidates.py `OWN["ergostat.inbox"]`), the same;
- the Goals page's `attention` panel: "Nothing needs attention: no goal is stuck or correcting, nothing to tidy."

Not covered, on purpose: "No readings in the window yet", "Not measurable yet", "Nothing chosen" and the like, which say
the panel has nothing yet, not an answer. The system's `decisions` question on other pages is `quiet` instead (a page
about a system says nothing of decisions while none waits).

A panel that would say nothing when empty is `quiet: true` instead (not drawn at all); one that is neither has a
placeholder and is left off while empty. The critic (`ergostat/layout/critic.py`) reads the flag alike.

## Proposed rules (reader models)

Each is a term in the registry (`ergostat/web/ui/src/lib/layout/registry.ts`), listed in `lib/layout/readers/index.ts`,
with its status in `lib/layout/status/<id>.json` and its written proposal in `docs/solver/proposals/<id>.md`. A
proposed term is computed and explained on every solved page (the layout's `reader`) and votes only once its
validation gate has passed (`ergostat/layout/gate.py`) and the owner has admitted it (invariant 14).

| id | module | currency | level | status | says |
|---|---|---|---|---|---|
| m1.prior | M1 eye attention | E | row | proposed (validated on one screen only) | Each answer is placed where eyes land on a screen regardless of its content (UEyes' fitted top-left prior): the chance a glance never reaches its panel. ([proposal](solver/proposals/m1-attention.md)) |
| m1.glance | M1 eye attention | E | page | proposed (validated on one screen only) | Each answer gets a share of the glance (position, and what its parts are: words, numbers, marks, their size): the chance a glance of the owner's length never lands on it. ([proposal](solver/proposals/m1-attention.md)) |
| m2.ttff | M2 eye paths | F | page | proposed (validated on one screen only) | Expected fixations before the eye first lands on a panel that answers each question, counted within the glance budget (E[min(T, 15)]), from a gaze-transition chain over the page boxes fitted on UEyes. ([proposal](solver/proposals/m2-paths.md)) |
| m2.reach | M2 eye paths | E | page | proposed (validated on one screen only) | The chance no panel answering a question is reached within the glance budget (15 fixations), from the same chain. ([proposal](solver/proposals/m2-paths.md)) |
| m2.order | M2 eye paths | E | page | proposed | The chance the eye reaches a reader before the filter that narrows it (read as if unnarrowed), from the same chain. ([proposal](solver/proposals/m2-paths.md)) |
| m3.misread | M3 perception | E | row | component-validated | A value read off a chart drawn shorter than the precision its question needs is misread: no loss above the knee, more for each halving below it. ([proposal](solver/proposals/m3-perception.md)) |
| m3.find-off | M3 perception | F | page | proposed (validated on one screen only) | The looks it takes to find what is off: a red word guides the eye only from near it, so it is found by reaching its panel. ([proposal](solver/proposals/m3-perception.md)) |
| m3.grouping | M3 perception | E | page | proposed | Panels meant to be read together (a filter and what it narrows, one figure in parts, a titled row) are seen together: nearer their fellows than anything else, aligned, or under one heading. ([proposal](solver/proposals/m3-perception.md)) |
| m4.legibility | M4 reading | hard | cell | component-validated | Every run of text is big enough to read: prose and titles at 0.8 of full reading speed or better, labels at half, and prose wraps to 25-100 characters a line. ([proposal](solver/proposals/m4-reading.md)) |
| m4.measure | M4 reading | C | cell | proposed | Prose wraps at a comfortable 45-75 characters a line. ([proposal](solver/proposals/m4-reading.md)) |
| m4.text | M4 reading | F | page | component-validated | The fixations it takes to read the words of the panel answering each question: its title in passing, its prose to understand it. ([proposal](solver/proposals/m4-reading.md)) |
| m4.reading-order | M4 reading | hard | page | proposed | The order the boxes are read in (XY-cut) is the layout's own order, and every filter is read before what it narrows. ([proposal](solver/proposals/m4.reading-order.md)) |
| m5.chunks | M5 memory | E | page | component-validated | What a question asks the reader to hold at once (each filter in force set away from its panel, its legend's series and scales) beyond about four chunks is a chance the answer is read wrong. ([proposal](solver/proposals/m5-memory.md)) |
| m5.split | M5 memory | F | page | proposed | What must be read together (a filter and what it narrows, a legend and its marks) costs a look back when it is apart: none within the fovea, one by 10°, one more across the fold. ([proposal](solver/proposals/m5-memory.md)) |
| m5.relearn | M5 memory | F | page | proposed | Moving a panel the reader has learnt the place of costs the looks to find it again over the next visits, in proportion to how well it was learnt; rescaling it costs almost nothing. ([proposal](solver/proposals/m5-memory.md)) |
| m6.targets | M6 motor | hard | page | component-validated | Every filter's gesture target is big enough to hit: 24 px with a mouse, 44 px in the narrow band. ([proposal](solver/proposals/m6-motor.md)) |
| m6.reach | M6 motor | A | page | component-validated | The actions it takes to use a filter: the decision to act, pointing at its target from what was being read, the click or drag, and choosing among its values. ([proposal](solver/proposals/m6-motor.md)) |
| m6.scroll | M6 motor | A | page | proposed | A filter's readers off its screen cost a scroll there and back, and finding one's place, each time it is used. ([proposal](solver/proposals/m6-motor.md)) |
| m6.forage | M6 motor | A | page | proposed | What a missing filter costs: each panel that splits on a dimension nothing narrows makes the reader find one value's rows by eye, every time. ([proposal](solver/proposals/m6-motor.md)) |
| m7.complexity | M7 comfort | C | page | proposed | The first screen is no busier than the ceiling: its predicted edge density (a density per part role, from the components' skeletons) above c* costs its share of excess. ([proposal](solver/proposals/m7-comfort.md)) |
| m8.coverage | M8 coverage | E | page | proposed | Each of the page's questions is answered by what is shown, as well as its form lets a reader answer it; the share not answered is a wrong or missing answer. ([proposal](solver/proposals/m8-contribution.md)) |
| m8.unfold | M8 coverage | A | page | proposed | The part of a question's answer that only a folded panel gives costs an action (an unfold) to read. ([proposal](solver/proposals/m8-contribution.md)) |
| m8.answer-looks | M8 coverage | F | page | proposed | Reaching an answer in the form that gives it takes the looks that form needs for that kind of question (flat until the fitted table ships). ([proposal](solver/proposals/m8-contribution.md)) |
| m8.redundancy | M8 coverage | F | page | proposed | Looks spent on a panel that answers only what other shown panels already answer bring nothing new. ([proposal](solver/proposals/m8-contribution.md)) |

## How the terms are combined (scoring modes)

`registry.ts` scores a candidate layout in one of three modes; the page's address (`?scoring=`) or
`localStorage["ergostat.solver.scoring"]` picks it, and the default is `weighted`.

| mode | what votes | score | use |
|---|---|---|---|
| `weighted` (default) | the fifteen placeholders (`terms.ts`) | Σ weight × value, demerits | every page today; no page moves because of the reader models |
| `currency` | every **admitted** term; a placeholder until an admitted term `replaces` it | the tuple (H, S, J), J in fixation-equivalents (λ_A 5, λ_E 10, λ_C 1) | identical to `weighted` until the owner admits a module term |
| `validated` | admitted **and component-validated** terms, as if admitted | the same tuple | an experiment only, for the judging page: what the validated reader models would do to a page before the owner decides on any. It admits nothing |

Two rules of the combination, settled at integration (2026-12-06), both from ARCHITECTURE §4.2 and §4.4:

- **One way of failing enters a question's noisy-OR once.** E terms combine as `1 − Π(1 − p)` because independent
  ways of failing need no weights. `m1.prior`, `m1.glance` and `m2.reach` are three estimates of one way of failing
  (the answer's panel is not looked at within the glance: `Term.failure = "unseen"`), so they enter as their mean.
  Counted as three independent failures they made a panel below the fold cost about as much as one not on the page.
- **A missing answer is never cheaper to find than a present one.** `m2.ttff` counts fixations within the glance
  budget (E[min(T, B)]); a question with no answering panel spends the whole budget, and its miss is `m2.reach`'s.

What the validated terms do to chirp's Overview (1280, node, the scaffold's dump): `weighted` folds nothing (13.19
demerits); `validated` folds `costs-top`, `runs-blocks` and `runs` (the three weight-0.6 / readings panels lowest on
the page), J 288 fixation-equivalents. Before the two rules above it folded 11 of 21 panels: λ_E (a missing answer =
10 fixations, the weakest prior) is what the owner's picks on the judging page should move first.

## Flagged for review

Found by the audit of 2026-12-06 (the solver on main at `626a1ec0e`, checked again at `9c5f1a8e6`: the registry, the reader models, the scope terms and the constraint backends since change no accepted rule; what they add is proposed and off by default, and the backends repeat `lead-first` and `important-stays` as `purpose`, `purpose_first` and `important`): rules, or facts that act as rules, that encode
if/then behaviour for a case, force an outcome, or hand-rank. Their behaviour is unchanged; each waits for the owner,
with a suggestion of the general rule or fact it could become.

**Rules that force an outcome**

1. **`lead-first`: "Its work done comes first."** `solve.ts` `legal` puts the one panel marked `lead` right after the
   head, and the first adds put it on the page before anything is weighed; `candidates.py` `PURPOSE` marks only "Its
   work done" `lead=True` with a hand-set importance of 3.2 (and "over the window" 2.4). That is the outcome written
   in. *Suggest:* drop the hard rule and the hand-set numbers; make "serves the page's purpose" a fact of a candidate
   (it answers the system's purpose question, read from the model's purpose materializations), let importance follow from
   it by the same general rule as every panel, and let `position` put it first because it matters most.
2. **`important-stays`: importance 2 or more is never folded.** A threshold on a placeholder number (`solve.ts`,
   `givens`) decides presence outside the objective. *Suggest:* remove it; `omitted` already prices folding by
   importance. If something must always be shown, that is a fact (it needs a decision now), not a cut-off.
3. **`adds-answer`: a candidate is added only when coverage or adequacy falls.** An acceptance gate in the search
   (two places), so the terms alone do not decide presence. The principle is general (a panel earns its place by a
   question it answers), but as written it is if/then. *Suggest:* make it the objective: a shown panel costs a little
   (reading time, a placeholder for `load`/`length` per panel), and only `coverage`/`adequacy` pay it back.

**Facts that act as rules (hand-ranked)**

4. **Importance by kind** (`facts.ts` `importanceOf`): a hand-ordered table, decisions 3, a head 3, a quiet `say` 2.6,
   stat tiles 2.2, goals with one off 2.6 and all met 1.6, a feedback loop diagram 2.4, a diagram 1.8, a link table
   with a measure 1.8 and without 1.3, spans 1.5, a time chart 1.3, a table 1.0, bars 1.0, else 0.8, folded × 0.3.
   Importance drives `position`, `omitted`, `coverage`, `hidden` and `important-stays`, so this table is the page's
   ranking. *Suggest:* importance from facts about the answer, not its component: whether it asks for a decision,
   whether it shows something off (an exception's salience), how much it says (`info`, already measured), its scope
   in the model (the whole system or one part), with one general rule combining them, proposed and reviewed.
5. **"Ergostat's own items after the world's"** (`facts.ts`, a regex on `materialization ergostat.` × 0.8): a named
   special case. *Suggest:* a fact, the materialization is the model's own or ergostat's (`answer.own_materialization` already
   knows), feeding the general importance rule of 4.
6. **Prose is cut three times:** importance × 0.4 (`facts.ts`), folded from the start (`solve.ts` `proseFolded`), and
   cheap to fold in `omitted` (× 0.15). *Suggest:* one place: the fact `prose` and its information value, with
   `omitted` and `position` doing the rest.
7. **Per-kind form costs inside the solver** (`solve.ts` `Rows.formsAt`): figure-in-parts sparklines hide a quarter,
   a table or log narrower than its columns +2. These are facts of the component contract (`contract.ts`), and the
   scroll may be counted twice (`contract.ts` `hiddenOf` already adds 2 for `overflowPx`). *Suggest:* move both into
   the contract and count the scroll once.
8. **Kind lists in terms:** `stretch` skips time charts, spans, heads and the query bar by kind; `placement` finds a
   time axis by kind (`spans`, `time-chart`). *Suggest:* the facts the contract already has, a form with no natural
   width fills any width; a form with a time axis says so; the terms read those.

**Content choice (the candidates offered)**

9. **Hand-ordered question lists and a cut-off** (`candidates.py` `RULES`, `MOST = 24`): the list's order is each
   candidate's YAML order, the solver's last tie-break, and a kind's questions past the 24th are silently dropped.
   *Suggest:* ties broken by a fact (or by id), never by list position; no cut by position (bound the search instead).
10. **One named materialization's questions** (`candidates.py` `OWN["ergostat.inbox"]`). *Suggest:* questions by what a
    materialization is (a fact: it holds decisions waiting for the owner), not by its name.
11. **The page's section rules** (`DashboardView.tsx` `candidatesOf`): `SECTION_PURPOSE` (which sections serve which
    purpose, by hand), "two of a kind at most" (a third materialization's items never offered), and a perspective's
    answer never offered its slice's sections. *Suggest:* the sections offered as facts with their scope; `redundancy`,
    `coverage` and `length` choose among them.

**Worth a look, not over-specific:** `family-together` is both a hard rule and the `family` term; one of them may be
enough.
