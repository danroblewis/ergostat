# modelling3: projections, then stocks, flows and control loops, inferred by programs

`modelling3` is modelling2 ([MODELLING2.md](MODELLING2.md): projections inferred from the raw event record by programs,
no AI, no money) and then the record's **dynamics** on those projections: the stocks the work sits in (counts of objects
in a state, and quantities their fields carry), the flows that move it, the **control loops** of your world (a person,
a program or a rule seen acting on a stock), and the **cascades** (one loop setting another's setpoint). What the model
can express is drafted into it through ergostat's judge and the change pipeline, exactly as modelling2's projections
are. It is used **instead of** modelling2, never beside it (`check` refuses both: `two-modellings`). The design and
its parts: [SPEC §12e3a](SPEC.md); the inference: `ergostat/numbers/dyninfer` (stage 1 of the joint structure search,
[docs/proposals/joint-structure-search.md](proposals/joint-structure-search.md) §14); what the model still cannot say:
[docs/proposals/inferred-dynamics-forms.md](proposals/inferred-dynamics-forms.md).

## Switching

```yaml
uses:
  modelling:
    use: modelling3
    with:
      accept: all                 # write each change the judge passes, at once (leave it out: each waits in the Inbox)
      # dynamics-events: 50000    # the newest events the structure finder reads, at most
```

It takes every setting modelling2 takes (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`,
`regrow`, and the change pipeline's `churn`, `churn-costs`, `shadow-windows`, `shadow-additive`, `verify-windows`),
and one more:

| Setting | Default | What it does |
|---|---|---|
| `dynamics-events` | 50000 | the newest events of the record the structure finder reads (never the whole record) |

Its state is its own: `<state>/modelling3/infer.db` (modelling2's is not read or written). Then `ergostat check`.

## What it does, in plain words

1. **Projections first**, as modelling2 does them, every step unchanged.
2. **When the projections change, or the record has grown by a quarter** (`dynamics-due`), the **structure finder**
   reads the newest events, folds them through your projections (yours and the inferred ones alike) and asks dyninfer
   what they hold: which states things wait in (stocks), how they move (flows, the finished states clouds), which
   numbers are quantities, which families of events are a controller's records (its actions follow them within
   seconds), and whether its decisions follow a stock's level (a loop), out of sample, the same sign in both halves.
3. **Each thing found is an object** of `ergostat.structure`, with a page and a history, in one of these states:
   - *found*: a change is ready to propose;
   - *waiting*: it stands on something not yet in the model (a loop waits for the stocks it senses and the flows it
     acts through: the stocks' change goes first);
   - *unexpressed*: the model cannot say it yet, and why (a law that reads its time of day; a quantity read off a gauge);
   - *proposed*, *written* or *turned down*.
4. **The structure writer** proposes each found one to the judge:
   - **a projection's stocks and flows**: replayed against persistence on the record after it was made;
   - **an observed loop**: judged on its own claim, held out: its decisions since must keep following the stock it
     senses as they did before (12 decisions at least, a skill of 0.1 against a controller that ignores the level).
   Both then go through the change pipeline (dry run, churn budget, verified later, reverted by policy if they regress).

## What it drafts

- **Stocks and flows of a projection**: each state its objects leave is a stock (`{projection, state}`), each move a
  flow (the objects entering a state); a finished state is a cloud. A dormant stock (one that fills only when
  something fails) is kept, and said so. An outflow gets an equation (`c + k·stock.X`, per hour) only where dyninfer's
  law reads stock levels alone and its forecast beat persistence held out; otherwise the flow is measured and its law
  is said in its description.
- **A quantity an object carries** (units on an open order): a stock sensed by SQL over the projection's view (the
  field summed over its objects in the states that hold it), its flows `sum: FIELD`.
- **An observed loop** (the dispatcher that fills the pool, the scaler that sets the desired count): no new kind of
  part, the existing ones, all marked `inferred:`:

  ```yaml
  goals:
    job-started-held:                     # the setpoint its decisions imply (or the constant its records carry)
      inferred: ergostat.model-change/…
      stock: job-started
      hold: ">= 20"                       # >= when it fills toward it, <= when it drains
      tolerance: 2
  agents:
    dispatch-decision-controller:
      inferred: ergostat.model-change/…
      kind: program                       # its rung: program when it decides on a schedule, person when not
      external: true                      # ergostat observes it, never runs it
  blocks:
    observed-dispatch-decision:
      inferred: ergostat.model-change/…
      type: external
      agent: dispatch-decision-controller
      in: goal.job-started-held
      out: flow.job-submitted-to-started  # its valve: it acts only through it
      identify: {input: stock.job-started, output: flow.job-submitted-to-started}
  flows:
    job-submitted-to-started:
      driven-by: -stock.job-started       # the balancing loop, drawn on the Dynamics view
  ```

- **A cascade**: the outer controller's external block sets the inner loop's goal (`out: goal.INNER`).

## What you will see, and where

- **`/ergostat.structure`**: every piece of structure found, what it says (the fit, the lag, the setpoint and how it
  was found, the rung), and its state; a turned-down one says why.
- **The Inbox**, under `accept: owner` (the default): each change waiting for you, with its diff.
- **The Dynamics and Blocks views**: the written stocks, flows and loops, drawn as you would draw them; the side panel
  says "added by ergostat, from model change X" on an inferred stock or flow.
- **The template's own parts** under the modelling system: `dynamics-due`, `structures-found`, `structures-proposed`,
  `structures-written`, the goals `dynamics-current`, `structures-placed`, `structures-decided`, the blocks
  `structure-finder` and `structure-writer`.

## What it does not do yet

- A law that reads its time of day, its own recent rate, or a sensor delivered late is drafted measured (the model has
  no equation form for them); a quantity read off a gauge is left unexpressed (no sensor sums a field of raw events).
  Both are in [inferred-dynamics-forms.md](proposals/inferred-dynamics-forms.md), for your decision.
- dyninfer is layered: it cannot fix a wrong projection (the right root), find a loop seen only after a failure, or
  find a loop whose valves' objects no projection holds (joint-structure-search.md §14). Those are stage 3's.
- An outer loop of a cascade is drafted and always waits for you in the Inbox: its own decisions are setpoints, judged through its inner loop.

## Going back

Change `use: modelling3` back to `use: modelling2`. What modelling3 wrote stays in your model, marked `inferred:`;
remove a part as you would any other, or take the key away to declare it as your own. Its state
(`<state>/modelling3/infer.db`) is left where it is.
