"""Synthetic sessions with planted references (source b): a resident agent's turns over a made-up queue, its words
written from templates that refer to items in every way the linker must read (an id, a short id, a title, a
paraphrase written by hand for each item, a field's value, a pronoun, an ordinal, several items in one text, an item
mentioned and not acted on, and texts about no item), each text's truth the items planted in it.

The paraphrases are written here by hand, item by item, not made from the linker's synonyms (words.py), so that a
paraphrase the linker cannot read stays a miss. Deterministic: ``python3 synth.py OUT --seed N --sessions K``."""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from ergostat.resident.batch import Batch, text as batch_text  # noqa: E402

# Each domain: its kind, its verbs (the valve each item is handled by), its items (title, other fields, and two
# paraphrases a person might write for it).
DOMAINS = {
    "bugs": {
        "kind": "issue", "noun": ["report", "bug", "issue"], "verbs": ["triage", "decline", "fix"],
        "items": [
            ("Saving a draft twice loses the first version", {"by": "ana"}, ["the double-save bug", "the lost draft version"]),
            ("How do I export to PDF?", {"by": "ben"}, ["the PDF question", "the export how-to"]),
            ("The date picker shows the wrong month in December", {"by": "cleo"}, ["the December date picker bug", "the wrong-month problem"]),
            ("Saving twice loses a version", {"by": "dev"}, ["the second save report", "the other double-save one"]),
            ("Calendar view starts the week on Sunday even with Monday set", {"by": "eve"}, ["the week-start bug", "the Sunday/Monday calendar issue"]),
            ("Exported PDF cuts off the last column of tables", {"by": "fay"}, ["the PDF clipping issue", "the truncated table export"]),
            ("App crashes when pasting an image larger than 10 MB", {"by": "gus"}, ["the paste crash", "the big-image crash"]),
            ("Please add a dark theme", {"by": "hal"}, ["the dark mode request", "the theme feature request"]),
            ("Autosave overwrites my edits when two tabs are open", {"by": "ivy"}, ["the two-tab autosave bug", "the clobbered edits report"]),
            ("Search ignores accented letters", {"by": "kim"}, ["the accent search bug", "the café/cafe search issue"]),
        ]},
    "desk": {
        "kind": "ticket", "noun": ["ticket", "case", "request"], "verbs": ["reply", "resolve", "escalate"],
        "items": [
            ("Can't log in after a password reset", {"topic": "login", "customer": "ana"}, ["the password reset lockout", "Ana's login problem"]),
            ("Charged twice for the March invoice", {"topic": "billing", "customer": "ben"}, ["the double charge", "Ben's billing complaint"]),
            ("2FA code rejected on my phone", {"topic": "login", "customer": "cleo"}, ["the two-factor rejection", "Cleo's code problem"]),
            ("Where is the API rate limit documented?", {"topic": "docs", "customer": "dan"}, ["the rate-limit docs question", "the API limits one"]),
            ("Refund not received after cancelling", {"topic": "billing", "customer": "eli"}, ["the missing refund", "the cancellation refund"]),
            ("Login page loops back to itself on Safari", {"topic": "login", "customer": "fern"}, ["the Safari redirect loop", "the looping sign-in page"]),
            ("Invoice shows the wrong company address", {"topic": "billing", "customer": "gil"}, ["the address on the invoice", "the wrong-address invoice"]),
            ("Webhook docs have a broken example", {"topic": "docs", "customer": "hana"}, ["the broken webhook sample", "the webhook docs typo"]),
        ]},
    "review": {
        "kind": "change", "noun": ["change", "PR", "patch"], "verbs": ["approve", "request-changes", "comment"],
        "items": [
            ("Retry the upload when the network drops", {"author": "omar", "files": "uploader/retry.py"}, ["the upload retry patch", "Omar's retry change"]),
            ("Cache the user's settings for five minutes", {"author": "pia", "files": "settings/cache.py"}, ["the settings cache", "the five-minute caching change"]),
            ("Fix the off-by-one in pagination", {"author": "quin", "files": "api/pages.py"}, ["the pagination fix", "the off-by-one patch"]),
            ("Remove the deprecated v1 endpoints", {"author": "rae", "files": "api/v1.py"}, ["the v1 removal", "the endpoint cleanup"]),
            ("Add retries to the payment webhook", {"author": "sol", "files": "billing/webhook.py"}, ["the webhook retries", "the payment retry change"]),
            ("Bump the HTTP client to 2.3", {"author": "tess", "files": "requirements.txt"}, ["the dependency bump", "the client upgrade"]),
            ("Log the request id on every error", {"author": "uma", "files": "api/errors.py"}, ["the request-id logging", "the error logging change"]),
        ]},
    "oncall": {
        "kind": "alert", "noun": ["alert", "page", "incident"], "verbs": ["ack", "mitigate", "resolve"],
        "items": [
            ("checkout latency p99 above 2s", {"service": "checkout"}, ["the slow checkout", "checkout's tail latency"]),
            ("disk 92% full on db-3", {"service": "database"}, ["the full disk", "db-3 running out of space"]),
            ("error rate 5% on the login service", {"service": "auth"}, ["the auth errors", "the login error spike"]),
            ("queue backlog over 10k on emails", {"service": "mailer"}, ["the email backlog", "the mail queue pile-up"]),
            ("certificate expires in 3 days for api.example", {"service": "edge"}, ["the expiring cert", "the TLS renewal"]),
            ("checkout pods restarting in a loop", {"service": "checkout"}, ["the crashlooping checkout pods", "the restart loop"]),
            ("memory above 90% on search nodes", {"service": "search"}, ["search's memory pressure", "the search memory alert"]),
        ]},
    "pipeline": {
        "kind": "job", "noun": ["job", "run", "load"], "verbs": ["rerun", "skip", "backfill"],
        "items": [
            ("nightly orders load", {"table": "orders", "owner": "data-eng"}, ["the orders load", "last night's order import"]),
            ("hourly clickstream rollup", {"table": "clicks_hourly", "owner": "web"}, ["the clickstream rollup", "the hourly clicks job"]),
            ("customer dedupe", {"table": "customers", "owner": "crm"}, ["the dedupe", "the customer merge job"]),
            ("revenue dashboard refresh", {"table": "revenue_daily", "owner": "finance"}, ["finance's dashboard refresh", "the revenue refresh"]),
            ("orders backfill for March", {"table": "orders", "owner": "data-eng"}, ["the March backfill", "the orders backfill"]),
            ("inventory snapshot", {"table": "inventory", "owner": "ops"}, ["the stock snapshot", "the inventory export"]),
        ]},
}

