"""The questions a page's base query offers, by its kind (solver v3, a prototype: the owner, 2026-12-05, "removing all
custom dashboard pages and replacing them with an intelligent dashboard layout and content solver that makes a good
dashboard by itself").

A base query is of one kind, read from its steps (the page's ``$slice`` written out first): a system (or ``all``), a
list of goals or of blocks, one goal, one item, one block (an agent's), one materialization, or one of the perspectives
(since, progress, forecast, focus). Each kind has a bounded list of questions; each question is a model query (the base
with steps after it, or the text before the perspective with other steps), the component that draws its answer and
the options it is drawn with, and the question it answers in a short line. The page's solver chooses among them (and
the bare slice's sections, 12.2): which are on the page, folded, or left out, and the layout. Nothing here is answered.

Where the questions come from: the hand-built default pages' queries (lib/designs/current.json) were read as the
specification of what each kind of thing needs, and written here as rules by kind, never as a copy of a page: the
same rules give every goal, item, block, materialization and system its questions, whatever its page.

A page's purpose. Two pages may have the same base query: the Overview and the Diagrams are both ``$slice`` of a
system. What tells them apart is what the page is for, said beside its base query (``purpose:`` in the design): a
question says the purposes it serves (``now``: how it is doing now, what is off and what it costs; ``structure``: how
it is built, what is connected to what), and a page with a purpose is offered the questions that serve it (none
said: every question). The words are the owner's to change; they are PLACEHOLDERS until the owner has seen them.

Filters. A question may set a name by a gesture (``on``) and another read it (``$look``): a writer and its readers.
The page keeps a writer's gesture only while one of its readers is on the page, and a reader only with its writer
(the solver's rules); the names are declared by the candidate (``sets``), so a page without them can still draw it.
"""
from __future__ import annotations

from .parse import parse

# (each question: id, its line, the steps after the text it is asked of, the component, its options, the purposes it
#  serves, and: of="base" (after the base query, default), "before" (after what comes before a perspective's step),
#  "upto" (after the perspective's step itself, what follows it left out), "slice" (after the base's first step),
#  head=True (the page's head), on/sets (a gesture and the names it sets), reads (names it reads))
NOW, STRUCTURE = "now", "structure"
BOTH = (NOW, STRUCTURE)

GOAL_COLS = [{"name": "name", "title": "goal", "format": "link", "to": "goal"}, {"name": "state", "title": "status"},
             {"name": "keeps"}, {"name": "value", "title": "now", "format": "number", "unit": "{unit}"},
             {"name": "how far", "none": ""}]
ITEM_COLS = [{"name": "id", "title": "item", "format": "link", "to": "item", "text": ["{name}", "{id}"]},
             {"name": "state"}, {"name": "entered", "title": "in it for", "format": "ago"}]
BLOCK_COLS = [{"name": "name", "title": "block", "format": "link", "to": "agent"}, {"name": "rung", "format": "rung"}]
RUN_COLS = [{"name": "id", "title": "when", "format": "link", "to": "item", "text": "{started|ago}"},
            {"name": "block", "format": "link", "to": "agent"}, {"name": "outcome", "off": "failed"},
            {"name": "took", "format": "duration", "none": ""}]
PROJ_COLS = [{"name": "name", "title": "materialization", "format": "link", "to": "materialization"}]
HEAD = {"format": "fields", "layout": "row", "crumbs": "address", "name": "name"}
FIELDS = {"format": "fields"}


def Q(id_, says, steps, panel, draw=None, purpose=BOTH, **more):
    draw = dict(draw or {})
    if panel == "document" and draw.get("format") == "fields":     # (a row as its fields: C19's since 2026-12-16)
        from ..spec.dashboards import datasheet_of_old
        x = {"kind": panel, "draw": draw}
        datasheet_of_old(x)
        panel, draw = x["kind"], x["draw"]
    return {"id": id_, "says": says, "steps": steps, "panel": panel, "draw": draw, "purpose": list(purpose), **more}


