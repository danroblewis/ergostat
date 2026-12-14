# A companion for the person looking at the page

The owner, 2026-12-05: *"a built-in feedback loop ... that has a resident agent come up with model queries for me ...
it tracks what questions I ask and what it thinks I want to know; it proposes model queries and dashboard layouts based
on what's happening; a way for me to say things, not directly to any AI agent: some agents just receive those events"*,
and *"if a model query is looked at longer than some time, an AI agent proposes a name for it ... named saved queries
are dashboards, on the navbar, the best 4 or 5"*. Built as a prototype ahead of the owner's approval; the owner decides.

## What every model has (no AI, nothing to turn on)

- **A query you look at is kept.** On the Query page, an answer on screen 20 seconds or more is a *look*: the query
  becomes an object, `ergostat.query/…` (how often you looked, for how long, when last).
- **The nav bar shows your five best**, after the model's dashboards: the ones you pinned, then the ones you looked at
  most and lately. Each opens as a dashboard of its answer. On that page: **Rename**, **Pin to the nav bar** / **Unpin**,
  **Remove**, **Open in Query**. On the Query page, **Keep in the nav bar** keeps the query you are looking at.
- **Unnamed, a query is called by its own words**: its `# comment` line if it has one, else its steps
  (`order · where size = large`).
- **Say…** (top right) records something you say to no one in particular (`ergostat.remark.said`). No agent is asked it
  and nothing waits for an answer; a block that listens for it hears it.

## What this example adds: the companion

Two blocks, each filled by a resident Claude Code session, listening to your looks and your remarks:

- **namer** (a narrow AI, `haiku`): for each query you look at that has no name, it proposes a short one
  (`name-query`, which never writes over a name already given, yours or its own). The nav bar then shows that name.
- **companion** (an AI, `sonnet`): from the queries you look at and what you say, it proposes queries and two-panel
  layouts (`propose-query`, `propose-layout`). They wait under **proposed** in the nav bar, each with why; open one to
  see it as a dashboard, then **Accept** (it joins the nav bar) or **Dismiss**. A query that cannot be read, or one
  proposed, kept or dismissed before, is refused by the action.

Both act only on the queries' objects, never on the world. The stock `proposals-waiting` is what the companion has
proposed and you have not answered; its valve `proposing` fills it, your answers drain it. The shop (orders placed in
bursts, a packer that keeps at most four waiting) is only there to give you something to look at. To give your own
model a companion, copy the agents, the actions `name-query`, `propose-query`, `propose-layout`, the two blocks, their
prompts and `sim/companion.py`.

## Running it

You need ergostat checked out (here `/path/to/ergostat`), `uv` and VictoriaMetrics. Everything uses its own folders
and port, never your own `~/.ergostat` or VictoriaMetrics.

```sh
cp -R /path/to/ergostat/examples/query-companion /tmp/qc && cd /tmp/qc
victoria-metrics -storageDataPath=/tmp/qc-vm -httpListenAddr=127.0.0.1:18441 &
export ERGOSTAT_HOME=/tmp/qc-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18441
```

**Without AI** (a scripted stand-in plays Claude Code: the namer names a query by its own words, the companion
proposes "the goals beside" each query you look at; nothing is spent):

```sh
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=$PWD/sim/standin.json \
  CLAUDE_CONFIG_DIR=/tmp/qc-claude uv run --project /path/to/ergostat ergostat run --foreground --port 18791
```

**With AI**: the same without `ERGOSTAT_CLAUDE`, `FAKE_RULES` and `CLAUDE_CONFIG_DIR`, with Claude Code signed in.
`budget: {daily: 1, max-cost: 0.3}` bounds it to a dollar a day.

Open http://127.0.0.1:18791/query, run a query (`all | materialization order | items | show id, size, state | as table`)
and leave it on screen for 20 seconds. Within a minute the nav bar shows it by name and **proposed 1** appears beside
it. Click **Say…** and write what matters to you; the companion reads it at its next turn.
