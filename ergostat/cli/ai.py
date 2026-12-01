"""``ergostat ai`` (SPEC §9.1, *The provider's usage limit*): the AI hold, whether it stands and till when, and the sign-in
it was met under (its fingerprint, never the credential); ``ergostat ai resume`` lifts it now, as the owner (recorded
``ergostat.ai.resumed``), and the next AI call tests it."""

from __future__ import annotations

from .common import open_project, out_json

HOW = ("To go on with another sign-in: make a token with `claude setup-token`, set CLAUDE_CODE_OAUTH_TOKEN to it "
       "where ergostat runs (an engine that starts with another sign-in lifts the hold by itself), or run "
       "`ergostat ai resume`.")


def register(sub, common) -> None:
    ap = sub.add_parser("ai", parents=[common], help="The AI hold (the provider's usage limit): whether it stands; "
                        "resume: lift it now (the next AI call tests it)",
                        description="The AI hold (SPEC §9.1). ergostat ai [status | resume [--note WHY]]. " + HOW)
    ap.add_argument("what", nargs="?", default="status", choices=["status", "resume"])
    ap.add_argument("--note", help="resume: why (say, the sign-in you changed to)")
    ap.set_defaults(fn=cmd_ai)


def cmd_ai(args) -> int:
    from .. import aihold
    p = open_project(args)
    if args.what == "resume":
        was = aihold.resume(p.dir, p.events, by="owner",
                            why="resumed by the owner" + (f": {args.note}" if args.note else ""))
        if args.json:
            return out_json({"resumed": bool(was), **({"was": was} if was else {})})
        print(f"resumed: the AI hold (till {aihold.stamp(was['until'])}) is lifted; the next AI call tests it, and "
              f"one that meets the limit again holds it again" if was else "the AI is not held: nothing to resume")
        return 0
    h = aihold.held(p.dir)
    if args.json:
        return out_json({"held": h, "sign_in": aihold.sign_in()})
    if not h:
        print("the AI is not held")
        return 0
    print(aihold.words(h))
    if h.get("sign_in"):
        now = aihold.sign_in()
        print(f"met under the sign-in {h['sign_in']}; this shell signs in as {now or 'nothing that can be told'}")
    print(HOW)
    return 0