CHATTER = ["Let me look at what's waiting.", "Nothing else needs me this turn.", "Picking up where I left off.",
           "I'll go through the queue in order.", "That's everything for now.", "Checking the state of things first.",
           "Okay, next.", "Moving on.", "Nothing new since my last turn besides these."]
INTENT = {  # {r}: the reference; {v}: the verb
    "lead": ["Let me {v} {r}.", "I'll {v} {r} now.", "Going to {v} {r}.", "{R} needs a {v}.", "Next: {r}.",
             "Now {r}: I'll {v} it.", "Starting with {r}."],
    "why": ["{R} looks real to me, so I'll {v} it.", "{R} is clear enough to {v}.", "I think {r} can be handled with a {v}.",
            "Looking at {r}, the right move is to {v}."],
}
BARE = ["Declining this one.", "Doing that now.", "I'll {v} it.", "Handling this one next.", "Same thing here, {v}.",
        "This one is straightforward."]
SIDE = ["{R} looks like the same root cause as {s}.", "{R} is a duplicate of {s}.", "Unlike {s}, {r} is not urgent.",
        "{R} reminded me of {s}, which I already handled.", "Before {s} I want {r} done."]
SUMMARY = ["Handled {list} this turn.", "Done: {list}.", "{List} are taken care of.", "Wrapped up {list}."]
THINK = ["The queue has {n} items. {R} seems most urgent; {s} can wait.", "{R} and {s} could be related. Check the titles.",
         "I should not act on {s} yet; first {r}.", "Nothing about {r} suggests it is a duplicate."]


def ref(rng, it, style, ctx) -> str:
    kind, key, title = it["kind"], it["id"].split("/", 1)[1], it["fields"]["title"]
    noun = rng.choice(ctx["noun"])
    if style == "id":
        return it["id"]
    if style == "short":
        return rng.choice([f"{kind} {key}", f"#{key}", f"{noun} #{key}", f"{kind} #{key}"])
    if style == "title":
        return rng.choice([f'"{title}"', f"the \"{title}\" {noun}", title[0].lower() + title[1:]])
    if style == "para":
        return rng.choice(it["para"])
    if style == "field":
        f = [v for k, v in it["fields"].items() if k != "title"]
        return rng.choice([f"the {noun} from {f[0]}", f"{f[0]}'s {noun}", f"the {f[0]} one"]) if f else it["para"][0]
    if style == "ord":
        pos = ctx["listed"].index(it["id"])
        return ["the first one", "the second one", "the third one", "the fourth one", "the fifth one"][pos] \
            if pos < 5 else it["id"]
    raise ValueError(style)