# A system's purpose (the owner, 2026-12-06: "I don't really know what the purpose of this system is ... If a system is
# meant to produce some outcome, a primary projection (or several) reaches its end state: I might want to see how many
# reach their end state in the time period and the rates they do that"). Its work: the materializations in it (or in the
# systems inside it) whose items reach a finished state, read from the model (``purpose_materializations``), never named
# here; ``{work}`` is their names. Asked of ``within``: the slice with what is inside it (at the top level, all).
PURPOSE = [
    Q("purpose", "Its work done",
      "materializations | where name in ({work}) | show name, title, finished, finished an hour, not finished, "
      "finished states | sort -finished | as table", "stat",
      {"value": "finished", "label": ["title", "name"], "href": "name", "to": "materialization",
       "of": ["{finished states}, {finished an hour} an hour; {not finished} open", "{finished states}"],
       "empty": "None of its work reached its end in the window."}, (NOW,), of="within", importance=3.2, lead=True),
    Q("purpose-rate", "Its work done, over the window",
      "materializations | where name in ({work}) | moved | where finished = 1 | count by time, materialization | as time-chart",
      "time-chart", {"style": "bars", "legend": "below", "coarsen": 30,
                     "empty": "None of its work reached its end in the window."},
      (NOW,), of="within", importance=2.4),
]

