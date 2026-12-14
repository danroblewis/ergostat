# Proposal: goal types (a goal as a parametric template), `adapt` first

Status: **built** (2026-12-02): goal types as plugins, `adapt`, items measured by a goal and settings. As built (the
reference is docs/SPEC.md §8 *Measured from items* and *Goal types*, §9.2 *An integral block*, §7b for `${NAME}`):

- **The plugin machinery**: `spec/goaltypes.py`, run when the model is read, after every file and `uses:`. Built-ins in
  `ergostat/library/goal-types/` (`adapt.yaml`); an owner's own in the main file's `goal-types:` map. The type file
  has `goal-type`, `description`, `params`, `one-of`, `needs`, `adds`, `reading`, as below. It is not the `uses:`
  template code: the substitution is a smaller one of its own (`${goal}`, `${goal.KEY}`, `${PARAM}`, `${dir}`, `if:`,
  `{if, value, else}`), since a plugin's parts are named by its params or under the goal and never renamed.
- **Made by**: each part's `where` is a `MadeBy` (`made_by: goal.G (TYPE)`), so its line says `goal G: TYPE`, a page
  edit to it is refused, and an owner's type's programs run as the owner's own.
- **`adapt` adds a setting and an `integral` block**. The setting is a stock and a two-way flow `NAME-steps` (the
  convention ergostat already had for a stepped setting, so the Blocks view draws the adapter as an integral
  controller of it); the block is a new built-in type, `integral`, stepped once per `each:` event (the engine
  counts them as it follows the record) or per new reading of the goal's measure. The block on the proposal's
  `out: stock.${setting}` became `out: flow.${setting}-steps`.
- **Settings**: `settings:` in a type's `adds:`; the stock's level is the block's output (its sensor `set`, so a
  restart reads it back), each move a `setting.stepped` event; `${sigma}` (a bare name) reads a stock now.
- **Items measured**: `share:`, `mean:`, `variance:` with `over: {last, within}`, made the goal's SQL `query:` over
  `item_fields`/`item_list`. `variance:` is of a number field, not of a list (the GA's `individual.weights` vector
  needs its own scalar diversity field).
