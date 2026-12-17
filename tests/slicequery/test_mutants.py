"""The mutants of the design's Appendix F.3, on the engine: each breaks one definition the way an audit finding or a
review finding did (its source text changed, compiled, and put in place of the function for this test alone), and the
law checks must catch it."""

import inspect
import textwrap
import types

import pytest

from ergostat.slicequery import paths, picture, steps

from .laws import LAWS, check

MUTANTS = {
    "where keeps a failing member's contents (U)": (steps, "where",
        "return Slice(frozenset(x for x in sl.H if verdict(g, test, x, memo) is not False), sl.W)",
        "return Slice(frozenset(x for x in sl.H if verdict(g, test, x, memo) is not False or "
        "(g.parent[x] >= 0 and verdict(g, test, g.parent[x], memo) is False and not test.tests(g, x))), sl.W)"),
    "follow from the first 2 members only (C, finding 8)": (steps, "follow",
        "T, used, notes = paths.endpoints(g, text, sl.H, ctx.S0)",
        "T, used, notes = paths.endpoints(g, text, sorted(sl.H)[:2], ctx.S0)"),
    "follow stops after one hop (R, findings 16, 17)": (paths, "reach",
        "                        queue.append((y, t2))",
        "                        queue.append((y, t2)) if x in sources else None"),
    "between keeps one shortest path (G, finding 18)": (steps, "between",
        "P |= paths.on_simple_paths(adj, SRC, DST) - {SRC, DST}",
        "P |= set(sorted(paths.on_simple_paths(adj, SRC, DST) - {SRC, DST}, key=str)[:2])"),
    "follow seeds from the context too (review 1)": (steps, "follow",
        "T, used, notes = paths.endpoints(g, text, sl.H, ctx.S0)",
        "from .slice import context\nT, used, notes = paths.endpoints(g, text, sl.H | context(g, sl.H), ctx.S0)"),
    "a test spans kinds, no scope (review 3)": (steps.Cmp, "tests",
        "return (self.scope is None or sc == self.scope or g.kind[x] == self.scope) and self.attr in g.scope_attrs[sc]",
        "return self.attr in g.kind_attrs[g.kind[x]]"),
    "r{0,0} accepts one copy (review 4)": (paths, "_parse",
        "            nfa.edge(cur, None, F)\n            if hi is None:",
        "            nfa.edge(cur, None, F)\n            if hi == 0:\n                a, b = copy()\n"
        "                nfa.edge(cur, None, a)\n                nfa.edge(b, None, F)\n            if hi is None:"),
    "during drops items too (W, finding V5)": (steps, "window",
        "return Slice(frozenset(x for x in sl.H if in_window(ctx.g, x, W)), W)",
        "return Slice(frozenset(x for x in sl.H if in_window(ctx.g, x, W) and not (ctx.g.kind[x] == 'item' and W[0] > 1)), W)"),
    "the picture's time counts the newest 3 (S, finding 15)": (picture, "picture",
        "    for x in H:\n        t = g.time[x]\n        if t is not None:\n            hist[",
        "    for x in sorted(H, key=lambda x: -(g.time[x] or 0))[:3]:\n        t = g.time[x]\n        if t is not None:\n            hist["),
}


def mutated(owner, name, old, new):
    """``owner.name`` compiled again from its source with ``old`` replaced by ``new`` (a one-line ``old`` found by its
    text and ``new``'s lines indented as it was; a longer one exactly), in its module's namespace."""
    fn = getattr(owner, name)
    src = textwrap.dedent(inspect.getsource(fn))
    if "\n" in old:
        assert old in src, (name, old)
        src = src.replace(old, new, 1)
    else:
        at = src.index(old.strip())
        indent = src[src.rfind("\n", 0, at) + 1:at]
        src = src[:at] + new.strip().replace("\n", "\n" + indent) + src[at + len(old.strip()):]
    ns = dict(vars(inspect.getmodule(fn)))
    exec(compile(src, f"<mutant {name}>", "exec"), ns)
    return ns[name]


@pytest.mark.slow
@pytest.mark.parametrize("mutant", sorted(MUTANTS))
def test_every_mutant_is_caught(mutant, monkeypatch):
    owner, name, old, new = MUTANTS[mutant]
    fn = mutated(owner, name, old, new)
    monkeypatch.setattr(owner, name, fn)
    caught = None
    for law in sorted(LAWS):
        for seed in range(3):
            try:
                why = check(LAWS[law], seed=seed + 100, graphs=60, tries=3)
            except Exception as e:                     # a mutant that breaks the engine outright is caught too
                why = f"raised {type(e).__name__}"
            if why:
                caught = f"{law}: {why}"
                break
        if caught:
            break
    if caught is None:                                 # the audit's own tests, on the store-free graphs
        from . import test_audit
        for t in (test_audit.test_C_no_cap_counts_or_reaches_less_than_all, test_audit.test_R_no_radius_in_follow_or_between,
                  test_audit.test_G_between_keeps_every_path_not_one_shortest, test_audit.test_S_no_sample_drops_an_old_member):
            try:
                t()
            except AssertionError:
                caught = t.__name__
                break
    assert caught, f"the mutant {mutant!r} was not caught"


def test_the_mutants_apply():
    """Each mutant's text is in the code it mutates (else it would test nothing)."""
    for mutant, (owner, name, old, new) in MUTANTS.items():
        assert isinstance(mutated(owner, name, old, new), types.FunctionType), mutant
