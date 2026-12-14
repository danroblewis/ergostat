"""What today's engine (``ALGEBRA_ENGINE=current``) is known to fail, so the corpus passes on main while
saying exactly where today's language breaks the algebra. Each entry names the doc's section. An implementer takes an
entry out as the engine stops failing it (the tests say when: a law that now holds for a family fails until it is
taken out). Against any other engine these lists are not used: every law must hold.

Families are gen_query's names. An L3 finding is a pair of families, explained when either is listed."""

LAWS_TODAY: dict[str, set[str]] = {
    "L1": {
        "keep",                       # 5.4 item 3: keep A errors when A was narrowed away
        "around", "connecting",       # the same for a walking step's endpoint (a finding beyond 5.4: same mechanism)
        "first", "sort",              # 5.4 item 2: first and sort turn parts into rows, so as control then fails
        "loops (today's widening)",   # 5.4 item 1, 6.2: loops before a drawing widens
        # a converting step (items, runs, events) after a narrowing that left none of what it follows errors
        # ("items follows a materialization: select one first") instead of answering empty: beyond 5.4's list, the
        # same rule as item 3 (empty, with a note) applied to the conversions
        "an emptied slice errors",
    },
    "L2": {"loops (today's widening)"},   # 5.4 item 1: loops | loops widens again
    "L3": {"keep"},                   # 5.4 item 3: keep in one order errors, in the other answers empty
    "L4": set(),
}

# the families in new words: today's language has no form for them, so every query of them is unsupported
NEW_FAMILIES = {"block", "drop (…)", "goal in (…)", "in (…)", "loops through"}

COVER_TODAY = {"costs",                # 5.4 item 4: costs ignores the slice
               "an emptied slice errors"}   # runs on a goal with no blocks errors instead of answering none


# ---- the model algebra's own engine (ALGEBRA_ENGINE unset once parse.ALGEBRA is, or ergostat.modelquery.answer:algebra):
# where the corpus asks two things of one query that cannot both hold, each said with the doc's section. Nothing here
# excuses a wrong answer: each entry is a contradiction between two expectations, or a doc-named change a golden's
# verdict did not foresee. Take an entry out when the corpus settles it.

# the old loops before a drawing: kept for one release as the alias of migrate.py's rewrite (Q | loops -> start |
# loops through (Q): every loop through the parts, within the start: a widening, 6.2), as the case "loops through,
# from all" and tests/test_model_query_control.py expect; and as a listing before as table (D2, 16: "the old loops
# listing stays a listing until feedback has been out for a release"). The laws read it as a narrowing step.
ALGEBRA_LAWS: dict[str, set[str]] = {"L1": {"loops (today's widening)"}, "L2": {"loops (today's widening)"}}

ALGEBRA_NEW = {
    # migrate.py's focus rule (doc 16): a singular hands its focus to a one-row answer, a reading, or a step that
    # reads only it; as table is none of those, so all | materialization P | show … | as table is P's submodel (20
    # parts), and migrate leaves those saved tables alone. The case expects the one row.
    "the focus, for a table of its own row": "the focus rule (16): as table is not a focus rendering; migrate.py "
                                             "leaves these saved tables alone",
}

ALGEBRA_GOLDENS = {
    "chirp | keep where kind = stock": "a parse error today and in the new grammar (keep names parts); its verdict "
                                       "expects the bare slice, which a query that cannot be read never is",
    "all | fold tasks | as dynamics": "5.4 item 9: all is opened in all three views, so folding tasks leaves "
                                      "modelling open; the verdict reads fold as a narrowing and expects the same",
    "all | where kind = block and name = triage | show agreement share | as series":
        "a name the model does not have stays an error after a singular (5.4 item 3); the old where answered empty",
}
