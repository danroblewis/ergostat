"""The command line: ``ergostat [TOPIC] [NAME] [FLAGS]``. Every topic lists everything of its kind,
and shows one in detail when given a name. Nothing here changes the system except ``run`` (which
starts the agents) and ``chat`` (the Supervisor). Each topic lives in its own module."""

from __future__ import annotations

import argparse
import sys

from .. import __version__, oldwords
from ..durations import DurationError
from .agents import cmd_agent
from .claims import cmd_claims
from .common import PART_TOPICS
from .impact_cmd import cmd_impact
from .leases import cmd_lease
from .messages import cmd_message, cmd_messages, cmd_session
from .numbers import _max_cost, cmd_accept, cmd_fit, cmd_improve, cmd_judge, cmd_measure, cmd_proposals, cmd_simulate
from .parts import cmd_part
from .record import cmd_compact, cmd_event, cmd_held_up, cmd_item, cmd_reset, cmd_residual, cmd_why
from .running import cmd_chat, cmd_projects, cmd_run, cmd_web
from .spec_cmds import cmd_block, cmd_convert, cmd_discover, cmd_explain, cmd_findings
from .status import cmd_check, cmd_status
from .system import cmd_loop, cmd_system

HELP = """ergostat closes control loops around work and the event streams it leaves, and finds the ones that are missing.

usage: ergostat [TOPIC] [NAME] [FLAGS]

  With no topic, ergostat shows what needs attention.

the model (ergostat.yaml: stocks, flows, auxiliaries, goals, blocks)
  check          Errors (file:line), then findings: missing feedback, open loops, ...; then coherence: the
                 Process, Dynamics and Blocks views held against each other, over the record
  explain        The model, or one part (goal.x, block.x, stock.x, flow.x, auxiliary.x), in sentences,
                 and its feedback loops (R reinforcing, B balancing)
  block          The blocks: what each computes or runs, what it reads and commands
                 (block NAME --now runs one at once; --done N is a person's report)
  convert        Write an old ergostat.toml as ergostat.yaml

what waits on you
  inbox          Everything waiting on a person: held actions, requests, advised commands, step tests, model
                 changes; ID --approve | --deny | --done N answers any of them; --stats: what could move up the ladder

what is wrong, or missing
  findings       Missing feedback, a limit ahead, saturation, people not answering, decay
  discover       Loops in the record (discover loops), a draft from Prometheus (discover prometheus)
  residual       What the model can't explain
  fit            How well the model's replay fits the record: R², MAPE, Theil's U_M, U_S, U_C
  proposals      Changes to review (values, equations, structure, loops): --show ID, accept ID, --dismiss ID
  claims         What blocks said they did, checked against the record: verified, contradicted, unchecked;
                 trust by block, rung and model (--check: check those left unchecked)
  judge          Judge the candidate changes blocks proposed for the model; measure: the model's own measures
  intent         Finished work held to what the owner meant (decisions, corrections, messages, done-when):
                 verdicts, the false-done rates; judge, overrule ID, reopen ITEM

the owner's messages
  message        Send the work in flight a message: ergostat message "that review can wait" [--about ITEM|PART];
                 routed to the items and runs it concerns, delivered to a running session as its next turn
  messages       What became of each message: routed, delivered, unrouted, answered (ID --about X: route one)

AI sessions and programs: where they work and what they may do
  workspaces     The workspace pools: each workspace, the item it is for, free, in use, held or quarantined
  actions        The gated actions sessions asked for, counted per class; ID --approve or --deny: the owner's answer
  act            From a block's run: ask for one of its gated actions ($ERGOSTAT_CMD act NAME --arg K=V)
  operating      The operating state and the owner's presence; freeze | incident | maintenance --for DUR | normal;
                 the states the model declares: enter NAME --why TEXT, leave NAME --why TEXT
  bypass         The owner's bypass leases on a class gated by state: CLASS --for DUR [--note TEXT], CLASS --end
  ai             The AI hold (the provider's usage limit): till when, and under which sign-in; ai resume lifts it now
                 (to change the token: claude setup-token, set CLAUDE_CODE_OAUTH_TOKEN where ergostat runs, then resume)

see it
  system         Draw a system (--blocks: each loop as a block diagram; --wiring: who talks to whom)
  loop           The feedback loops: what each holds, how far off, each part along it
  item           The items (instance/i-0a1, order/12): each one's materialization, state and fields, folded from its events; --search WORDS
                 (ID --near [N], ID --path B, ID --about: what its relations and mentions reach, 2,000 items at most)
  why            Why an item is not done (why order/12): the cause followed to its root, who must act, the evidence
  lease          The leases on items: who holds what, until when, and the dead letters (ITEM --redrive)
  decisions      The owner's decisions: extract them from transcripts, confirm, dismiss, supersede
  corrections    The owner's corrections: confirm, dismiss, retire; scan the record for them
  context        A session's starting context: context decisions --scope X, context corrections --kind Y
  event          The raw record (--follow to watch; --add TYPE records one from outside)

run it
  run            Run it here, in the background, with the web page (--stop)
  web            Serve the web page only
  mcp            ergostat for an AI agent, over MCP
  projects       Every project on this machine, which run, and their pages
  remote         Remote systems this model reads (status); token NAME lets another ergostat read this one
  library        fetch [NAME...]: clone the libraries: by git URL into .libraries/, pinned in libraries.lock
  worker         Be a compute node's worker for an engine (--stdio), or write it to copy to a node (--pack FILE)
  report         Reports about ergostat itself, scrubbed, for you to read and submit by hand (--draft TEXT)
  reset          Forget this project's record and start from nothing (--yes)
  verify         Score the changes written to the model again on the record since (--propose)
  bench          How we know it works: bench improve, judge, meta; bench parity (fresh sessions vs a long one)
  help blocks    How to write a sensor's and a block's program (also: help ai-agents, help spec, help model-tools,
                 help claims, help messages)

flags
  -C DIR             Run as if in DIR
  -s, --system NAME  Only the parts in this system
  --since TIME       The window to look at (10m, 2h, 1d; default 1h)
  --at TIME          As it was then: 30m (ago), 07:30, or epoch seconds
  --json             Output for scripts and agents
  --exit-code        The status exits 1 when something needs attention (for cron)
  --watch            Redraw the status every two seconds, like top
  -h, --help         Help (also: ergostat TOPIC --help)
  --version          Print the version

examples
  ergostat                        What needs attention
  ergostat run                    Record the event streams, run the loops, serve the page
  ergostat check                  Is the model whole?
  ergostat explain goal.disk      One goal: what measures it, what serves it, what it is doing
  ergostat findings               What is worth a look
  ergostat system --all           Draw the whole system
  ergostat event --follow         Watch events arrive
"""