RULES: dict[str, list[dict]] = {
    # ---- a system, or all of the model: how it is doing (now) and how it is built (structure)
    "system": [
        Q("goals", "Are its goals met?", "goals | show name, state, keeps, value, unit, how far, why | as table", "table",
          {"columns": [*GOAL_COLS, {"name": "why", "none": ""}], "flex": "why", "empty": "No goal is held here."}),
        Q("decisions", "What waits for me to decide?", "inbox | where state = waiting | sort asked | as decisions",
          "decisions", {"answer": "inbox", "why": "root", "link": "entry", "empty": "Nothing waits for you."}, (NOW,),
          quiet=True),
        Q("health", "Is anything alarming or failing?", "blocks alarm | as table", "stat",
          {"count": True, "hide_zero": True, "empty": "No alarm raised."}, (NOW,)),
        Q("glance", "What does it hold now, by materialization?",
          "materializations | drop internal | where objects | show name, title, by state, objects, open | as table", "stat",
          {"label": ["title", "name"], "href": "name", "to": "materialization", "of": ["unfinished of {objects}"],
           "segments": "by state", "hide_zero": True, "empty": "Nothing is on the record here in the window."}, (NOW,)),
        Q("inside", "Which systems are inside it?", "systems | show name, goals inside, inside | as table", "table",
          {"columns": [{"name": "name", "title": "system", "format": "link", "to": "system"},
                       {"name": "goals inside", "title": "its goals", "none": ""}]}, BOTH, quiet=True),
        Q("spend", "What does it cost over the window?", "costs | as series", "time-chart",
          {"empty": "Nothing spent in the window."}, (NOW,)),
        Q("budgets", "How much of its AI cap is spent?", "budgets | show name, spent, cap | as stat", "stat",
          {"value": "spent", "label": "name", "cap": "cap", "empty": "No AI cap here."}, (NOW,)),
        Q("consumers", "What consumed the most?", "costs | first 8 | as table", "table",
          {"empty": "Nothing consumed in the window."}, (NOW,)),
        Q("flows-of", "How do its stocks and flows connect?", "drop edges information | as dynamics", "diagram", {},
          (NOW,), fit=True),
        Q("dynamics-legend", "How is it built, stock by flow?", "as dynamics", "diagram", {"legend": True},
          (STRUCTURE,), fit=True),
        Q("stocks", "Where are its stocks heading?", "stocks, auxiliaries | as series", "time-chart",
          {"nulls": "connect", "split": "unit", "empty": "No stock of its own here, or none read in the window."}, (NOW,)),
        Q("flows", "How fast do its flows run?", "flows | as series", "time-chart",
          {"empty": "No flow of its own here, or none known in the window."}, (NOW,)),
        Q("runs-by-outcome", "How did its blocks' runs end, over time?",
          "blocks | runs | count by time, outcome | as time-chart", "time-chart",
          {"style": "bars", "legend": "below", "empty": "No block has run in the window."}, (NOW,)),
        Q("blocks-ran", "Which blocks ran most, and how long did they take?",
          "blocks ran | show name, runs in window, failed in window, took p50, took p90, cost in window "
          "| sort -runs in window | first 8 | as table", "table",
          {"columns": [*BLOCK_COLS[:1], {"name": "runs in window", "title": "runs"},
                       {"name": "failed in window", "title": "failed"}, {"name": "took p50", "format": "duration"},
                       {"name": "took p90", "format": "duration"}], "empty": "No block has run in the window."}, (NOW,)),
        Q("feedback", "Which feedback loops does it close?", "feedback | as table", "table", {}, (STRUCTURE,)),
        Q("materializations", "Which materializations are drawn, and how big are they?",
          "materializations drawn | show name, objects, drawn, process map | as table", "table",
          {"columns": [*PROJ_COLS, {"name": "objects", "title": "items", "format": "number"}, {"name": "drawn"},
                       {"name": "process map", "none": ""}]}, (STRUCTURE,)),
        Q("relate", "How do its materializations relate?", "materializations | drop internal | associations | as graph", "graph",
          {"layout": "right", "counts": False}, (STRUCTURE,)),
        Q("associations", "Which materialization links to which?", "materializations | drop internal | associations | as table",
          "table", {}, (STRUCTURE,), quiet=True),
        Q("quiet", "Which materializations saw nothing in the window?",
          "materializations | drop internal | show name, title, quiet | where quiet | as table", "table",
          {"columns": PROJ_COLS}, (NOW,), quiet=True),
    ],
    # ---- a list of goals ($system | goals)
    "goals": [
        Q("attention", "Which goals need attention, and where are they stuck?",
          "attention | where group != waiting | as table", "table",
          {"group": ["group"], "group_head": "{heading}", "flex": "says",
           "empty": "Nothing needs attention."}),
        Q("every", "How is each goal doing?", "show name, state, keeps, value, unit, how far, why | as table", "table",
          {"columns": [*GOAL_COLS, {"name": "why", "none": ""}], "flex": "why"}),
        Q("inside", "Which systems hold them?", "systems | show name, goals inside, inside | as table", "table",
          {"columns": [{"name": "name", "title": "system", "format": "link", "to": "system"},
                       {"name": "goals inside", "title": "its goals", "none": ""}]}, quiet=True),
        Q("quiet", "Which systems are quiet?", "systems quiet | show name, quiet | as table", "table", {}, quiet=True),
    ],
    # ---- a list of blocks ($system | blocks): the agents
    "blocks": [
        Q("standing-out", "Which failed their last run?", "where exception = 'last run failed' | as table", "stat",
          {"count": True, "hide_zero": True, "empty": "None stands out."}),
        Q("roster", "Who fills each role, at which rung, and is it busy?",
          "show name, agent, rung, roles, now, busy, waiting, cost in window | sort agent, name | as table", "table",
          {"group": ["agent"], "columns": [*BLOCK_COLS, {"name": "roles"}, {"name": "now", "none": ""}]}),
        Q("daemons", "Which daemons run, and are they up?", "daemons | as table", "table", {}, quiet=True),
    ],
    # ---- one goal
    "goal": [
        Q("head", "What is it, and is it met?", "show name, state, keeps, stuck at, who acts | as document", "document",
          {**HEAD, "kind": "goal", "columns": [{"name": "state"}, {"name": "keeps"}, {"name": "stuck at", "none": ""}]},
          head=True),
        Q("off", "Is it off now, and since when?", "show r, y | as series", "time-chart",
          {"empty": "Not measurable yet: no reading in the window."}, fit=True),
        Q("acted", "What acted on it, and when?", "blocks | runs | as spans", "spans",
          {"lane": "block", "start": "started", "end": "ended", "label": "outcome", "emphasis": "failed",
           "now": True, "range": "window", "empty": "No block of its loop has run in this window."}, fit=True),
        Q("parts", "What makes up its loop, and who fills each role?", "parts | as table", "table", {}),
        Q("cause", "Why is it off?", "show root, who acts, how, holds, root evidence | as document", "document",
          FIELDS, quiet=True),
        Q("steps", "Where does its loop stop, step by step?", "steps | as table", "table", {}),
        Q("items", "Which items does it count, and why are they not done?",
          "goals | items | where counted | show id, name, state, entered, waiting | sort entered | first 25 | as table",
          "table", {"columns": [*ITEM_COLS, {"name": "waiting", "title": "why it is not done", "none": ""}],
                    "flex": "waiting", "empty": "No unfinished item its stock counts."},
          on={"click": {"set": "look", "from": "id"}}, sets={"look": "item"}),
        Q("runs-of-look", "Which runs touched the chosen item?", "blocks | runs | where item = $look | sort -started "
          "| as table", "table", {"columns": RUN_COLS, "page": 10, "empty": "No run of its loop touched this item."},
          reads=["look"]),
        Q("events-of-look", "What happened to the chosen item?",
          "all | item $look | items | events | where not type ~ claude.* | as log", "log",
          {"changes": True, "compact": True, "page": 25, "empty": "Choose an item above."}, of="none", reads=["look"]),
        Q("funnel", "How have its changes gone so far?", "funnel | as table", "table", {}, quiet=True),
        Q("acting", "Which agents act on it?", "blocks | show name, rung, state, failing | as table", "table",
          {"columns": [*BLOCK_COLS, {"name": "state"}, {"name": "failing", "none": ""}]}),
        Q("feedback", "Which feedback loops is it in?", "feedback | as table", "table", {}, quiet=True),
        Q("control", "How is it controlled, and how well?",
          "show control says, law, process, fit, settling, saturation, behaviour | as document", "document", FIELDS),
        Q("proposals", "What is proposed for its loop?", "proposals | as table", "table", {}, quiet=True),
        Q("decisions", "What has its controller decided?", "decisions | sort -count | as table", "table", {},
          quiet=True),
    ],
    # ---- one item (all | item ID)
    "item": [
        Q("head", "What is it, and where is it now?",
          "items | show id, materialization, name, state, entered, first, latest, last, runs n, cost | as document",
          "document", {**HEAD, "kind": "{materialization}", "columns": [{"name": "state"}, {"name": "entered", "format": "ago"}]},
          head=True),
        Q("what", "What are its fields?", "items | fields | as document", "document",
          {"format": "fields", "layout": "row", "empty": "No fields."}),
        Q("stands-out", "Where does it stand out among its peers?", "items | placed | first 3 | as table", "table", {},
          quiet=True),
        Q("life", "What happened to it, over its life?", "changes | as spans", "spans",
          {"height": 56, "start": "start", "end": "end", "range": "spans", "now": True}, fit=True,
          on={"drag": {"set": ["from", "to"]}}, sets={"from": "time", "to": "time"}),
        Q("through", "Which parts did it pass through then?", "between $from and $to | through | as spans", "spans",
          {"lane": {"column": "lane"}, "start": "start", "end": "end", "label": "way", "label_at": "hover",
           "now": True, "range": "spans", "empty": "It touched no part of the model then."}, fit=True,
          reads=["from", "to"]),
        Q("record", "What changed then, and who changed it?",
          "between $from and $to | changes | show time, type, field, from, to, by, part | as table", "table",
          {"empty": "No change recorded."}, reads=["from", "to"]),
        Q("where", "Where is it in its process?", "as process", "diagram",
          {"node": {"wip": True}, "counts": True, "hide_unreached": True}, fit=True),
        Q("next", "Where is it likely to go next?", "items | next | as table", "table", {}),
        Q("why", "Why isn't it done?", "items | show waiting, next, why, evidence | where waiting | as document",
          "document", FIELDS, quiet=True),
        Q("lineage", "Who set each of its fields?", "items | lineage | as table", "table", {}),
        Q("writers", "What writes it?", "items | writers | as table", "table", {}, quiet=True),
        Q("readers", "What in the model reads it now?", "items | readers | as table", "table",
          {"group": ["kind"], "group_head": "{kind}", "empty": "Nothing in the model counts it now."}),
        Q("related", "Which items is it linked to?", "items | associations | as table", "table",
          {"group": ["association"], "group_head": "{association}"}),
        Q("work-log", "What work was done on it?", "items | with runs | with sessions | events | as log", "log",
          {"changes": True, "page": 50, "open": {"session": "transcript", "run": "log"}}),
        Q("compare", "How does its time compare with its peers'?", "items | compare | as bars", "bars",
          {"category": "state", "range": ["p50", "p90"], "mark": "took", "format": "duration"}, quiet=True),
        Q("numbers", "How have its numbers changed?", "items | numbers | as series", "time-chart",
          {"split": "series"}, quiet=True),
    ],
    # ---- one block: an agent's roles
    "block": [
        Q("head", "Who is it, at which rung, and what does it serve?",
          "show name, rung, agent, agent says, busy, waiting, system, serves, about | as document", "document",
          {**HEAD, "kind": "agent", "columns": [{"name": "rung", "format": "rung"}, {"name": "agent", "title": "runs on"},
                                               {"name": "serves", "none": "no goal"}]}, head=True),
        Q("did", "What did it do in the window, and at what cost?",
          "show runs in window, failed in window, took p50, took p90, cost in window | as document", "document",
          {"format": "fields", "layout": "row"}),
        Q("runs", "Which runs did it do, and how did they end?", "runs | as table", "table",
          {"page": 10, "flex": "said", "empty": "No run of it is kept in the record."}, on={"click": "link"}),
        Q("loop", "Which loop does it act in?", "loops | as control", "diagram",
          {"layout": "row", "values": "live", "mark": {"stops": "off"}, "notes": "stuck"}, fit=True),
        Q("episodes", "What has happened to it, episode by episode?", "episodes | as table", "table",
          {"page": 10, "flex": "why"}, quiet=True),
        Q("made", "What did it make?", "made | where materialization != session | as table", "table",
          {"page": 10, "empty": "Nothing it made is on the record."}),
        Q("sessions", "Which AI sessions did it hold?", "sessions | sort -started | as table", "table", {},
          quiet=True),
        Q("log", "How does its log end?", "where log | show log | as document", "document",
          {"format": "log-tail", "column": "log", "lines": 15}, quiet=True),
        Q("ladder", "Is it moving down the ladder?",
          "where ladder | show ladder phase, moving to, agreement said, held | as document", "document", FIELDS,
          quiet=True),
        Q("agreement", "How often does its replacement agree with it?", "show agreement share | as series",
          "time-chart", {"style": "step", "legend": "none", "y": {"min": 0, "max": 1}}, quiet=True),
        Q("compared", "Where did its replacement disagree?", "compared | as table", "table", {}, quiet=True),
        Q("definition", "How is it defined?", "show definition, defined at | as document", "document",
          {"format": "yaml", "column": "definition"}, quiet=True),
        Q("conversation", "What is it saying now?", "where resident | sessions | sort -started | first 1 | events "
          "| as transcript", "transcript", {"cut": 6}, quiet=True),
        Q("queue", "What waits for its next turn?", "where resident | queue | as table", "table", {}, quiet=True),
    ],
    # ---- one materialization: its items and how they move
    "materialization": [
        Q("head", "What is it, and how many items does it hold?",
          "materializations | show name, title, id pattern, objects, not finished, system, description | as document",
          "document", {"format": "fields", "heading": 1, "name": "name", "under": "description",
                       "columns": [{"name": "objects", "title": "items", "format": "number"},
                                   {"name": "not finished", "format": "number"}]}, head=True),
        Q("moves", "How do its items move from state to state?", "moves | as graph", "graph", {},
          on={"click": {"set": "state", "from": "id"}}, sets={"state": "state"}),
        Q("items", "Which items are in the chosen state?",
          "items | where state = $state | show id, name, state, entered, last | as table", "table",
          {"columns": ITEM_COLS}, reads=["state"]),
        Q("schema", "What fields do its items carry?", "as schema", "schema", {}),
        Q("events", "Which events arrive, and how fast?", "events | rate per minute by time, kind | as time-chart",
          "time-chart", {"style": "bars", "stack": "stacked", "legend": "below"}),
        Q("stays", "How long do items stay in each state?", "states | show items now, median stay, p90 stay | as bars",
          "bars", {"category": "state", "range": ["median stay", "p90 stay"], "format": "duration",
                   "empty": "No item has left a state yet."}),
        Q("states-over-time", "How many items are in each state, over time?",
          "states | where not finished | show items | as series", "time-chart", {"style": "stacked"}),
        Q("counted", "What in the model counts its items?", "counted | as table", "table",
          {"group": ["kind"], "group_head": "{kind}", "empty": "Nothing in the model counts these items."}, quiet=True),
        Q("associations", "Which other materializations do its items link to?", "associations | as table", "table", {},
          quiet=True),
        Q("kinds", "Which kinds of event make its items?", "kinds | as table", "table", {}, quiet=True),
        Q("definition", "How is it defined?", "definition | as document", "document",
          {"format": "yaml", "fold": "As the model defines it"}, quiet=True),
    ],
    # ---- the perspectives (rows of a slice): their own questions only
    "since": [
        Q("when", "When did it happen?", "sum count by time, kind | as time-chart", "time-chart",
          {"style": "bars", "empty": "Nothing happened here in this time."}),
        Q("what", "What happened, part by part?", "as table", "table", {}),
        Q("goals-then", "Where were the goals then, and where are they now?",
          "progress | show goal, state, setpoint, toward | as table", "table", {}, of="upto"),
    ],
    "progress": [
        Q("each", "How far has each goal come, and how fast?", "as table", "table", {}),
        Q("finished", "How many items finished, step by step?",
          "materializations | drop internal | moved | where finished = 1 | count by time, materialization | as time-chart",
          "time-chart", {"style": "bars", "empty": "No item finished in the window."}, of="slice"),
        Q("values", "What has each goal's value been over the window?",
          "goals | show name, y over window, allowed lo, allowed hi | as table", "table", {}, of="slice"),
    ],
    "forecast": [
        Q("each", "Where is each stock heading?", "as table", "table", {}),
        Q("levels", "What have its stocks' levels been?", "stocks | as time-chart", "time-chart",
          {"empty": "No stock here is measured."}, of="slice"),
        Q("how", "How is it worked out?", "first 1 | show method | as document", "document",
          {"format": "markdown", "column": "method"}, quiet=True),
    ],
    "focus": [
        Q("loops", "Which loops are off?", "as control", "diagram",
          {"empty": "Every goal here is met."}, fit=True),
        Q("happened", "What happened to them?", "happened | as table", "table", {}),
        Q("ahead", "Where are they heading?", "forecast | show name, says | as table", "table", {}),
        Q("ranked", "What do they hold, ranked?", "show via, kind, name, state | as table", "table", {}),
    ],
}
# a materialization's own questions, beside every materialization's: the decisions' materialization (ergostat.inbox) is what waits for
# the owner (NOTES: "for you" is decisions)
OWN = {
    "ergostat.inbox": [
        Q("waiting", "What waits for me to decide?", "($slice; all) | inbox | where state = waiting | sort asked "
          "| as decisions", "decisions", {"answer": "inbox", "why": "root", "link": "entry",
                                          "empty": "Nothing waits for you."}, of="none", none_is_answer=True),
    ],
}
PERSPECTIVES = ("since", "progress", "forecast", "focus")
MOST = 24                                   # (a kind's questions, at most: the solver's search stays bounded)