- Built after (2026-12-02): `anneal` (an `anneal` block: a temperature cooled by `cool` per `each`, reheated by
  `reheat` per `reheat-on` event), `champion` (a materialization `GOAL-champion` folded from score events, its winner
  replaced only by a better score on the same data; the goal holds its score when it has no measure), `drift` (a
  `cusum` block: the met goal is held met until Page's CUSUM on its measure passes `threshold`, `goal.drifted`). Type
  files may now say `let:` (values made from the params) and `adds: goal:` (keys the goal takes when it has none).
- Not built: `funnel` (waits for the modelling comparison); rewriting `iris_one_plus_one` and `iris_genetic` on `adapt`
  (question 3).

The proposal as written follows.

## The problem

The owner's 22 Iris models (`~/chirp/iris_*`) are almost all two loops. The inner loop does the work: train until at most
5% of the flowers are wrong, publish, rest, and wake on new data. The outer loop tunes the inner one. Examples:

- the (1+1)-ES's 1/5 rule steps sigma;
- annealing cools and reheats a temperature;
- the genetic algorithm holds its diversity;
- the gradient methods schedule their gain.

Each outer loop today is written by hand. Take the 1/5 rule in `iris_one_plus_one`. It needs:

- an SQL auxiliary for the success rate (a 6-line query);
- a stock with an SQL sensor that reads a field back off the model item;
- a program block with `step_size.py`;
- four bookkeeping fields;
- a `tuning` state that exists only so the controller has an item to take.

That is about 60 lines of YAML and a program, for one integral controller.

## The proposal

A goal may have one nested section that says **how it is held**. The section's key names a goal type, and the
section holds that type's parameters. The goal's own keys keep saying **what** is held and where (`share:`, `hold:`,
`tolerance:`), so the goal keeps one schema. `check` validates the section against the type's own parameters, the way
`sensor:` and `takes:` are nested sections with their own fields today. An error names both levels, e.g. `goal
one-fifth-success: adapt: unknown key 'gian' (known: setting, start, scale, gain, limits, each, sets)`. A goal has at
most one such section. A goal without one is held as goals are today: the blocks naming it act while it is off. A goal
type is a **parametric template**, and it adds the parts it needs. The new
parts are a stock, a controller block, and the wiring. They are named after the goal, drawn on the diagrams, and marked
as made by the goal's type. Invariant 11 holds: they are distinguishable from what the owner declared.

Built-in types ship in ergostat's library. A model may also define its own goal type in a YAML file, with the same
template machinery `uses:` has today (`params:` with types and defaults, `${param}` substitution, the parts it adds).
It is declared once at the top and then used by name, like a built-in:

```yaml
goal-types:
  retry-budget: ./goal-types/retry-budget.yaml

goals:
  few-retries:
    stock: retries-today
    hold: "<= 20"
    retry-budget:
      backoff: 30s
```

That lets an owner write a pattern once and reuse it on their own goals.

### `adapt`: the first one

The goal holds its measure at the setpoint by stepping a **setting**: `d setting = gain × error`, once per `each`. It is
integral action, with the goal's tolerance as the deadband and `limits` as the clamp. The setting is a stock the
diagrams show. A block reads it as `${NAME}` in its `run:`, or in its parameters.

```yaml
goals:
  model-good:
    auxiliary: train-error-share
    hold: "<= 5"

  one-fifth-success:
    share: child.better            # the measure: the share of these items' field that is true
    over: {last: 20, within: 5m}
    hold: "== 0.2"
    tolerance: 0.1                 # the deadband: no step while within it
    adapt:
      setting: sigma               # the setting it owns (a stock)
      start: 0.5
      scale: log                   # steps ln sigma
      gain: -0.2                   # d ln sigma = -0.2 x error
      limits: [0.001, 10]
      each: child.settled          # one step per event of this kind (default: every reading)

blocks:
  mutate:
    type: program
    goal: model-good
    takes: {materialization: model, at: evaluated, to: mutating}
    run: python3 mutate.py --sigma ${sigma}
```

The 60 lines and `step_size.py` become those 12 lines.

**Drawn:**
- **Dynamics:** `sigma` is a stock whose inflow is the controller's steps.
- **Blocks:** an integral block from the goal's error into `sigma`, and from there into `mutate`, drawn dotted as the
  outer loop. This is the same convention the diagram already uses for a cascade's inner loop.
- **The goal's page:** the measure, the setpoint and `sigma` over time.

**One type, many outer loops.** Only the measure differs:

| Outer loop | The measure | adapt |
|---|---|---|
| 1/5 rule (ES) | `share: child.better` `== 0.2` | `setting: sigma, scale: log, gain: -0.2` |
| GA diversity | `variance: individual.weights` `== 0.3` | `setting: mutation-size, gain: 0.5` |
| Bold driver | the loss's rate of fall `>= 0.01` | `setting: learning-rate, scale: log, gain: 0.1` |
| An AI block's batch size | `share: run.ok` `>= 0.9` | `setting: batch, gain: 5, limits: [1, 50]` |
| A poll interval | an auxiliary for queue age `<= 60` | `setting: poll, scale: log, gain: -0.05` |

**Cascade.** `sets: goal.OTHER` in place of `setting:` steps another goal's setpoint instead. The outer loop then moves
the inner loop's target, which is a cascade in the textbook sense (SPEC already has `out:` to a goal's setpoint for a
block; this is the same thing said on the goal).

### Later types, the same way

| Type | What it adds | From |
|---|---|---|
| `anneal` | A temperature setting that cools by a factor per `each` and reheats by an amount on an event kind (new data) | iris_annealing |
| `champion` | A winner field on a materialization, replaced by a challenger only when both are scored on the same data | iris_hyperparameter_search's lesson |
| `drift` | Reopens the goal on a sustained shift in its measure (CUSUM), never on one noisy reading | modelling2 heal.py |
| `funnel` | Successive halving over a materialization's items: rungs, budgets, promotion of the best share | iris_hyperparameter_search |

`funnel` waits for the modelling comparison (the `modelling_*` templates) to show whether halving earns its place.

## Goal types as plugins (owner, 2026-12-02)