def build() -> argparse.ArgumentParser:
    def flags(suppress: bool) -> argparse.ArgumentParser:
        """The flags every topic takes; a topic's copy never overwrites what came before the topic."""
        f = argparse.ArgumentParser(add_help=False)
        d = {"default": argparse.SUPPRESS} if suppress else {}
        f.add_argument("-C", metavar="DIR", help="run as if in DIR", **d)
        f.add_argument("-s", "--system", metavar="NAME", help="only the parts in this system", **d)
        f.add_argument("--since", metavar="TIME", help="the window to look at (10m, 2h, 1d; default 1h)", **d)
        f.add_argument("--at", metavar="TIME", **d, help="as it was then: 30m (ago), 07:30, or epoch seconds")
        f.add_argument("--json", action="store_true", help="output for scripts and agents", **d)
        return f
    common = flags(True)
    ap = argparse.ArgumentParser(prog="ergostat", add_help=False, parents=[flags(False)], allow_abbrev=False)
    ap.add_argument("-h", "--help", action="store_true")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--exit-code", action="store_true", help="the status exits 1 when anything needs attention (for cron)")
    ap.add_argument("--watch", action="store_true", help="redraw the status every two seconds")
    sub = ap.add_subparsers(dest="topic")

    def topic(name, fn, help, named=True, desc=None):
        sp = sub.add_parser(name, parents=[common], help=help, description=desc or help)
        if named:
            sp.add_argument("name", nargs="?", metavar="NAME", help=f"show one {name} in detail (leave out: list them all)")
        sp.set_defaults(fn=fn)
        return sp
    s = topic("system", cmd_system, "Draw a system, or list them",
              desc="Draw a system, or list them. A system is a named selection of the model; systems may overlap.")
    s.add_argument("--all", action="store_true", help="draw everything")
    s.add_argument("--around", metavar="PART", help="one part and what is connected to it (loop/NAME, valve/NAME, ...)")
    s.add_argument("--depth", type=int, default=1, help="how far --around reaches (default 1)")
    s.add_argument("--list", action="store_true", help="the parts as a table")
    s.add_argument("--wiring", action="store_true", help="the agents and how they reach each other")
    s.add_argument("--blocks", action="store_true", help="each loop as a feedback block diagram")
    s.add_argument("--open", action="store_true", help="open it in the web page")
    topic("loop", cmd_loop, "The feedback loops, or one, part by part")
    ch = topic("check", cmd_check, "Is the model whole?", named=False)
    ch.add_argument("--example", nargs="?", const="disk", choices=["disk", "cron"],
                    help="print an example ergostat.toml: disk (one program, the default) or cron (one-liners, nothing to write)")
    ch.add_argument("--no-coherence", action="store_true", help="leave out the coherence check (the Process, Dynamics "
                                                               "and Blocks views held against each other)")
    ch.add_argument("--migrate-queries", action="store_true", help="the model's saved model queries (its dashboards) "
                    "in the model algebra's words (docs/QUERYING.md, the language changelog), and its old block forms (type: program "
                    "with emit: and no run: is type: emit): shown, a dry run")
    ch.add_argument("--shipped", action="store_true", help="with --migrate-queries: ergostat's own page designs, presets "
                    "and templates instead of the model's")
    ch.add_argument("--write", action="store_true", help="with --migrate-queries: write the rewrites (once this "
                    "ergostat's engine speaks the new words)")
    ch.add_argument("--layout", nargs="?", const="overview,goals,agents,inbox,diagrams", metavar="PAGES",
                    help="the layout critic: findings in sentences about ergostat's default pages (a comma list; "
                         "default overview, goals, agents, inbox, diagrams), ergostat/layout/critic.py")
    ch.add_argument("--url", help="with --layout: a running ergostat to ask each panel's query of (else no answers: "
                                  "sizes from the configuration alone)")
    ch.add_argument("--width", type=float, default=1280, help="with --layout: the page's width in CSS px (1280)")
    ch.add_argument("--page-at", dest="page_at", action="append", default=[], metavar="PAGE=ADDRESS",
                    help="with --layout: the address a page is drawn at, and its words (goal=/goals/NAME)")
    cv = topic("convert", cmd_convert, "Write ergostat.toml as ergostat.yaml (the new format)", named=False)
    cv.add_argument("--stdout", action="store_true", help="print it instead of writing the file")
    cv.add_argument("--force", action="store_true", help="replace an ergostat.yaml that is already there")
    dv = topic("discover", cmd_discover, "Find the model in what exists: prometheus (a draft from its series) or loops "
                                         "(from the record)")
    dv.add_argument("--url", help="discover prometheus: the Prometheus to read")
    dv.add_argument("--match", metavar="REGEX", help="discover prometheus: only metric names matching this")
    ex = topic("explain", cmd_explain, "The model, or one part (goal.x, stock.x, auxiliary.x, ...), in sentences, and its feedback loops")
    ex.add_argument("--contains", action="store_true", help="what each system (or system NAME) contains, worked out from "
                                                           "the graph: what it defines, and what is ancillary and why")
    cl = topic("claims", cmd_claims, "What blocks said they did (claim lines), checked against the record; trust by "
                                    "block, rung and model")
    cl.add_argument("--check", action="store_true", help="check the claims made and left unchecked (ergostat stopped "
                                                         "between a run and its checks)")
    ms = topic("message", cmd_message, "Send the work in flight a message, routed to what it concerns", named=False)
    ms.add_argument("text", nargs="*", metavar="TEXT", help="what you say, verbatim")
    ms.add_argument("--about", action="append", metavar="ITEM|PART", help="what it is about (order/12, block.developer, "
                                                                            "stock.inbox); again for more")
    ms.add_argument("--as", dest="by", metavar="WHO", help="who sends it (default: owner)")
    ms.add_argument("--reopen", action="store_true", help="reopen the finished items it is about, whatever the policy")
    mss = topic("messages", cmd_messages, "The owner's messages and what became of each, or one; --about X routes one")
    mss.add_argument("--about", action="append", metavar="ITEM|PART", help="with NAME: route it to this, by hand")
    mss.add_argument("--reopen", action="store_true", help="with NAME: reopen the finished items it is about")
    mss.add_argument("--as", dest="by", metavar="WHO", help="who routes it (default: owner)")
    mss.add_argument("-n", type=int, default=30, help="how many to list (default 30)")
    se = sub.add_parser("session", parents=[common], help="Run a Claude Code session as a block's run, taking the "
                        "owner's messages while it works (ergostat session ROLE --model M -- CLAUDE-ARGS)", add_help=False)
    se.add_argument("rest", nargs=argparse.REMAINDER)
    se.set_defaults(fn=cmd_session)
    topic("findings", cmd_findings, "What is worth a look: missing feedback, limits ahead, saturation, decay", named=False)
    bk = topic("block", cmd_block, "The blocks (YAML model), or one; a person reports on theirs")
    bk.add_argument("--done", type=float, metavar="N", help="a person's report: what they moved")
    bk.add_argument("--approve", action="store_true", help="approve an advised command (mode: advise)")
    bk.add_argument("--reset", action="store_true", help="reset the breaker of a block started by events (it tripped)")
    bk.add_argument("--resume", action="store_true", help="resume a block held after failed runs in a row (an AI block, "
                    "after 3): its runs start again, and its back-off starts afresh")
    bk.add_argument("--stop", action="store_true", help="stop its run under way (one a model change left to finish, "
                    "say); it starts again only as the model says")
    bk.add_argument("--restart", action="store_true", help="start its daemon (or the daemon of this name) afresh: one "
                    "given up after too many restarts, once its cause is fixed")
    bk.add_argument("--check-warm", metavar="FILE", help="its warm daemon's promise (no state kept between runs) "
                    "checked: the run's input in FILE run twice on one process and on fresh ones, compared")
    bk.add_argument("--note", help="with --done, --approve or --stop: what was done, or why")
    bk.add_argument("--now", action="store_true", help="run this block once, at once (recorded like any run)")
    bk.add_argument("--command", type=float, metavar="N", help="with --now: the command it is given, as if commanded")
    ag = topic("agent", cmd_agent, "Who fills which roles, at what rung")
    ag.add_argument("--now", action="store_true", help="run this agent once, at once (recorded like any run)")
    e = topic("event", cmd_event, "The raw record, or one event with its causes (by id)")
    e.add_argument("-n", type=int, default=30, help="how many (default 30)")
    e.add_argument("--type", help="only this type (a glob ending in * matches a prefix: valve.*)")
    e.add_argument("--item", help="only events about this item")
    e.add_argument("--source", help="only events from this agent (or ergostat)")
    e.add_argument("--follow", "-f", action="store_true", help="keep printing as events arrive")
    e.add_argument("--recording", action="store_true", help="the world's events (not ergostat's own, nor of the blocks "
                                                            "it runs), as a recording for run --replay: JSON lines "
                                                            "{at, event, source, item, data}; --since as asked (none: "
                                                            "the whole record), --source to name the one source")
    e.add_argument("--runs", action="store_true", help="also each run's start and end (agent.started, agent.ran), left out by default")
    e.add_argument("--add", metavar="TYPE", help="record an event of this type (ticket.opened): what happened outside")
    e.add_argument("--data", metavar="JSON", help="with --add: its data, a JSON object (folded by the materialization's fold: rules)")
    e.add_argument("--patch", metavar="JSON", help="with --add, in place of --data: a JSON Patch (RFC 6902) for its item, "
                                                  "applied whole or refused with why")
    e.add_argument("--set", dest="set_", metavar="JSON", help="with --add, in place of --data: its item's whole document")
    e.add_argument("--as", dest="by", metavar="SOURCE", help="with --add: who says so (default: the user; in an action's command, the block that asked for it)")
    i = topic("item", cmd_item, "The items: the record folded by id, with each materialization's states")
    i.add_argument("-n", type=int, default=30, help="how many (default 30)")
    i.add_argument("--materialization", help="only items of this materialization; with an id, that materialization's item of it (an id "
                                        "several materializations see is an item of each)")
    i.add_argument("--state", help="only items in this state")
    i.add_argument("--search", metavar="WORDS", help="only items whose fields' text contains every word (1 to 8; case "
                                                     "ignored; a plain substring, no ranking; the first 65,536 "
                                                     "characters of each item's text)")
    i.add_argument("--groups", metavar="RELATION", help="with --materialization: how far along each group its group relation names "
                                                       "is (done, in progress, waiting, stopped, of its total)")
    i.add_argument("--risk-score", dest="risk_score", action="store_true",
                   help="with --materialization: each item's risk score, learned from what failed before (the materialization's risk-score:)")
    i.add_argument("--backtest", action="store_true", help="with --risk-score: each attempt's score as it was given, "
                                                           "against what became of it: the failure rate per score band")
    i.add_argument("--history", nargs="?", const="", metavar="FIELD",
                   help="with an item: each field's changes (or one field's), with the events that made them")
    i.add_argument("--near", nargs="?", const="1", metavar="N", help="with an item: the items within N hops (1-4, default 1)")
    i.add_argument("--path", dest="path_to", metavar="B", help="with an item: a shortest chain of relations to B, either way")
    i.add_argument("--about", dest="about_item", action="store_true", help="with an item: what relates to it or names its id")
    i.add_argument("--after", metavar="EVENT", help="read your writes: once the record holds this event (its id, or a "
                                                    "seq), waiting for it (in a run, by default: every event recorded "
                                                    "before the run started)")
    i.add_argument("--wait", type=float, metavar="S", help="with --after: wait at most this long (default 10, at most 30; "
                                                          "exit 3 past it)")
    topic("why", cmd_why, "Why an item is not done: its state for how long, the cause followed to its root, who must "
                          "act and how, the evidence")
    topic("held-up", cmd_held_up, "What holds the work up: every unfinished item grouped by its root cause, the roots "
                                  "ranked by what they hold, a stall told from normal queueing", named=False)
    ls = topic("lease", cmd_lease, "The leases on items: who holds what, until when; the dead letters; one item's attempts")
    ls.add_argument("--redrive", action="store_true", help="with ITEM: give a dead letter another go (its attempts from nothing)")
    ls.add_argument("--to", metavar="STATE", help="with --redrive: the state it goes back to (default: where it was taken from)")
    ls.add_argument("--why", metavar="TEXT", help="with --redrive: why")
    ls.add_argument("--renew", action="store_true", help="from a run: renew the lease it holds ($ERGOSTAT_ITEM, $ERGOSTAT_LEASE)")
    ls.add_argument("--nack", nargs="?", const="", metavar="WHY", help="from a run: give its item back, and why")
    ls.add_argument("--after", metavar="TIME", help="with --nack: not taken again before this long (30m)")
    ls.add_argument("--no-count", action="store_true", help="with --nack: the attempt does not count toward a dead letter")
    topic("residual", cmd_residual, "What the model can't explain")
    topic("fit", cmd_fit, "How well the model's replay fits the record (each stock, the total, Theil's statistics)", named=False)
    pj = topic("simulate", cmd_simulate, "The model run on from now: with the loops running (the default where it has "
                                       "controllers) or held; what-ifs; the goals' risk", named=False)
    how = pj.add_mutually_exclusive_group()
    how.add_argument("--closed", action="store_true", help="with the loops running: the goals and built-in blocks as the "
                                                          "engine works them out, each machine block by a stand-in identified "
                                                          "from the record (the default where the model has controllers)")
    how.add_argument("--held", action="store_true", help="open loop: every block and input held where it was")
    pj.add_argument("--horizon", metavar="DURATION", help="how far ahead (default: three of the slowest time constant, within a "
                                                         "twentieth and a quarter of the window)")
    pj.add_argument("--whatif", metavar="NAME=VALUE", action="append",
                    help="try a parameter (k=2, run-time=60s), an input's rate (flow.arrivals=20 an hour, or flow.arrivals=x2), "
                         "a setpoint (goal.queue-short=5) or a pool (block.developer.pool=4); again for more")
    pj.add_argument("--inputs", choices=["hold", "trend"], default="hold", help="inputs held where they are, or carried on "
                                                                                "along their trend")
    pj.add_argument("--risk", action="store_true", help="Monte Carlo over what it does not know: each goal's chance of being "
                                                       "off at the horizon and its expected time off")
    pj.add_argument("--runs", type=int, default=100, help="with --risk: how many runs (default 100, at most 400)")
    pj.add_argument("--seed", type=int, default=20261118, help="with --risk: the draws' seed (the same seed, the same answer)")
    pj.add_argument("--budget", type=float, default=60.0, help="with --risk: seconds of wall time at most (default 60)")
    pj.add_argument("--points", type=int, default=48, help="points along the horizon (default 48)")
    ip = topic("impact", cmd_impact, "What a fix or a change restores, the goals that fail without it, and when to roll it out",
               desc="The impact report of a fix for a failing block (NAME: the block, or an ergostat.failure item) or of a "
                    "change to the model (its id): what broke and since when (--began: when the failure began, 30m ago, "
                    "07:30 or epoch seconds; else read from the record), the goals projected to fail without it, the cost of "
                    "rolling it out at each time ahead and the best one, and the change-management fields (SPEC §12n)")
    ip.add_argument("--began", metavar="TIME", help="when the failure began: 30m (ago), 07:30, or epoch seconds")
    ip.add_argument("--within", metavar="DURATION", help="the rollout times tried span this long (default: seven of the model's time unit)")
    ip.add_argument("--times", type=int, default=12, help="how many rollout times (default 12, at most 24)")
    ip.add_argument("--penalty", metavar="DURATION",
                    help="goal-off time a rollout at the busiest hour of the day costs (default: one time unit)")
    ip.add_argument("--tests", choices=["passed", "failed"], help="the fix's tests (left out: not run)")
    ip.add_argument("--commit", help="the fix's commit, for the rollback")
    ip.add_argument("--runs", type=int, default=40, help="the risk's Monte Carlo runs (default 40)")
    ip.add_argument("--budget", type=float, default=60.0, help="seconds of wall time at most (default 60)")
    pp = topic("proposals", cmd_proposals, "Estimate the parameters marked estimate: true, and list the changes the record "
                                           "supports", named=False)
    pp.add_argument("--dismiss", metavar="ID", help="let a proposal go (it is not made again for this model)")
    pp.add_argument("--reason", metavar="TEXT", help="with --dismiss: why, remembered with it")
    pp.add_argument("--show", metavar="ID", help="one proposal in full: what, where, why, how found, benefit, and the diff "
                                                 "accept writes")
    pp.add_argument("--stored", action="store_true", help="list the proposals already made, without estimating again")
    pp.add_argument("--calibrate", choices=["parts", "systems", "whole"], default="parts",
                    help="what is fitted at once: each part alone (default; equations proposed too), each system alone "
                         "driven by its measured inputs, or every stock integrated at once (what decisions set still taken as "
                         "measured, so loops through a decision stay open)")
    pp.add_argument("--propose", metavar="NAME=VALUE", action="append",
                    help="propose values you tried (a what-if; several, given together or as NAME=V,NAME=V, make one "
                         "proposal): the fit before and after, and the edit; nothing changes until it is accepted. A time "
                         "is written with its unit (20s, 5m, 2h)")
    topic("accept", cmd_accept, "Apply a proposal (ergostat proposals lists them) as the smallest edit to the YAML")
    topic("measure", cmd_measure, "The model's own measures (fit, unexplained, loops-unidentified, findings), as a model: "
                                  "sensor reads them")
    topic("judge", cmd_judge, "Judge the candidate changes blocks proposed, on the record after each (improve: says who "
                              "writes a kept one)", named=False)
    im = topic("improve", cmd_improve, "What blocks proposed and ergostat turned away; --try FILE checks a proposal", named=False)
    im.add_argument("--try", dest="try_", metavar="FILE", help="a propose line's JSON (or - for standard input): checked "
                                                               "and measured as a block's would be, and kept nowhere")
    im.add_argument("--edit-value", metavar="NAME=VALUE", help="the edit that sets a parameter's value, in the form a "
                                                              "propose line takes (a time with its unit: 20s); writes nothing")
    im.add_argument("--redesign", nargs="?", const="model", metavar="SYSTEM",
                    help="ask for a redesign of a system (or the whole model): one change set, judged by its scorecard; "
                         "the template's redesigner takes it up on its next run and puts what it makes in the review queue")
    im.add_argument("--architecture", nargs="?", const="", metavar="SYSTEM",
                    help="review a system (or every system of the model's own) against the Viable System Model and its "
                         "purpose, one AI call each; what it finds is held for you as modelling requests")
    im.add_argument("--model", help="with --architecture: the AI model (default haiku)")
    im.add_argument("--max-cost", type=_max_cost, default=1.0, metavar="USD",
                    help="with --architecture: the run's dollars at most (default 1.00, at most 5.00)")
    for t in PART_TOPICS:
        sp = topic(t, cmd_part, f"The {t}s, or one")
        sp.set_defaults(fn=cmd_part, topic=t)
        if t == "valve":
            sp.add_argument("--opened", type=float, metavar="N", help="a person records opening it: what it moved")
            sp.add_argument("--note", help="with --opened: what was done")
        if t == "sensor":
            sp.add_argument("--read", type=float, metavar="V", help="a person records a reading")
            sp.add_argument("--forget-above", type=float, metavar="V", help="set aside readings above V (wrong ones: they "
                                                                          "would skew every rate and residual)")
            sp.add_argument("--forget-below", type=float, metavar="V", help="set aside readings below V")
            sp.add_argument("--backfill", metavar="FILE", help="readings at past times: JSON lines {\"at\": EPOCH, "
                                                              "\"value\": N} (- for standard input), written whole or "
                                                              "not at all; one backfilled before is skipped")
            sp.add_argument("--from", dest="from_", metavar="TEXT", help="with --backfill: where they came from")
            sp.add_argument("--replace", action="store_true", help="with --backfill and --from: every reading from the "
                                                                   "file's first at to its last set aside first (a measure "
                                                                   "redefined: its history written again)")
            sp.add_argument("--backfilled", action="store_true", help="the sensor's backfills: when, from, first, last, count")
        if t == "controller":
            sp.add_argument("--decided", metavar="TEXT", help="a person records a decision")
    r = topic("run", cmd_run, "Start the agents (in the background) and the web page", named=False)
    r.add_argument("--foreground", action="store_true", help="stay attached instead of running in the background")
    r.add_argument("--stop", action="store_true", help="stop the ergostat running here, and its agents' runs "
                                                       "(not those runs: outlive_engine leaves going: --runs)")
    r.add_argument("--runs", action="store_true", help="with --stop: also the runs left going (runs: outlive_engine)")
    r.add_argument("--no-web", action="store_true", help="no web page")
    r.add_argument("--port", type=int, help="the web page's port (default 8781, or the next free one)")
    r.add_argument("--service", nargs="?", const="auto", choices=["auto", "launchd", "systemd"],
                   help="print a launchd agent (macOS) or systemd user unit (or the one named) that keeps it running "
                        "across crashes and reboots, on the page's current port (--install installs it)")
    r.add_argument("--install", action="store_true", help="with --service: install and load it")
    r.add_argument("--replay", metavar="FILE", help="replay a recording (JSON lines {at, event, source, item, data}: "
                                                   "event --recording writes one) on a virtual clock from its first "
                                                   "event, in place of the daemons and collectors, then stop "
                                                   "(docs/DEVELOPMENT.md, Replaying a recording); in the foreground")
    r.add_argument("--fast", action="store_true", help="with --replay: never wait, the clock jumps to whatever is due "
                                                      "next (the default)")
    r.add_argument("--speed", type=float, metavar="X", help="with --replay: X simulated seconds a real second instead")
    r.add_argument("--seed", type=int, default=1, metavar="N", help="with --replay: the seed of every random choice "
                                                                   "and of Python's hashes (default 1)")
    r.add_argument("--serial", action="store_true", help="with --replay (fast): one child process at a time, in a fixed "
                                                        "order, so the same recording, code and seed make the same "
                                                        "record, not only the same model (slower: children otherwise "
                                                        "run side by side, racing as they do live)")
    r.add_argument("--after", metavar="DURATION", help="with --replay: run on this long (simulated) after the last "
                                                      "event (default none)")
    r.add_argument("--for", dest="for_", metavar="DURATION", help="with --replay: stop this long (simulated) after "
                                                                  "the first event, if sooner")
    r.add_argument("--uninstall", action="store_true", help="with --service: unload and remove it")
    topic("projects", cmd_projects, "Every project on this machine, and which are running", named=False)
    cp = topic("compact", cmd_compact, "Roll items' old events up into snapshots (archived) and forget what is past keep: "
                                       "what the engine does every hour", named=False)
    cp.add_argument("--dry-run", action="store_true", help="say what would be rolled up, and change nothing")
    cp.add_argument("--projects", action="store_true", help="the record folders under ~/.ergostat whose repository is "
                                                           "gone (from each one's repo.json); --yes deletes those only")
    cp.add_argument("--yes", action="store_true", help="with --projects: delete them")
    cp.add_argument("--reindex", action="store_true", help="fold the item index again from the record (it is rebuilt "
                                                          "whenever it is missing; the record is the truth)")
    rs = topic("reset", cmd_reset, "Forget this project's record and all that is worked out from it (everything in "
                                           "its state folder but what names the project, and its series in "
                                           "VictoriaMetrics) and start from nothing",
               named=False,
               desc="Forget this project's record and everything worked out from it, and start from nothing: every "
                    "file and folder in its state folder (~/.ergostat/NAME-HASH: the events, the item index, the query "
                    "cache, modelling's state, findings, logs, caches, the block programs' own folders, ...) is "
                    "deleted but repo.json (which repository it is), instance (its id to other ergostats), "
                    "intake.token and remote-tokens.json (what collectors and consumers hold), ai_hold.json (the "
                    "provider's limit) and stopped (a stop on purpose); and this project's series in VictoriaMetrics "
                    "(a server that is away refuses the reset). Refused while it runs, or while runs left going by "
                    "their keepers still do. Without --yes it lists what it would forget and what it keeps.")
    rs.add_argument("--yes", action="store_true", help="do it (without it, says what it would forget)")
    mc = sub.add_parser("mcp", parents=[common], help="Serve ergostat to an AI agent over MCP (stdio)",
                        description="An MCP server on stdin/stdout: check, explain, status, findings, residuals, fit, events, "
                                    "spec, improve_model, stories, try_change, measures, report_done, read_sensor, items, "
                                    "record_event, report_upstream. "
                                    "Add it to Claude Code: claude mcp add ergostat -- ergostat -C DIR mcp")
    mc.set_defaults(fn=cmd_mcp)
    hp = sub.add_parser("help", help="Guides: blocks (writing their programs), ai-agents, spec (the format), modelling "
                                     "(improving a model), improve-model (the skill for an AI agent reviewing one), "
                                     "stories (the owner's stories; stories N: one whole)")
    hp.add_argument("name", nargs="?")
    hp.add_argument("which", nargs="?", help="with stories: the story's number")
    hp.set_defaults(fn=cmd_help)
    w = topic("web", cmd_web, "Serve the web page only", named=False)
    w.add_argument("--port", type=int, help="the web page's port (default 8781, or the next free one)")
    chat = sub.add_parser("chat", parents=[common], help="Talk to the Supervisor")
    chat.add_argument("message", nargs="*", help="what to say first (optional)")
    chat.add_argument("--print-prompt", action="store_true", help="print the Supervisor's brief instead of starting it")
    chat.set_defaults(fn=cmd_chat)
    from .bench import register as bench_topics
    bench_topics(sub, common)
    from .decisions import register as intent_topics
    intent_topics(sub, common)
    from .intent import register as judge_topics
    judge_topics(sub, common)
    from .gated import register as gated_topics
    gated_topics(sub, common)
    from .inbox import register as inbox_topics
    inbox_topics(sub, common)
    from .remote import register as remote_topics
    remote_topics(sub, common)
    from .ai import register as ai_topics
    ai_topics(sub, common)
    from .library import register as library_topics
    library_topics(sub, common)
    from .reports import register as report_topics
    report_topics(sub, common)
    from .worker import register as worker_topic
    worker_topic(sub, common)
    from .trying import register as trying_topics
    trying_topics(sub, common)
    return ap