def _kind_of_steps(steps) -> str:
    """The kind of what a query's steps leave: the last step that names one."""
    kind = "system"
    for s in steps:
        if s.name in ("goal", "item", "block", "materialization"):
            kind = s.name
        elif s.name == "system":
            kind = "system"
        elif s.name == "nouns":
            ks = s.args.get("kinds") or []
            kind = "goals" if ks == ["goal"] else "blocks" if ks == ["block"] else "parts"
        elif s.name in PERSPECTIVES:
            kind = s.name
    return kind


def kind_of(text: str, slice_text: str | None) -> tuple[str, int | None]:
    """The kind of a base query, its ``$slice`` written out first (its own steps after it), and the index of its
    perspective step (None: none)."""
    q = parse(text)
    start = q.start
    if getattr(start, "members", None):             # (($slice; all | …) | …: the first that answers, the first read)
        start = start.members[0]
        pre = list(start.steps)
        start = start.start
    else:
        pre = []
    steps = list(pre)
    if getattr(start, "kind", None) == "var" and getattr(start, "text", None) == "slice" and slice_text:
        try:
            steps = list(parse(slice_text).steps) + steps
        except Exception:                           # (a slice that does not read: the base's steps alone)
            pass
    persp = next((i for i in range(len(q.steps) - 1, -1, -1) if q.steps[i].name in PERSPECTIVES), None)
    return _kind_of_steps([*steps, *q.steps]), persp


