# AI agents in ergostat

An AI agent is a block, `type: ai`, and it takes either of a block's two roles. Which one depends
on what its output is, not on how clever it is.

## As an actuator: it does the work

```yaml
blocks:
  docs-writer:
    type: ai
    goal: docs-current            # runs while too many pages are stale
    prompt: prompts/rewrite.md    # a file, or the text itself
    out: flow.rewritten
    max: 1                        # one page a run
    timeout: 10m
```

The prompt goes to `claude -p` (or the command in `$ERGOSTAT_AI`, or the block's own `run:`), with
the block's JSON input and how to answer. It is judged by what it did to the stocks (the stale
pages), not by what it says it did: the sensor on the stock is the truth.

Each run records what it cost: its session's dollars (as Claude Code reported them, or estimated from
its tokens by a price table), tokens and model, and the CPU time and peak memory of its processes
(`ergostat agent NAME`, the Agents page). `ergostat.cost.usd` (the last day's spend; `-hour`, the last
hour; `@BLOCK` for one) is a built-in measure a goal can hold: `ergostat help agent-guide`, "A budget
on what the agents cost".

## When the provider's usage limit is met

A session that ends on the provider's usage limit ("You've hit your weekly limit · resets ...") holds every AI run
of the project till the reset it names: nothing more starts or is spent, and nothing counts as failed. `ergostat ai`
says till when. To go on before then under another subscription or token:

1. make a token: `claude setup-token` (signed in to the other account);
2. set it where ergostat runs: `CLAUDE_CODE_OAUTH_TOKEN=...` in the engine's environment (the service's, for
   `ergostat run --service`), and start the engine again: an engine that starts with another sign-in than the one
   that met the limit lifts the hold by itself;
3. or lift it at once: `ergostat ai resume` (or *Resume the AI now* in the Inbox). The next AI call tests it; if it
   meets the limit again it is held again.

An AI block whose runs fail three times in a row is held too, one block alone (an engine fault says which, how many
runs, what they cost and the last error): `ergostat block NAME --resume` once it is fixed; changing its definition or
prompt lifts it as well.

## Where it works, and what it may do

With nothing said, its session runs in the model's folder (where `ergostat.yaml` is) and has whatever
your Claude Code settings give it. Say where it works and what it may use instead:

```yaml
workspaces:
  code:                           # a git worktree per item, on the item's own branch
    repo: ../product
    size: 3
    branch: "{kind}/{id}-{slug}"
    base: main

actions:                          # outward acts: never tools, only these, each through its gate
  git-push:
    run: git push origin HEAD:refs/heads/{branch}
    gate: approve                 # held until you approve: ergostat actions ID --approve, or on the page
  jira-transition:
    run: ./bin/jira-transition {item} {to}
    gate: auto                    # promoted once you trust it
    args: {to: the state to move the ticket to}

blocks:
  developer:
    type: ai
    prompt: prompts/developer.md
    workspace: code               # or workdir: some/folder
    read: [docs]                  # more folders it may read
    tools: [Read, Edit, Write, Glob, Grep, Bash]
    actions: [git-push, jira-transition]
```

The run's item (its lease's, its context's, or its command's) gets a workspace: the same one again
on a retry, held while the item is under review, cleaned when it finishes, quarantined if it is
left dirty or broken (`ergostat workspaces`). A block that `takes:` items (`ergostat help blocks`)
holds it as long as its leases do; an action asked for under a lease that expired is never run. With `tools:` or `actions:` the session is gated: only
those tools, nothing asked (anything else is refused), `git push`, `gh`, `curl` and the like refused
by name, and every command in Claude Code's OS sandbox, with no network and no writes outside its
workspace. It asks for an outward act with the action's tool; you approve the held ones (`ergostat
actions`, the item's page, "needs attention"), and its output goes back to the session, or to the
block's next run. SPEC §12k says exactly what is and is not enforced.

## It can ask the model itself

Every AI session, a run's or a resident's, is given one read-only tool, `query`
(`mcp__actions__query` in its transcript): the model query, the same language as the Query page.
It never changes anything. Its first context also has a short guide to the language, its examples
written with the block's own parts, and its own place in the system, as model queries answer it
when the session starts:

```
> all | goal tickets-answered | as graph
  flow.tickets-from-customers -> stock.tickets-open (flow)
  stock.tickets-open -> flow.resolutions (flow)
  ...
In words:
- You fill controller.tickets-answered, valve.desk.
- valve.desk sets flow.resolutions (out of stock.tickets-open).
- goal.tickets-answered holds stock.tickets-open at <= 2 (at most two tickets open at once).
- stock.tickets-open is fed by tickets-from-customers, tickets-from-lead, reopens and drained by resolutions.
```

So it can answer its own questions: what feeds a stock, which goal its work serves, what the
materialization's items look like now (`all | materialization ticket | states`), what its last runs did. A
block may say which read tools it has instead (`sees: [query, events]`, or `sees: all`); `sees: []`
gives it none, and then neither the guide nor its place.

## As a controller: it decides, and other blocks act

```yaml
  triage:
    type: ai
    prompt: prompts/triage.md
    in: [goal.few-tickets.error, goal.alerts-acked.error]
    out:
      tickets: block.ticket-worker
      alerts: block.alert-worker
    every: 2m
```

Its output is only commands (`{"out": "block.ticket-worker", "command": 3}`), never a change to
the world. What we want of it is good behaviour at the level of the loop: more error never brings
less action, no wild commands (put `max` on the blocks it drives, or a `limit` block between),
the same situation gets much the same decision, and it answers in time for the loop. Each of
these is in the record: `block.commanded` and `controller.decided` for every run.

Keep the blocks it commands programs you trust: an AI deciding and a program acting is the safe
split. The grant lives with the actuator.

## Then move it down the ladder

When its decisions are consistent (the same situation, the same command), a rule can take its
place: an `onoff`, a `proportional`, a `lookup`, an `expr`. Write the built-in block with the same
`in` and `out`; the goal and the actuators stay as they are. `ergostat loop GOAL` shows the
decisions grouped, with how often each came up.

The `docs-fresh` example has this shape with a stand-in for the AI, so it costs nothing to run.