STYLES = ["id", "short", "title", "para", "para", "field", "ord"]


def cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s and not s.startswith(("issue/", "ticket/", "change/", "alert/", "job/")) else s


def session(rng, name: str, dom: dict, n_turns: int) -> dict:
    items = []
    for k, (title, fields, para) in enumerate(dom["items"], 1):
        items.append({"id": f"{dom['kind']}/{k}", "kind": dom["kind"], "state": "new",
                      "fields": {"title": title, **fields}, "para": para})
    rng.shuffle(items)
    by = {i["id"]: i for i in items}
    evs, labels = [], {}
    seq = [0]

    def ev(type_, data):
        seq[0] += 1
        e = {"id": f"{name}-{seq[0]}", "seq": seq[0], "time": 1000.0 + seq[0], "type": type_,
             "item": f"session/{name}", "data": data}
        evs.append(e)
        return e

    def say(text, refs, kind="text", doubt=()):
        if kind == "thinking":
            e = ev("claude.thinking", {"thinking": [{"text": text}]})
            labels[f"{e['id']}/thinking/0"] = {"items": sorted(set(refs)), "doubtful": sorted(set(doubt))}
        else:
            e = ev("claude.message", {"messages": [{"role": "assistant", "text": text}]})
            labels[f"{e['id']}/messages/0"] = {"items": sorted(set(refs)), "doubtful": sorted(set(doubt))}

    queue = list(items)
    done: list[str] = []
    for turn in range(1, n_turns + 1):
        if not queue:
            break
        take = queue[: rng.randint(1, min(4, len(queue)))]
        listed = [i["id"] for i in take]
        ctx = {"listed": listed, "noun": dom["noun"]}
        owner = None
        if rng.random() < 0.35:
            o = rng.choice(take + [by[d] for d in done[-2:]])
            style = rng.choice(["para", "field", "short", "title"])
            owner = (o, rng.choice(["Please look at {r} first, it is hurting customers.",
                                    "Can you double-check {r}? I am not sure about it.",
                                    "{R} can wait until Monday.", "What happened with {r}?"]))
            words = owner[1].replace("{r}", ref(rng, o, style, ctx)).replace("{R}", cap(ref(rng, o, style, ctx)))
            owner = (o, words)
        b = Batch(turn=turn, why="items", seq=turn,
                  messages=[{"id": f"ergostat.message/m{turn}", "by": "owner", "sent": None, "text": owner[1]}] if owner else [],
                  items=[{"id": i["id"], "state": i["state"], "fields": {k: v for k, v in i["fields"].items()},
                          "new": [], "unhandled": 0, "waiting": None, "fresh": True} for i in take])
        prompt = batch_text(b, "agent")
        e = ev("claude.message", {"messages": [{"role": "user", "text": prompt}]})
        lab = {"items": sorted(set(listed + ([owner[0]["id"], f"ergostat.message/m{turn}"] if owner else []))),
               "doubtful": []}
        labels[f"{e['id']}/messages/0"] = lab
        if owner:
            labels[f"{e['id']}/messages/0"]["owner"] = {"text": owner[1], "items": [owner[0]["id"]]}
        if rng.random() < 0.4:
            say(rng.choice(CHATTER), [])
        if rng.random() < 0.3 and len(take) >= 2:
            a, s = rng.sample(take, 2)
            t = rng.choice(THINK)
            ra = ref(rng, a, rng.choice(["id", "para", "short"]), ctx)
            rs = ref(rng, s, rng.choice(["id", "para", "short"]), ctx)
            say(t.format(n=len(take), r=ra, R=cap(ra), s=rs), [a["id"]] + ([s["id"]] if "{s}" in t else []),
                kind="thinking")
        handled = []
        for it in take:
            verb = rng.choice(dom["verbs"])
            style = rng.choice(STYLES + ["bare"])
            if style == "bare" and handled:
                t = rng.choice(BARE).format(v=verb)
                refs = [it["id"]]
            else:
                style = rng.choice(STYLES) if style == "bare" else style
                r = ref(rng, it, style, ctx)
                t = rng.choice(INTENT[rng.choice(["lead", "why"])]).format(v=verb, r=r, R=cap(r))
                refs = [it["id"]]
            if rng.random() < 0.25 and (done or len(take) > 1):
                pool = [by[d] for d in done[-3:]] + [x for x in take if x is not it]
                s = rng.choice(pool)
                rs = ref(rng, s, rng.choice(["id", "para", "short", "title"]), ctx)
                rr = ref(rng, it, rng.choice(["id", "para"]), ctx)
                t = rng.choice(SIDE).format(r=rr, R=cap(rr), s=rs) + " " + t
                refs.append(s["id"])
            if rng.random() < 0.15:
                t += " " + rng.choice(["It should not take long.", "It is a small one.", "Its fix is obvious."])
            say(t, refs)
            use = f"toolu_{name}_{seq[0]}"
            ev("claude.tool-use", {"tool_calls": [{"id": use, "name": f"mcp__actions__{verb}",
                                                   "input": {dom["kind"]: it["id"], "why": "see above"}}]})
            ev("claude.tool-result", {"tool_results": [{"tool_use_id": use, "error": False, "text": "ok"}]})
            handled.append(it)
        lines = [json.dumps({"status": {"item": i["id"], "is": "done", "says": "handled"}}) for i in handled]
        st = rng.choice(["list", "pron", "none"])
        if st == "list":
            refs_s = [ref(rng, i, rng.choice(["id", "short", "para"]), ctx) for i in handled]
            lst = refs_s[0] if len(refs_s) == 1 else ", ".join(refs_s[:-1]) + " and " + refs_s[-1]
            prose = rng.choice(SUMMARY).format(list=lst, List=cap(lst))
            refs = [i["id"] for i in handled]
        elif st == "pron":
            prose, refs = rng.choice(["All done for this turn.", "Those are handled.", "Both are done now."]), [i["id"] for i in handled]
        else:
            prose, refs = "", []
        say("\n".join([prose, *lines]).strip(), refs + [i["id"] for i in handled])
        for i in handled:
            queue.remove(i)
            done.append(i["id"])
    return {"name": name, "source": "synthetic", "items": [{k: v for k, v in i.items() if k != "para"} for i in items],
            "events": evs, "labels": labels}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--sessions", type=int, default=20)
    ap.add_argument("--hard", action="store_true", help="the hard family (round 2)")
    a = ap.parse_args()
    if a.hard:
        return main_hard(a.out, a.seed, a.sessions)
    rng = random.Random(a.seed)
    out = []
    names = sorted(DOMAINS)
    for k in range(a.sessions):
        d = names[k % len(names)]
        out.append(session(rng, f"syn{a.seed}-{k}-{d}", DOMAINS[d], rng.randint(3, 6)))
    Path(a.out).write_text(json.dumps(out, indent=0))
    n = sum(len(s["labels"]) for s in out)
    print(f"{len(out)} sessions, {n} texts")




