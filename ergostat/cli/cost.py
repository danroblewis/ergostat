"""``ergostat cost``: what AI work costs, by line of work (SPEC §9.9, *The cost of AI work by line*;
docs/proposals/cost-feedback.md): each line's state (learning, steady, rising), its cost a turn now against its
reference, its stops and its learned cap, in words; ``--check`` runs the day's check now; ``--rebase LINE`` is the
owner's rebase (its reference learned again)."""

from __future__ import annotations

from .common import open_project, out_json


def register(sub, common) -> None:
    ap = sub.add_parser("cost", parents=[common], help="What AI work costs, by line of work: rising, stopped, capped",
                        description="Each line of AI work (a block, or one key of a resident's sessions): its cost a "
                                    "turn against its reference, whether it is rising, its stops at its cap and, with "
                                    "budget.feedback on, its learned cap. SPEC §9.9.")
    ap.add_argument("line", nargs="?", help="one block (its lines), or BLOCK/KEY")
    ap.add_argument("--check", action="store_true", help="run the day's check now (else once a day, by the engine)")
    ap.add_argument("--rebase", metavar="LINE", help="the owner's rebase of BLOCK or BLOCK/KEY: learned again")
    ap.set_defaults(fn=cmd_cost)


def cmd_cost(args) -> int:
    from ..costs import spend
    from ..show import c, table
    p = open_project(args)
    spec = p.model.spec
    if not spend.on(spec):
        print("no budget: is declared, so AI work is not measured by line (SPEC §9.9)")
        return 1
    if args.rebase:
        block, _, line = args.rebase.partition("/")
        if block not in spec.blocks:
            print(f"no block {block!r}")
            return 1
        spend.rebase(p, spec, block, line)
        print(f"rebased {spend.name_of(block, line)}: its reference is learned again from the next 28 days' costs")
        return 0
    checked = spend.check(p, spec, force=True) if args.check else []
    got = spend.items(p, spec)
    if args.line:
        block, _, line = args.line.partition("/")
        got = [i for i in got if i.fields.get("block") == block and (not line or (i.fields.get("line") or "") == line)]
    got.sort(key=lambda i: (not spend.noticed(i), {"rising": 0, "steady": 1}.get(i.state, 2), i.id))
    learning = [x for x in checked if x["state"] == "learning"
                and not any(i.fields.get("block") == x["block"] and (i.fields.get("line") or "") == x["line"]
                            for i in got)]
    if args.json:
        return out_json({"lines": [spend.json_of(i) for i in got],
                         "learning": [{"block": x["block"], "line": x["line"], "costs": x.get("n")} for x in learning]})
    if not got and not learning:
        print("no line of AI work has costs yet" + ("" if args.check else " (or the day's check has not run: --check)"))
        return 0
    rows = []
    for i in got:
        f = i.fields
        ratio = f.get("ratio")
        rows.append([spend.name_of(f.get("block") or "", f.get("line") or ""),
                     c(i.state, "warn") if spend.noticed(i) else i.state,
                     spend.usd(f.get("recent")) if f.get("recent") is not None else "–",
                     spend.usd(f.get("reference")) if f.get("reference") is not None else "–",
                     f"{ratio:.1f}×" if isinstance(ratio, (int, float)) else "–",
                     str(f.get("stops") or 0), spend.usd(f.get("cap")) if f.get("cap") else "–"])
    for x in learning:
        rows.append([spend.name_of(x["block"], x["line"]), "learning", "–", "–", "–", "–", "–"])
    print(table(["LINE", "STATE", "A TURN NOW", "REFERENCE", "×", "STOPS (7 D)", "CAP"], rows))
    for i in got:
        w = spend.words_of(i)
        print(c(w, "warn") if spend.noticed(i) else w)
    for x in learning:
        print(f"{spend.name_of(x['block'], x['line'])}: learning, {x.get('n', 0)} of {spend.LEAST} costs in 28 days")
    return 0