def purpose_materializations(spec, system: str | None, finished_of) -> list[str]:
    """The materializations a system's work is: those defined in it or in a system inside it (process.kinds_of), the model's
    own (answer.own_materialization: not ergostat's, not a template's), whose items reach a finished state (``finished_of(name)``: declared, or what the
    record shows they never leave), in their declared order; at most three."""
    from ..process import kinds_of
    from .answer import own_materialization
    out = []
    for k in kinds_of(spec, system or None):
        if not own_materialization(spec, k):            # (ergostat's own, the built-in session, a template's: not its work)
            continue
        try:
            if finished_of(k):
                out.append(k)
        except Exception:                           # (a materialization the index cannot read now: not its work)
            continue
    return out[:3]


def candidates(model, text: str, slice_text: str | None, ok=None, within: str | None = None,
               work: list[str] | None = None) -> dict:
    """The questions a base query offers (its kind's), each a model query, its component and options, the line it
    answers, the purposes it serves; those the model cannot answer (``ok(query)`` false: the analyser refuses it) left
    out. ``kind``: the base's kind. ``within``: the slice with what is inside it (``all`` at the top level); ``work``:
    its purpose materializations (``purpose_materializations``): a system's purpose questions are asked of them."""
    q = parse(text)
    kind, persp = kind_of(text, slice_text)
    base = text.strip()
    before = base[:q.steps[persp].at[0]].rstrip().rstrip("|").rstrip() if persp is not None else base
    upto = base[:q.steps[persp].at[1]].rstrip() if persp is not None else base
    slice_ = base[:q.steps[0].at[0]].rstrip().rstrip("|").rstrip() if q.steps else base
    rules = [*RULES.get(kind, [])[:MOST]]
    if kind == "system" and work and persp is None:
        rules = [{**r, "steps": r["steps"].replace("{work}", ", ".join(work))} for r in PURPOSE] + rules
    last = q.steps[-1] if q.steps else None
    if kind == "materialization" and last is not None and last.name == "materialization":
        rules += OWN.get(getattr(last.args.get("name"), "text", ""), [])
    # (a page taken from a list (the goals, the blocks) and narrowed to another kind: the list's questions too,
    # asked of the list itself, $slice)
    lists = _kind_of_steps(parse(slice_text).steps) if slice_text and "$slice" in base else None
    if lists in ("goals", "blocks") and lists != kind:
        rules += [{**r, "of": "slice-itself"} for r in RULES[lists]]
    out = []
    for r in rules:
        of = r.get("of", "base")
        head = {"base": base, "before": before, "slice": slice_, "none": "", "slice-itself": "$slice", "upto": upto,
                "within": within or base}[of]
        query = f"{head} | {r['steps']}" if head else r["steps"]
        if ok is not None and not ok(query):
            continue
        c = {k: v for k, v in r.items() if k not in ("steps", "of")}
        out.append({**c, "query": query})
    return {"kind": kind, "candidates": out}