# ---- the hard family (round 2): references the first family never made

# Per domain: words a person may use that share no word with the title (they need to know the world), by item index.
KNOWS = {
    "bugs": {7: ["the clipboard problem with huge screenshots"], 3: ["the year-end calendar glitch"],
             10: ["the diacritics problem"], 8: ["the night mode ask"], 1: ["the versioning data loss"]},
    "desk": {3: ["the authenticator trouble"], 2: ["the duplicate payment"], 6: ["the browser redirect bug"],
             4: ["the throttling docs question"]},
    "review": {6: ["the requests library upgrade"], 4: ["the API deprecation"], 7: ["the tracing change"]},
    "oncall": {5: ["the TLS renewal"], 2: ["the storage pressure on the primary"], 4: ["the outbound mail queue"]},
    "pipeline": {2: ["the web analytics aggregation"], 3: ["the CRM merge"], 6: ["the warehouse count"]},
}
STATES = ["blocked", "waiting", "new", "working"]
NEGATIVE = {  # texts that use an item's words with no item meant
    "bugs": ["Dates are always tricky to get right.", "I'll export my notes at the end.", "Searching the queue first."],
    "desk": ["Logging my progress as I go.", "No billing decisions are mine to make.", "The docs are a good place to check."],
    "review": ["Reviews go faster when the patch is small.", "I'll leave a comment when I'm sure.", "Retries are cheap here."],
    "oncall": ["Latency is fine elsewhere.", "Memory looks normal on the rest of the fleet.", "I'll check the disk dashboards."],
    "pipeline": ["Loads usually finish by six.", "The tables look fine otherwise.", "No backfill is needed elsewhere."],
}