def cmd_mcp(args) -> int:
    from pathlib import Path

    from ..mcp import serve
    return serve(Path(args.C).resolve() if args.C else Path.cwd())


def cmd_help(args) -> int:
    """``ergostat help [NAME]``: the guides, shipped with ergostat (``helpdocs``)."""
    from .. import helpdocs
    guides = list(helpdocs.guides())
    if not args.name:
        print(HELP)
        print("guides: " + ", ".join(f"ergostat help {g}" for g in guides))
        return 0
    if args.name == helpdocs.STORIES and getattr(args, "which", None):
        text = helpdocs.story(args.which)
        if text is None:
            print(f"no story {args.which!r}; stories: {', '.join(str(s['n']) for s in helpdocs.stories())}",
                  file=sys.stderr)
            return 2
        print(text)
        return 0
    text = helpdocs.read(args.name)
    if text is None:
        print(f"no guide {args.name!r}; guides: {', '.join(guides)}", file=sys.stderr)
        return 2
    print(text)
    return 0


def _more_files() -> None:
    """The soft limit on open files raised toward the hard one (macOS starts at 256): a runner with
    many agents runs a process per agent at once, each with its pipes and log."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        want = 4096 if hard == resource.RLIM_INFINITY else min(4096, hard)
        if soft < want:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    except (ImportError, ValueError, OSError):
        pass


def main(argv: list[str] | None = None) -> int:
    from ..goodmodel import ReadOnlyRecord
    from ..victoria import VictoriaError
    _more_files()
    ap = build()
    argv = list(sys.argv[1:] if argv is None else argv)
    flags_with_value = {"-C", "-s", "--system", "--since", "--at"}
    i = 0
    while i < len(argv) and argv[i].startswith("-"):    # past the global flags to the topic
        i += 2 if argv[i] in flags_with_value else 1
    if i < len(argv) and argv[i] == "status":           # `ergostat status` is the status, as bare `ergostat`
        del argv[i]
    argv[i:] = oldwords.flags(argv[i:])
    args = ap.parse_args(argv)
    if args.version:
        print(f"ergostat {__version__}")
        return 0
    if getattr(args, "help", False) and not args.topic:
        print(HELP)
        return 0
    try:
        if not args.topic:
            return cmd_status(args)
        return args.fn(args)
    except DurationError as e:
        print(e, file=sys.stderr)
        return 2
    except ReadOnlyRecord as e:                         # (an acting path the flags did not tell: refused all the same)
        print(f"ergostat {args.topic or ''} would write to the record ({e}): fix the YAML first (ergostat check shows "
              f"the errors)", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0
    except VictoriaError as e:                          # the readings' store away: said, with how to start it
        print(f"ergostat {args.topic or 'status'}: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        if args.topic == "check":                       # ergostat's own crash: drafted as a report (SPEC §12m)
            _crash(args, e)
        raise


def _crash(args, e: Exception) -> None:
    """A crash in ``check``, drafted as a report for the owner, and said where it is."""
    from pathlib import Path

    from ..reports import crash
    try:
        from .. import model as mdl
        from ..store import Project
        got = crash.noted(Project(mdl.load(Path(args.C).resolve() if args.C else Path.cwd())), e, "check")
    except Exception:
        got = None
    if got:
        print(f"ergostat crashed; a report is drafted for you to read (nothing is sent): ergostat report "
              f"{got['id'].split('/', 1)[1]}", file=sys.stderr)
