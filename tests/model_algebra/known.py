"""What today's engine (``ERGOSTAT_ALGEBRA_ENGINE=current``) is known to fail, so the corpus passes on main while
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
        # ("items follows a projection: select one first") instead of answering empty: beyond 5.4's list, the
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