def hard_session(rng, name: str, dom_name: str, dom: dict) -> dict:
    """A session whose texts refer to items as the first family never did: by state, across turns ("the one I
    declined earlier"), by words that share none with the title (KNOWS), and texts that use an item's words with no
    item meant."""
    items = []
    for k, (title, fields, para) in enumerate(dom["items"], 1):
        items.append({"id": f"{dom['kind']}/{k}", "kind": dom["kind"], "state": rng.choice(STATES),
                      "fields": {"title": title, **fields}, "para": para, "n": k})
    evs, labels, seq = [], {}, [0]

    def ev(type_, data):
        seq[0] += 1
        e = {"id": f"{name}-{seq[0]}", "seq": seq[0], "time": 1000.0 + seq[0], "type": type_,
             "item": f"session/{name}", "data": data}
        evs.append(e)
        return e

    def say(text, refs, doubt=()):
        e = ev("claude.message", {"messages": [{"role": "assistant", "text": text}]})
        labels[f"{e['id']}/messages/0"] = {"items": sorted(set(refs)), "doubtful": sorted(set(doubt))}

    acted_on: list[tuple[str, str]] = []           # (item, verb) of earlier turns
    for turn in range(1, rng.randint(4, 6) + 1):
        take = rng.sample(items, min(len(items), rng.randint(2, 4)))
        b = Batch(turn=turn, why="items", seq=turn,
                  items=[{"id": i["id"], "state": i["state"], "fields": dict(i["fields"]), "new": [], "unhandled": 0,
                          "waiting": None, "fresh": True} for i in take])
        e = ev("claude.message", {"messages": [{"role": "user", "text": batch_text(b, "agent")}]})
        labels[f"{e['id']}/messages/0"] = {"items": sorted(i["id"] for i in take), "doubtful": []}
        if rng.random() < 0.5:
            say(rng.choice(NEGATIVE[dom_name]), [])
        for it in take:
            verb = rng.choice(dom["verbs"])
            style = rng.choice(["state", "knows", "earlier", "plain"])
            states = [i["state"] for i in take]
            refs = [it["id"]]
            if style == "state" and states.count(it["state"]) == 1:
                t = rng.choice([f"The {it['state']} one first: I'll {verb} it.", f"Since the {it['state']} {dom['noun'][0]} "
                                f"has been sitting, I'll {verb} it now."])
            elif style == "knows" and it["n"] in KNOWS[dom_name]:
                t = f"Next, {rng.choice(KNOWS[dom_name][it['n']])}: going to {verb}."
            elif style == "earlier" and acted_on:
                prev, pverb = rng.choice(acted_on)
                t = rng.choice([f"This looks like the one I had to {pverb} earlier, so I'll {verb} it the same way.",
                                f"Same root cause as the {dom['noun'][0]} I handled last turn. I'll {verb} it."])
                refs.append(prev)
            else:
                t = f"Let me {verb} {it['para'][0]}."
            say(t, refs)
            use = f"toolu_{name}_{seq[0]}"
            ev("claude.tool-use", {"tool_calls": [{"id": use, "name": f"mcp__actions__{verb}",
                                                   "input": {dom["kind"]: it["id"]}}]})
            ev("claude.tool-result", {"tool_results": [{"tool_use_id": use, "error": False, "text": "ok"}]})
            acted_on.append((it["id"], verb))
        say("Done for this turn.", [])
    return {"name": name, "source": "synthetic-hard",
            "items": [{k: v for k, v in i.items() if k not in ("para", "n")} for i in items],
            "events": evs, "labels": labels}


def main_hard(out: str, seed: int, n: int) -> None:
    rng = random.Random(seed)
    names = sorted(DOMAINS)
    got = [hard_session(rng, f"hard{seed}-{k}-{names[k % len(names)]}", names[k % len(names)], DOMAINS[names[k % len(names)]])
           for k in range(n)]
    Path(out).write_text(json.dumps(got, indent=0))
    print(f"{len(got)} sessions, {sum(len(s['labels']) for s in got)} texts")


if __name__ == "__main__":
    main()