A goal type is a **plugin**: a file that adds one section to the goal schema and the parts that section implies. It is
not `uses:`. `uses:` imports a whole subsystem (often one wrapping a remote system: an autoscaler, an alerting system,
ergostat's own modelling), instanced once under a name, with its own system on the diagrams. A goal plugin extends
**one goal** of the owner's: it says how that goal is held, and it lives inside the goal's system.

| | `uses:` | a goal plugin |
|---|---|---|
| Attaches to | the model, a whole subsystem under a name | one goal, as a nested section |
| Typical use | a remote system, ergostat's own subsystems | how a goal is held: adapt, anneal, champion, drift, funnel |
| Its parts live in | a system of its own | the goal's system, beside the goal |
| Instances | one per `uses:` entry | one per goal that has the section |

### The plugin file

Built-ins live in ergostat's library (`ergostat/library/goal-types/adapt.yaml`). An owner's live in their model
folder and are declared by name (`goal-types: {retry-budget: ./goal-types/retry-budget.yaml}`). Both have the same
shape:

```yaml
goal-type: adapt
description: holds the goal by stepping a setting, d setting = gain x error, once per `each` (integral action)
params:                                   # the section's schema: check validates the section against it
  setting: {type: name, description: the setting it owns}
  sets:    {type: ref, description: "a goal whose setpoint it steps instead (a cascade)"}
  start:   {type: number, default: 0}
  scale:   {values: [linear, log], default: linear}
  gain:    {type: number, required: true}
  limits:  {type: list}
  each:    {type: event-kind, description: "steps once per event of this kind (default: every reading)"}
one-of: [[setting], [sets]]               # rules across params, said by check
needs: measure                            # what the goal itself must have: a stock, an auxiliary, or share/mean/variance
adds:                                     # the parts the section implies, as ordinary model YAML with ${...}
  stocks:
    ${setting}:
      description: the setting goal ${goal} steps
      unit: ${unit}
  blocks:
    ${goal}.adapter:
      type: integral
      goal: ${goal}
      gain: ${gain}
      limits: ${limits}
      each: ${each}
      out: stock.${setting}
reading: |                                # how to read it on the diagrams, like a template's reading
  ...
```

A plugin's `adds:` may hold any part a model may hold: **stocks, flows, auxiliaries, settings, blocks, and
materializations**. `champion` adds a materialization of challengers and a winner field. `funnel` adds `trial` and `rung`
materializations, with their states and the events that move them. `drift` adds a sensor and nothing else.

### How it plugs in

- **Schema.** A goal's known keys are its core keys plus the section names of every goal type the model can see: the
  built-ins, plus its `goal-types:` map. The section is validated against the type's `params:` and `one-of:`, and the
  goal against its `needs:`. Errors name both levels: `goal g: adapt: unknown key 'gian' (known: setting, sets,
  ...)`, or `goal g: no goal type 'adpat' (known: adapt, anneal, champion, drift, retry-budget)`. The editor's schema
  (the JSON schema the YAML language server reads, if any) is generated from the same files.
- **Expansion.** At compile time, at the same stage `uses:` templates are expanded, each section's `adds:` is filled
  in, with `${goal}`, the goal's own keys and the section's params, and the parts join the model. Everything after
  compile (the engine, check's loop analysis, the diagrams, the pages, the item index) sees ordinary parts, so a
  plugin needs no special case downstream.
- **Names.** Parts a plugin adds are named from its params or under the goal (`one-fifth-success.adapter`). A name
  that clashes with one the owner declared is an error, never a silent merge.
- **Made by, and kept apart.** Each added part carries `made-by: goal.one-fifth-success (adapt)` (invariant 11:
  distinguishable from what the owner declared). The diagrams group it with its goal. Its page says which goal made
  it, and links there.
- **Removing.** Deleting the section removes the parts. They are derived, never written into the owner's YAML (unlike
  a materialization modelling writes). Events a plugin's materialization folded stay in the record, as any materialization's do when
  it is removed.
- **Programs.** Built-in types use built-in blocks only, so nothing outside ergostat runs. An owner's type may name
  programs in its folder (`run: python3 ${dir}/step.py`), held to the same rules as any program block: rung shown,
  valves granted.
- **Settings.** A setting is a stock the plugin owns. Each step is an event (so its history is in the record, and the
  stock is the integral of its steps). A block reads it as `${NAME}` in `run:` or in a parameter.

## The small pieces it needs

- **A goal may measure items itself:** `share:`, `variance:`, `mean:` over a materialization's field, with `over:` (last N,
  within a time). This replaces the windowed SQL auxiliaries every Iris model wrote.
- **Settings:** stocks that a goal type owns, readable as `${NAME}` by blocks. Each step is an event, so a setting's
  history is in the record like anything else.
- **Steps per event (`each:`):** the integral is stepped on an event kind, not on every reading. The models stepped once
  per generation, and needed a `tuning` state only to get that.
- **The goal type's template machinery:** the existing `uses:` template code (params, types, defaults, substitution,
  stand-ins), applied to one goal instead of a whole system.

## Open questions for the owner

1. *Decided (owner, 2026-12-02):* nested, one section named by the type (`adapt: {...}`), not flat parameters.
2. *Decided (owner, 2026-12-02):* goal types are plugins: one section on a goal, adding any parts it needs, stocks and
   materializations among them; not `uses:`. An owner's own are declared in a top-level `goal-types:` map, by name and path.
3. Build `adapt` alone first, and prove it by rewriting `iris_one_plus_one` and `iris_genetic` on it (a copy, never the
   originals)? Recommended: yes.