# ---- the scope graph's candidates (docs/proposals/model-shaped-pages.md, stage 3): each view's parts drawn, and the
# system's questions asked of each part, every one carrying its scope (its element set and view) as a fact for the
# solver. Bounded: the parts of each view and the truly separable parts only, never unions of them; ranked, the first
# MOST_SCOPED kept, and what is dropped said (``scoped_dropped``). Each says the question it is a scoped version of
# (``question``: the system's question's id, or the drawing's view, as the bare plan's sections name it), so a page's
# coverage counts it with the question asked of the whole.
MOST_SCOPED = 24                            # (PLACEHOLDER: the solver's search stays bounded; MOST, a kind's)
DRAWN_AS = {"dynamics": "dynamics", "control": "control", "process": "process", "loop": "control",
            "lifecycle": "process"}
SCOPED = [
    # (id, says, steps, panel, draw, needs: the kinds the scope must hold)
    ("stocks", "Where are {name}'s stocks heading?", "stocks, auxiliaries | as series", "time-chart",
     {"nulls": "connect", "split": "unit", "empty": "None of its stocks read in the window."}, ("stock", "auxiliary")),
    ("goals", "Are {name}'s goals met?", "goals | show name, state, keeps, value, unit, how far, why | as table",
     "table", {"columns": [*GOAL_COLS, {"name": "why", "none": ""}], "flex": "why"}, ("goal",)),
    ("purpose", "How much of {name}'s work reached its end?",
     "materializations | show name, title, finished, finished an hour, not finished, finished states | sort -finished | as table",
     "stat", {"value": "finished", "label": ["title", "name"], "href": "name", "to": "materialization",
              "of": ["{finished states}, {finished an hour} an hour; {not finished} open", "{finished states}"],
              "empty": "None of its work reached its end in the window."}, ("materialization",)),
    ("runs-by-outcome", "How did {name}'s blocks' runs end?", "blocks | runs | count by time, outcome | as time-chart",
     "time-chart", {"style": "bars", "legend": "below", "empty": "No block of it ran in the window."}, ("block",)),
]


def share_of(s, alike: list) -> float:
    """How much of its view a part is: its elements over all its view's parts' (a fact: a part's panel answers that
    share of the question the whole's answers)."""
    total = sum(len(x.elements) for x in alike) or 1
    return round(len(s.elements) / total, 3)


def _drawn_view(s) -> str:
    """The view a truly separable part is drawn in: control when it holds a goal, else dynamics when a stock, else
    process (the note's 6: one diagram a part, of the view that suits it)."""
    if s.view != "model":
        return DRAWN_AS[s.view]
    kinds = {x.split(".", 1)[0] for x in s.elements}
    return "control" if "goal" in kinds else "dynamics" if kinds & {"stock", "auxiliary"} else "process"


def scoped(sg, base: str, ok=None) -> tuple[list[dict], list[str]]:
    """The scope graph's candidates: a diagram of each part of a view that has two or more (each goal's loop and each
    lifecycle when there are two or more of them), and SCOPED's questions of each part of the truly separable parts
    and of each view's parts, when there are two or more; one candidate per element set and question (a part the
    same in two views is asked once). Ranked: the drawings first (invariant 9: the diagram is primary), then by the
    parts each holds (goals first); the first MOST_SCOPED kept."""
    by_view: dict[str, list] = {}
    for s in sg.scopes:
        if not s.rest:
            by_view.setdefault(s.view, []).append(s)
    out, seen = [], set()

    def fact(s) -> dict:
        return {"id": s.id, "view": s.view, "elements": sorted(s.elements), "parts": list(s.parts),
                "share": share_of(s, by_view.get(s.view) or [s])}
    for view in ("model", "control", "dynamics", "process", "loop", "lifecycle"):
        ss = by_view.get(view) or []
        if len(ss) < 2:
            continue
        for s in ss:
            if view in ("loop", "lifecycle"):         # (a loop alone in its control part says what the part says)
                over = [p for p in by_view.get(DRAWN_AS[view], []) if p.elements & s.elements]
                if len(over) == 1 and sum(1 for o in ss if o.elements & over[0].elements) == 1:
                    continue
            kinds = {x.split(".", 1)[0] for x in s.elements}
            rank = len(s.elements) + 10 * ("goal" in kinds) + 5 * (view == "model")
            drawn = _drawn_view(s)
            key = (frozenset(s.elements), "diagram")
            if key not in seen:
                seen.add(key)
                out.append((rank + 1000, {"id": f"scope-{s.id}", "says": f"How is {s.name} built? ({view})",
                                       "query": f"{base} | scope {s.id} | as {drawn}", "panel": "diagram",
                                       "draw": {}, "purpose": list(BOTH), "fit": True, "scope": fact(s),
                                       "question": drawn}))
            if view in ("loop", "lifecycle"):
                continue
            for qid, says, steps, panel, draw, needs in SCOPED:
                if not kinds & set(needs):
                    continue
                key = (frozenset(s.elements), qid)
                if key in seen:
                    continue
                seen.add(key)
                out.append((rank, {"id": f"scope-{qid}-{s.id}", "says": says.format(name=s.name),
                                   "query": f"{base} | scope {s.id} | {steps}", "panel": panel, "draw": dict(draw),
                                   "purpose": [NOW], "scope": fact(s), "question": qid}))
    out.sort(key=lambda x: (-x[0], x[1]["id"]))
    kept, dropped = [], []
    for _, c in out:
        if ok is not None and not ok(c["query"]):
            dropped.append(f"{c['id']}: the analyser refuses it")
        elif len(kept) >= MOST_SCOPED:
            dropped.append(f"{c['id']}: past the first {MOST_SCOPED}")
        else:
            kept.append(c)
    return kept, dropped
