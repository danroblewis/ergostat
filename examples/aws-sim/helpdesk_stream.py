#!/usr/bin/env python3
"""A simulated helpdesk: the company's customers and the support tickets they write, as a helpdesk's webhooks deliver
them. The slow stream of the one simulated world (README.md): hours to days.

What it simulates:
- **customers**: organizations (accounts) on a plan (free, team, business, enterprise) with a number of seats, and
  their people (the requesters). A few sign up, change plan or leave each simulated day. --size is how many
  organizations there are at the start.
- **tickets** in the customers' own words, made from templates of many parts (never AI): how-to questions, billing,
  account access, bugs, feature requests and the odd "is it slow for anyone else?"; and, when the world says so
  (world.jsonl: a service's error rate or latency up), tickets about what they saw: "checkout keeps timing out", "I got
  a 502 twice this morning". Bigger customers write more, in business hours, more on weekdays.
- **the support team** answering them: a few people on shifts take the new tickets, the more waiting the slower; they
  answer, ask for details, escalate to engineering, link a ticket to the world's incident (its id from world.jsonl)
  and, once the incident is resolved, tell the customer and solve it. Customers reply, chase, confirm, sometimes
  reopen; some rate the support they had. Solved tickets close four days later.

Shapes (a vendor-neutral helpdesk's webhooks; one line each, {"event": "helpdesk.webhook", "data": EVENT}):
- EVENT: {id, type, time, actor: {id, role: end-user | agent | system}, and what it is about}. "id" is the delivery's
  own (delivered twice: the same id); "time" whole seconds, UTC.
- organization.created / organization.updated: "organization" {id, name, domain, plan, seats, region, status:
  active | churned, created_at}; an update has "changes" {field: [from, to]}.
- user.created: "user" {id, name, email, organization_id, role: end-user}.
- ticket.created, ticket.updated, ticket.comment_added, ticket.sla_breached, ticket.satisfaction_rated: "ticket", the
  ticket as it is after the change: {id, subject, status: new | open | pending | solved | closed, priority: low |
  normal | high | urgent, requester_id, organization_id, assignee_id, group: Support | Billing | Engineering, tags,
  via: email | web | api, category, incident: the world's incident id or null, sla: {policy, first_reply_due,
  next_reply_due}, reopens, created_at, updated_at}; an update's "changes" {field: [from, to]}; a comment's "comment"
  {id, author_id, author_role, public, body}; a breach's "sla" {metric: first_reply_time | next_reply_time, due_at};
  a rating's "satisfaction" {score: good | bad, comment}.

- {"event": "helpdesk.views", "data": {id, type: views.counted, time, actor, views: [{id, title, count}]}}: the
  counts of the helpdesk's views every ten simulated minutes, as a collector polls them: the work escalated to
  engineering by status ("Escalated to Engineering: new | open | pending | solved") and the unsolved tickets by status
  ("Unsolved tickets: new | open | pending").

Lifecycle: new -> open -> (pending -> open)* -> solved -> closed, a solved ticket sometimes reopened (-> open).

--world FILE: the world's minutes (world.py; default .world.jsonl beside --state, or in the folder for batch). Each
line {"t": TIME, "service": NAME, "rps", "p95_ms", "error_rate", "incident": ID|null, "deploy": VERSION}; TIME is
the real time (epoch seconds, or an ISO string) the world stamped that minute with, so the two line up on a
dashboard whatever each one's --speed. Read from where the last tick stopped, never from the start again. Missing: a
quiet baseline (no outages, only the ordinary tickets).
--scenario NAME[@WHEN][,...]: this stream's own disturbances: price-change (billing questions for two days after a
price change is announced), launch (a new feature: how-to questions and requests for three days). WHEN is a
duration into the simulation (default 1d). Without it, one of them now and then at random under --seed.
--sensor STOCK.SENSOR: after each tick (live, tick, serve), the unsolved tickets as a push sensor's reading.
--expected: each ticket's truth (its status, category, cause, incident). Modes, time and delivery: sim_common.py.
"""

import heapq
import json
import math
import os
import random
import uuid
from datetime import datetime, timezone

from sim_common import HOUR, Sim, duration, exposition, iso, main

DAY = 24 * HOUR
CLOSE_AFTER = 4 * DAY                 # a solved ticket is closed this long after (unless the customer writes again)

# ---- the customers

PLANS = {   # plan: (share of new organizations, seats range, tickets an organization writes a day, before seats)
    "free": (0.45, (1, 5), 0.03),
    "team": (0.30, (5, 50), 0.10),
    "business": (0.18, (20, 300), 0.22),
    "enterprise": (0.07, (200, 5000), 0.45),
}
PLAN_ORDER = ["free", "team", "business", "enterprise"]
REGIONS = ["us", "eu", "apac"]
FIRST = ["Ana", "Ben", "Chloe", "Dev", "Elif", "Femi", "Grace", "Hiro", "Ines", "Jonas", "Kara", "Luis", "Maya",
         "Nikhil", "Olga", "Priya", "Quinn", "Rosa", "Sam", "Tomas", "Uma", "Victor", "Wen", "Yusuf", "Zoe", "Aiden",
         "Bea", "Carlos", "Dana", "Emeka", "Farah", "Gus", "Hana", "Ivan", "Jade", "Kofi", "Lena", "Mateo", "Noor"]
LAST = ["Abara", "Berg", "Castillo", "Dimitrov", "Eriksen", "Fischer", "Garcia", "Haddad", "Ito", "Jensen", "Kowalski",
        "Lindqvist", "Moreau", "Nakamura", "Okafor", "Petrov", "Quintero", "Rossi", "Sato", "Tanaka", "Ueda", "Varga",
        "Weber", "Xu", "Yilmaz", "Zhang", "Murphy", "Novak", "Silva", "Brennan"]
ORG_A = ["North", "Blue", "Bright", "Copper", "Silver", "Green", "Harbor", "Summit", "River", "Cedar", "Atlas", "Pine",
         "Granite", "Lumen", "Maple", "Orbit", "Prairie", "Quarry", "Signal", "Tidal", "Vista", "Willow", "Zephyr"]
ORG_B = ["field", "stone", "wave", "path", "light", "works", "point", "line", "bridge", "gate", "forge", "leaf",
         "spring", "crest", "yard", "mark"]
ORG_C = ["Analytics", "Logistics", "Health", "Labs", "Studio", "Retail", "Foods", "Partners", "Media", "Energy",
         "Software", "Travel", "Finance", "Robotics", "Supply", "Learning", "Group", "Clinics"]

# ---- the support team (people, on shifts: hours of the day, UTC)

AGENTS = [  # id, name, group, shift (start, end) hours UTC, weekends
    (9001, "Ruth Alvarez", "Support", (6, 14), False),
    (9002, "Marcus Lee", "Support", (6, 14), True),
    (9003, "Sofia Brandt", "Support", (14, 22), False),
    (9004, "Kenji Mori", "Support", (14, 22), True),
    (9005, "Aisha Bello", "Billing", (8, 17), False),
    (9006, "Tom Walsh", "Support", (9, 17), False),
]
ENGINEERS = [(9101, "Pat Kim"), (9102, "Lars Holm"), (9103, "Nadia Rahman")]

# ---- what the customers write about

SERVICES = {   # a world service -> (what customers call it, what they were doing, the page)
    "checkout": ("checkout", "check out", "the checkout page"),
    "cart": ("the cart", "add things to the cart", "the cart page"),
    "payments": ("payments", "take payments", "the payments page"),
    "api": ("the API", "call the API", "the API"),
    "web": ("the website", "load the site", "the site"),
    "frontend": ("the dashboard", "load the dashboard", "the dashboard"),
    "search": ("search", "search for anything", "the search results"),
    "auth": ("login", "log in", "the login page"),
    "login": ("login", "log in", "the login page"),
    "orders": ("orders", "see our orders", "the orders page"),
    "catalog": ("the catalog", "browse the catalog", "the catalog"),
    "reports": ("reports", "run reports", "the reports page"),
    "notifications": ("notifications", "get notifications", "notification settings"),
}

HOWTO = [  # (the question's short form, the topic, where the answer is)
    ("export a report to CSV", "exporting reports", "Reports > Export"),
    ("add a teammate", "inviting teammates", "Settings > Members > Invite"),
    ("set up SSO", "single sign-on", "Settings > Security > SSO"),
    ("change our notification settings", "notifications", "Settings > Notifications"),
    ("connect to the API", "the API", "Settings > API keys"),
    ("rotate an API key", "API keys", "Settings > API keys > Rotate"),
    ("set up webhooks", "webhooks", "Settings > Integrations > Webhooks"),
    ("bulk import our contacts", "importing", "Data > Import"),
    ("change the time zone for my account", "time zones", "Profile > Preferences"),
    ("archive an old project", "archiving projects", "the project's ... menu > Archive"),
    ("turn on two-factor authentication", "two-factor authentication", "Profile > Security"),
    ("restrict what a role can see", "roles and permissions", "Settings > Roles"),
    ("schedule a report to go out weekly", "scheduled reports", "Reports > Schedule"),
    ("move items between projects", "moving items", "the item's ... menu > Move"),
]
BILLING = [  # (the question, a subject)
    ("we were charged twice this month", "Charged twice?"),
    ("I need to update the card on file", "Update payment card"),
    ("can you add our VAT number to the invoices", "VAT number on invoices"),
    ("how do we downgrade our plan", "Downgrading our plan"),
    ("the invoice for last month is missing our company address", "Invoice needs our address"),
    ("why did our bill go up when we only added two seats", "Bill went up"),
    ("can we switch to annual billing", "Annual billing"),
    ("we'd like a refund for the unused seats", "Refund for unused seats"),
    ("where do I download past invoices", "Past invoices"),
]
ACCESS = [
    ("I can't log in, it says my password is wrong but I reset it twice", "Can't log in"),
    ("I got a new phone and now I'm locked out by two-factor", "Locked out after new phone"),
    ("the password reset email never arrives", "Password reset email not arriving"),
    ("our admin left the company and we need to transfer ownership", "Transfer account ownership"),
    ("a teammate's invite link says it expired", "Invite link expired"),
]
BUGS = [
    ("dates on the reports show in the wrong time zone", "Wrong time zone on reports"),
    ("search doesn't find items I created yesterday", "Search missing new items"),
    ("the CSV export has broken characters in names with accents", "CSV export garbles accents"),
    ("I get every notification twice", "Duplicate notifications"),
    ("custom fields don't save when I edit them on mobile", "Custom fields not saving on mobile"),
    ("the chart on the overview page is blank in Safari", "Overview chart blank in Safari"),
    ("sorting by date puts January after December", "Sort by date is wrong"),
]
FEATURES = ["a dark mode", "export to PDF", "custom fields on reports", "an audit log", "SAML group mapping",
            "a mobile app for Android", "keyboard shortcuts", "bulk edit", "webhooks for deleted items",
            "more than 10 dashboards", "two-way calendar sync", "per-project permissions", "an undo button"]
LAUNCHED = "the new workflows"         # what the launch scenario launches
CATEGORIES = [("howto", 0.34), ("billing", 0.18), ("access", 0.10), ("bug", 0.15), ("feature", 0.13), ("slow", 0.10)]


def pick(rng, items):
    return items[rng.randrange(len(items))]


def weighted(rng, pairs):
    x, acc = rng.random() * sum(w for _, w in pairs), 0.0
    for v, w in pairs:
        acc += w
        if x < acc:
            return v
    return pairs[-1][0]


def clock_words(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%H:%M")


def day_part(t: float) -> str:
    h = datetime.fromtimestamp(t, timezone.utc).hour
    return "this morning" if h < 12 else "this afternoon" if h < 18 else "tonight"


# ---- a customer's words: many small parts, a persona's way of putting them together

PERSONAS = ["polite", "terse", "frustrated", "technical", "rambling"]


def greeting(rng, persona):
    return {"polite": pick(rng, ["Hi team,", "Hello,", "Hi there,", "Hi support team,", "Good morning,"]),
            "terse": pick(rng, ["", "", "hi", "Hey"]),
            "frustrated": pick(rng, ["", "Hello,", "Hi,"]),
            "technical": pick(rng, ["Hi,", "Hello support,", ""]),
            "rambling": pick(rng, ["Hi!", "Hello there!", "Hi everyone,"])}[persona]


def signoff(rng, persona, name):
    first = name.split()[0]
    return {"polite": pick(rng, [f"Thanks so much,\n{first}", f"Many thanks,\n{name}", f"Best,\n{first}",
                                 f"Thank you!\n{first}"]),
            "terse": pick(rng, ["", "thx", f"- {first}", "thanks"]),
            "frustrated": pick(rng, [f"{name}", "Please fix this.", f"Regards,\n{name}", ""]),
            "technical": pick(rng, [f"Thanks,\n{first}", f"-- \n{name}", "Cheers"]),
            "rambling": pick(rng, [f"Thanks a million!!\n{first}", f"Have a great day,\n{first}",
                                   f"Cheers and thanks in advance,\n{first} :)"])}[persona]


def compose(rng, persona, name, parts):
    """A message from its parts (empty ones dropped), as this persona writes."""
    parts = [p for p in parts if p]
    if persona == "terse":
        body = " ".join(parts)
        body = body[0].lower() + body[1:] if rng.random() < 0.6 and body else body
        body = body.replace("I've", "ive").replace("I'm", "im") if rng.random() < 0.3 else body
    elif persona == "rambling":
        body = " ".join(parts[:2]) + "\n\n" + " ".join(parts[2:]) if len(parts) > 2 else " ".join(parts)
    else:
        body = "\n\n".join([" ".join(parts[:2])] + parts[2:]) if len(parts) > 2 else " ".join(parts)
    head, tail = greeting(rng, persona), signoff(rng, persona, name)
    return "\n\n".join(x for x in (head, body, tail) if x)


def outage_words(rng, persona, svc, symptom, seen_at, cal_now, plan):
    """(subject, body parts) for a customer who saw a service fail: errors, or slowness."""
    feat, action, page = SERVICES.get(svc, (svc, f"use {svc}", svc))
    code = pick(rng, ["502", "503", "500", "502", "504"])
    when = pick(rng, [day_part(seen_at), f"since about {clock_words(seen_at)} UTC",
                      f"for the last {max(5, int((cal_now - seen_at) / 60) // 5 * 5)} minutes", "today",
                      f"around {clock_words(seen_at)}"])
    if symptom == "errors":
        subject = pick(rng, [f"{feat[0].upper() + feat[1:]} throwing {code} errors", f"Getting {code}s on {feat}",
                             f"Errors when trying to {action}", f"Can't {action}", f"{feat} broken?",
                             f"URGENT: {feat} failing", f"{code} Bad Gateway", "Something went wrong error",
                             f"Is {feat} down?"])
        saw = pick(rng, [f"I got a {code} twice {when}.", f"{feat} keeps throwing a {code} {when}.",
                         f"every few tries I get 'Something went wrong' when I {action}.",
                         f"we're seeing {code}s on maybe {pick(rng, ['a fifth', 'a third', 'half', '1 in 10'])} of "
                         f"our requests {when}.",
                         f"{page} just says {code} {'Bad Gateway' if code == '502' else 'Service Unavailable'}.",
                         f"I can't {action}, it fails with an error {when}."])
    else:
        subject = pick(rng, [f"{feat[0].upper() + feat[1:]} keeps timing out", f"{feat} really slow today",
                             f"Timeouts on {feat}", f"Very slow to {action}", "Is the app slow for everyone?",
                             f"{page} won't load", "Everything is super slow"])
        secs = pick(rng, ["20", "30", "45", "over a minute of"])
        saw = pick(rng, [f"{feat} keeps timing out {when}.", f"it takes {secs} seconds to load {page}.",
                         f"spinner forever on {page} {when}.", "our API calls are timing out after 30s.",
                         f"everything is super slow {when}.", f"I tried to {action} three times and it timed out."])
    tried = pick(rng, ["", "", "I've tried clearing my cache and a different browser.", "Retrying sometimes works.",
                       "Tried from two different networks, same thing.", "My colleagues see it too.",
                       "Logging out and back in didn't help."])
    impact = pick(rng, ["", f"Our team can't {action}.", "Our customers are complaining.",
                        "We have a demo in an hour.", "This is blocking our month end close.",
                        f"We pay for the {plan} plan, this shouldn't happen." if plan in ("business", "enterprise")
                        else ""])
    ask = pick(rng, ["Is something going on?", "Can you look into this asap?", "Is there an outage?",
                     "Please advise.", "Any ETA?", "Is it just us?"])
    if persona == "technical":
        tried = f"Request id req_{rng.getrandbits(48):012x}, {code if symptom == 'errors' else 'timeout'} at " \
                f"{clock_words(seen_at)} UTC. " + tried
    if persona == "frustrated":
        ask = ask.upper() if rng.random() < 0.3 else ask + " This is the second time this month."
    saw = saw[0].upper() + saw[1:]
    return subject, [saw, tried, impact, ask]


def ordinary_words(rng, persona, cat, scenario):
    """(subject, body parts, the topic) for a ticket that has nothing to do with an outage."""
    if cat == "howto":
        if scenario == "launch" and rng.random() < 0.6:
            q, topic, _ = (f"use {LAUNCHED}", LAUNCHED, "")
        else:
            q, topic, _ = pick(rng, HOWTO)
        subject = pick(rng, [f"How do I {q}?", f"Question about {topic}", f"Help with {topic}",
                             f"{topic[0].upper() + topic[1:]} - can't figure it out", f"How to {q}"])
        parts = [pick(rng, [f"How do I {q}?", f"I'm trying to {q} and can't find where.",
                            f"Could you tell me how to {q}?", f"is there a way to {q}?"]),
                 pick(rng, ["", "I looked in the help center but didn't find it.", "Sorry if this is obvious!",
                            "I'm new here, just took over from a colleague.", "The docs seem out of date."])]
        return subject, parts, topic
    if cat == "billing":
        if scenario == "price-change" and rng.random() < 0.7:
            q, subject = pick(rng, [("we got the email about the new prices, what does it mean for our plan",
                                     "New pricing"),
                                    ("will our price go up at renewal with the new pricing", "Price increase?"),
                                    ("can we lock in the old price if we switch to annual", "Old price, annual?")])
        else:
            q, subject = pick(rng, BILLING)
        parts = [q[0].upper() + q[1:] + pick(rng, ["?", ".", "?"]),
                 pick(rng, ["", "Our finance team is asking.", "Please let me know.", "This is a bit urgent."])]
        return subject, parts, "billing"
    if cat == "access":
        q, subject = pick(rng, ACCESS)
        return subject, [q[0].upper() + q[1:] + ".", pick(rng, ["Can you help?", "Please help, I need it today.",
                                                                 "", "What should I do?"])], "access"
    if cat == "bug":
        q, subject = pick(rng, BUGS)
        return subject, [pick(rng, ["I think I found a bug:", "Not sure if this is a bug but", "Bug report:"])
                         + " " + q + ".", pick(rng, ["It started last week.", "Steps: just open it and look.",
                                                     "Screenshot attached.", ""])], "bug"
    if cat == "feature":
        f = f"more options in {LAUNCHED}" if scenario == "launch" and rng.random() < 0.5 else pick(rng, FEATURES)
        subject = pick(rng, [f"Feature request: {f}", f"Would love {f}", f"Any plans for {f}?", f"Suggestion - {f}"])
        return subject, [pick(rng, [f"It would be great to have {f}.", f"Are there any plans for {f}?",
                                    f"We'd really use {f}."]),
                         pick(rng, ["", "Our whole team has been asking.", "Other tools we use have it.",
                                    "Happy to talk to your product team about it."])], "feature"
    # slow: a customer who thinks something is down when nothing is (their network, a big report)
    return (pick(rng, ["Is the app slow for anyone else?", "Slow today?", "Loading very slowly"]),
            [pick(rng, ["Everything seems slow for me right now.", "Pages are taking ages to load.",
                        "The dashboard is very slow."]),
             pick(rng, ["Is there an issue?", "Anything on your side?", ""])], "performance")


# ---- the team's replies (macros, filled in)

def agent_reply(rng, kind, first, agent, **k):
    me = agent.split()[0]
    hi = pick(rng, [f"Hi {first},", f"Hello {first},", f"Hi {first}, thanks for reaching out."])
    body = {
        "aware": pick(rng, [f"Sorry for the trouble. We're aware of elevated {k['symptom']} on {k['feat']} and our "
                            f"engineers are working on it now ({k['incident']}). I've linked your ticket to the "
                            f"incident, so you'll hear from us as soon as it's fixed.",
                            f"Thanks for letting us know. This is a known issue with {k['feat']} that our engineering "
                            f"team is actively working on (incident {k['incident']}). I'll update you here when it's "
                            f"resolved."]),
        "details": pick(rng, ["Sorry about that. Could you send the time it happened (with your time zone), the page "
                              "or endpoint, and a request id if you have one? A screenshot helps too.",
                              "I'm sorry you ran into this. Can you tell me roughly when it happened, and whether "
                              "it's every time or only sometimes?"]),
        "escalated": pick(rng, ["Thanks for the details. I've passed this to our engineering team and will update "
                                "you as soon as I hear back.",
                                "Thank you. I've escalated this to engineering with everything you sent."]),
        "still": pick(rng, ["Still being worked on, sorry. We'll update you as soon as we know more.",
                            "Our engineers are still on it. I'll let you know the moment it's fixed."]),
        "fixed": pick(rng, [f"Good news: the fix for {k['feat']} went out at {k['at']} UTC and things look healthy on "
                            f"our side. Could you confirm it's working for you now?",
                            f"The issue with {k['feat']} has been resolved (incident {k['incident']}). Sorry again "
                            f"for the disruption. Let us know if you still see any problems."]),
        "unrepro": pick(rng, ["Our engineers looked into this and couldn't find errors on our side for your account "
                              "at that time. It may have been a network issue between you and us. If it happens "
                              "again, please send a request id and we'll dig in.",
                              "We checked our logs around that time and everything looked normal. I'll close this "
                              "for now, but just reply if you see it again."]),
        "howto": f"You can do that from {k.get('where') or 'Settings'}. There's a step-by-step guide here: "
                 f"https://help.example.com/articles/{k.get('slug', 'getting-started')}. Let me know if that helps!",
        "billing": pick(rng, ["I've taken a look at your account and sorted this out. You'll see the change on your "
                              "next invoice.", "Thanks for asking. I've updated your billing details as requested; "
                              "a corrected invoice is on its way by email."]),
        "access": pick(rng, ["I've reset that for you. Please try again now, and check your spam folder for the "
                             "email.", "For security, I've sent a verification link to the account owner. Once "
                             "they confirm, you'll be back in."]),
        "feature": pick(rng, ["Thanks for the suggestion! I've logged it with our product team. I can't promise a "
                              "date, but requests like yours shape what we build next.",
                              "Great idea, and you're not the first to ask. I've added your vote to the request."]),
        "bug": pick(rng, ["Thanks for the report, I can reproduce it. I've filed it with engineering.",
                          "Thanks! I've passed this to our engineers to look at."]),
        "bugfix": pick(rng, ["Our engineers shipped a fix for this today. Thanks for your patience!",
                             "This should be fixed now. Thanks for reporting it."]),
        "slow": pick(rng, ["I've checked our status and response times and everything looks normal right now. Are you "
                           "on a VPN or a corporate proxy? That's often the cause.",
                           "Nothing unusual on our side at the moment. Could you try another network?"]),
        "more": pick(rng, ["Good question! Yes, it works the same way for sub-accounts: each one has its own "
                           "settings under Settings > Advanced.",
                           "It depends on your plan, so I've checked yours: you have it, under Settings > Advanced. "
                           "If you don't see it, an admin on your account may need to turn it on.",
                           "Sorry, I should have been clearer: it's in the menu at the top right, under your name."]),
        "followup": pick(rng, ["Just checking in: did that answer your question?",
                               "Following up on this one. Is there anything else I can help with?"]),
    }[kind]
    return f"{hi}\n\n{body}\n\n{pick(rng, ['Best', 'Thanks', 'Kind regards', 'Cheers'])},\n{me}"


def customer_reply(rng, kind, persona, name, **k):
    first = name.split()[0]
    k = {"at": "", "page": "", **k}
    text = {
        "thanks": pick(rng, ["Thanks, that worked!", "Perfect, thank you.", "Got it, thanks!", "that did it, thx",
                             "Great, all sorted. Thanks for the quick help."]),
        "more": pick(rng, ["Thanks. One more question: does that also work for our sub-accounts?",
                           "Hmm, I don't see that option. Is it only on some plans?",
                           "OK but where exactly? I can't find it."]),
        "details": pick(rng, [f"It was around {k['at']} UTC, on {k['page']}. It happens maybe every third try.",
                              f"Request id req_{rng.getrandbits(48):012x}, at {k['at']} UTC. Chrome on a Mac.",
                              f"Around {k['at']}. Every time, for me and two colleagues."]),
        "chase": pick(rng, ["Any update on this?", "Any update??", "Hello? This is still broken for us.",
                            "We're still blocked. When will this be fixed?", "Still seeing it. ETA?"]),
        "confirm": pick(rng, ["Yes, working again. Thanks.", "Confirmed, all good now.", "Looks fixed, thank you!",
                              "works now"]),
        "reopen": pick(rng, ["Sorry, it's happening again.", "Still seeing errors on our side.",
                             "This isn't fixed for us, we got another error just now.",
                             "Reopening: the same problem came back this morning."]),
        "vpn": pick(rng, ["Oh, you're right, it was our VPN. Sorry!", "It's fine now, must have been our wifi.",
                          "Yes I was on the VPN. Works without it."]),
    }[kind]
    if persona == "terse":
        return text.lower().rstrip("!")
    if persona == "frustrated" and kind in ("chase", "reopen"):
        return text + " This is really affecting our business."
    return f"{text}\n\n{first}" if persona in ("polite", "rambling") else text


# ---- the stream

def when_of(x) -> float | None:
    """A world line's time, as epoch seconds: a number, or an ISO string."""
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str):
        try:
            return datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


class Helpdesk(Sim):
    source = "helpdesk"
    name = "helpdesk"
    size = 120                       # organizations at the start
    speed = 48                       # two simulated days an hour
    backfill = "3.5h"                # one simulated week, at 48

    # ---- envelope and delivery
    def line(self, e):
        return {"event": "helpdesk.views" if e["type"] == "views.counted" else "helpdesk.webhook", "data": e}

    def event(self, rng, out, t, kind, actor=None, role="system", **about):
        at = self.real(t)
        e = {"id": str(uuid.UUID(int=rng.getrandbits(128), version=4)), "type": kind, "time": iso(at),
             "actor": {"id": actor, "role": role}, **about}
        out.append((at, e))

    def deliver(self, events, by):
        """A webhook arrives 0-5 s after its time, about 1% 1-10 min after; about 1% are delivered a second time
        (the same id) up to 5 minutes later. What is not due yet is held over."""
        rng = random.Random(f"helpdesk:{self.seed}:deliver:{self.ticks}")
        for at, e in events:
            lag = rng.uniform(60, 600) if rng.random() < 0.01 else rng.uniform(0, 5)
            self.held.append([at + lag, e])
            if rng.random() < 0.01:
                self.held.append([at + lag + rng.uniform(1, 300), e])
        self.held.sort(key=lambda x: x[0])
        n = next((i for i, x in enumerate(self.held) if x[0] > by), len(self.held))
        due, self.held = [e for _, e in self.held[:n]], self.held[n:]
        return due

    # ---- the calendar the customers live in: simulated seconds from the first start
    def cal(self, t):
        return self.extra["epoch"] + t

    def staffed(self, t):
        """The support people on shift at simulated time t."""
        d = datetime.fromtimestamp(self.cal(t), timezone.utc)
        weekend = d.weekday() >= 5
        return [a for a in AGENTS if a[3][0] <= d.hour < a[3][1] and (a[4] or not weekend)]

    def next_staffed(self, t):
        """The first simulated time at or after t when someone is on shift (to the minute)."""
        for i in range(0, 4 * 24 * 60, 15):
            if self.staffed(t + i * 60):
                return t + i * 60
        return t

    # ---- customers
    def new_org(self, rng, out, t, created=None):
        x = self.extra
        plan = weighted(rng, [(p, v[0]) for p, v in PLANS.items()])
        lo, hi = PLANS[plan][1]
        seats = int(math.exp(rng.uniform(math.log(lo), math.log(hi))))
        while True:
            name = f"{pick(rng, ORG_A)}{pick(rng, ORG_B)} {pick(rng, ORG_C)}"
            if name not in self.used:
                self.used.add(name)
                break
        x["org_n"] += 1
        oid = x["org_n"]
        dom = name.split()[0].lower() + ".example"
        org = {"id": oid, "name": name, "domain": dom, "plan": plan, "seats": seats, "region": pick(rng, REGIONS),
               "status": "active", "created_at": iso(self.real(t) if created is None else created), "users": [],
               "persona": pick(rng, PERSONAS)}
        x["orgs"][str(oid)] = org
        self.event(rng, out, t, "organization.created", organization=self.org_view(org))
        for _ in range(1 + min(6, int(math.log2(seats + 1) // 2))):
            self.new_user(rng, out, t, org)

    def org_view(self, org):
        return {k: org[k] for k in ("id", "name", "domain", "plan", "seats", "region", "status", "created_at")}

    def new_user(self, rng, out, t, org):
        x = self.extra
        taken = {self.extra["users"][str(u)]["name"] for u in org["users"]}
        for _ in range(10):
            name = f"{pick(rng, FIRST)} {pick(rng, LAST)}"
            if name not in taken:
                break
        x["user_n"] += 1
        uid = x["user_n"]
        x["users"][str(uid)] = {"id": uid, "name": name, "org": org["id"],
                                "persona": org["persona"] if rng.random() < 0.6 else pick(rng, PERSONAS)}
        org["users"].append(uid)
        email = f"{name.split()[0].lower()}.{name.split()[1].lower()}{uid % 97}@{org['domain']}"
        self.event(rng, out, t, "user.created",
                   user={"id": uid, "name": name, "email": email, "organization_id": org["id"], "role": "end-user"})

    def org_changes(self, rng, out, t):
        """Each simulated minute: now and then a sign-up, a plan change, a new person, an organization leaving."""
        x, per_min = self.extra, 1 / (24 * 60)
        active = [o for o in x["orgs"].values() if o["status"] == "active"]
        if rng.random() < 2.0 * per_min:
            self.new_org(rng, out, t + rng.uniform(0, 60))
        if active and rng.random() < 1.0 * per_min:
            self.new_user(rng, out, t + rng.uniform(0, 60), pick(rng, active))
        if active and rng.random() < 0.8 * per_min:
            o = pick(rng, active)
            i = PLAN_ORDER.index(o["plan"])
            r = rng.random()
            if r < 0.55 and i < 3:
                ch = {"plan": [o["plan"], PLAN_ORDER[i + 1]]}
            elif r < 0.75 and i > 0:
                ch = {"plan": [o["plan"], PLAN_ORDER[i - 1]]}
            elif r < 0.9:
                new = max(1, int(o["seats"] * rng.uniform(0.7, 1.5)))
                ch = {"seats": [o["seats"], new]} if new != o["seats"] else {}
            else:
                ch = {"status": ["active", "churned"]}
            for k, (_, v) in ch.items():
                o[k] = v
            if ch:
                self.event(rng, out, t + rng.uniform(0, 60), "organization.updated", organization=self.org_view(o),
                           changes=ch)

    def weight(self, o):
        """How much an organization writes in, relative: its plan's rate times its seats' size."""
        return PLANS[o["plan"]][2] * (1 + math.log10(o["seats"]))

    def requester(self, rng, by_weight=True):
        active = [o for o in self.extra["orgs"].values() if o["status"] == "active" and o["users"]]
        if not active:
            return None, None
        o = weighted(rng, [(o, self.weight(o)) for o in active]) if by_weight else pick(rng, active)
        return o, self.extra["users"][str(pick(rng, o["users"]))]

    # ---- the world
    def world_path(self):
        a = getattr(self, "_args", None)
        if getattr(a, "world", None):
            return a.world
        st = getattr(a, "state", None)
        return os.path.join(os.path.dirname(os.path.abspath(st)) if st else ".", ".world.jsonl")

    def read_world(self):
        """The world's new lines since the last tick (from the offset kept in the state), into the buffer."""
        x, path = self.extra, self.world_path()
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        if size < x["world_pos"]:
            x["world_pos"] = 0                        # a new world file: from its start
        with open(path, "rb") as fh:
            fh.seek(x["world_pos"])
            data = fh.read()
        end = data.rfind(b"\n") + 1                   # only whole lines
        x["world_pos"] += end
        for raw in data[:end].splitlines():
            try:
                w = json.loads(raw)
            except ValueError:
                continue
            at = when_of(w.get("t", w.get("time")))
            if at is None or not isinstance(w, dict) or not w.get("service"):
                continue
            x["wbuf"].append([at, w["service"], float(w.get("error_rate") or 0), float(w.get("p95_ms") or 0),
                              w.get("incident")])
        x["wbuf"].sort(key=lambda r: r[0])

    def world_minute(self, rng, t0):
        """The world's minutes up to the end of this one: incidents opened and resolved, and the customers who saw
        errors or slowness, their tickets due a few minutes later."""
        x, end = self.extra, self.real(t0 + 60)
        n = 0
        while n < len(x["wbuf"]) and x["wbuf"][n][0] < end:
            n += 1
        rows, x["wbuf"] = x["wbuf"][:n], x["wbuf"][n:]
        for at, svc, err, p95, inc in rows:
            cur = x["svc_inc"].get(svc)               # an incident on a service: kept as INC@SERVICE
            if cur and cur != f"{inc}@{svc}":         # resolved there (or replaced by another)
                x["incidents"][cur]["resolved"] = at
                x["svc_inc"][svc] = None
                self.incident_resolved(rng, t0, cur)
            if inc and f"{inc}@{svc}" not in x["incidents"]:
                x["incidents"][f"{inc}@{svc}"] = {"id": inc, "service": svc, "opened": at, "resolved": None}
            if inc:
                x["svc_inc"][svc] = f"{inc}@{svc}"
            if at < self.real(t0) - 600:              # long before this stream's present (a world's history, or a
                continue                              # stop): its incidents known, no one writes in about it now
            excess, slow = max(0.0, err - 0.01), max(0.0, p95 - 1000.0) / 1000.0
            lam = 4.0 * excess + 0.12 * min(slow, 5.0)
            k = self.poisson(rng, lam)
            for _ in range(k):
                when = max(t0, self.sim(at)) + rng.expovariate(1 / 600)      # they notice, then write: ~10 min
                symptom = "errors" if excess * 4.0 >= 0.12 * min(slow, 5.0) else "slow"
                heapq.heappush(x["arrivals"], [when, "outage", svc, symptom, at])

    @staticmethod
    def poisson(rng, lam):
        if lam <= 0:
            return 0
        k, p, L = 0, 1.0, math.exp(-min(lam, 30))
        while True:
            p *= rng.random()
            if p <= L:
                return k
            k += 1

    def incident_for(self, svc, seen_at, upto_real):
        """The world's incident on this service that covers what the customer saw (known by upto_real), or None:
        its key, INC@SERVICE."""
        best = None
        for iid, i in self.extra["incidents"].items():
            if i["service"] != svc or i["opened"] > upto_real:
                continue
            if i["opened"] - 2 * HOUR <= seen_at and (i["resolved"] is None or i["resolved"] + 1800 >= seen_at):
                best = iid
        return best

    def incident_resolved(self, rng, t0, iid):
        """Every unsolved ticket linked to it, or about its service and seen while it was open: the fix is told."""
        inc = self.extra["incidents"][iid]
        for r in self.res.values():
            if r["status"] in ("solved", "closed") or r["cause"] != "outage" or r["service"] != inc["service"]:
                continue
            if r["incident"] == inc["id"] or (r["incident"] is None and inc["opened"] - 2 * HOUR <= r["seen_at"]
                                        <= inc["resolved"] + 1800):
                r["fix"] = iid
                r["step"], r["next"] = "fixed", t0 + rng.uniform(5, 45) * 60

    # ---- the scenarios of this stream
    def scenario_now(self, t):
        for name, start, end in self.extra["scenarios"]:
            if start <= t < end:
                return name
        return None

    def plan_scenarios(self, rng, t0):
        """With no --scenario: now and then (about one in twelve simulated days) a price change or a launch."""
        if self.extra["fixed_scenarios"] or self.scenario_now(t0):
            return
        if rng.random() < 1 / (12 * 24 * 60):
            name = pick(rng, ["price-change", "launch"])
            self.extra["scenarios"].append([name, t0, t0 + (2 if name == "price-change" else 3) * DAY])

    # ---- tickets
    def baseline_rate(self, t):
        """Ordinary tickets a simulated minute: the organizations' rates, in business hours and on weekdays."""
        d = datetime.fromtimestamp(self.cal(t), timezone.utc)
        h = d.hour + d.minute / 60
        diurnal = 0.25 + 1.5 * math.exp(-((h - 14.5) / 4.5) ** 2)      # the busy middle of the (UTC) day
        week = 0.35 if d.weekday() >= 5 else 1.0
        total = self.extra["rate_cache"]
        s = self.scenario_now(t)
        boost = 1.6 if s == "price-change" else 1.5 if s == "launch" else 1.0
        return total * diurnal * week * boost / (24 * 60)

    def snapshot(self, r):
        return {"id": r["id"], "subject": r["subject"], "status": r["status"], "priority": r["priority"],
                "requester_id": r["requester"], "organization_id": r["org"], "assignee_id": r["assignee"],
                "group": r["group"], "tags": list(r["tags"]), "via": r["via"], "category": r["category"],
                "incident": r["incident"],
                "sla": {"policy": r["policy"], "first_reply_due": r["frd"], "next_reply_due": r["nrd"]},
                "reopens": r["reopens"], "created_at": r["created_at"], "updated_at": r["updated_at"]}

    def tev(self, rng, out, t, r, kind, actor=None, role="system", **more):
        """A ticket's event, at least a real second after its last (they are stamped to the second, and delivered
        a few seconds late: so their order stays in their times)."""
        t = max(t, r.get("_at", -1e18) + self.anchor[2])
        r["_at"] = t
        r["updated_at"] = iso(self.real(t))
        self.event(rng, out, t, kind, actor, role, ticket=self.snapshot(r), **more)

    def change(self, rng, out, t, r, actor, role="agent", **fields):
        ch = {}
        for k, v in fields.items():
            if r[k] != v:
                ch[k] = [r[k], v]
                r[k] = v
        if fields.get("status") in ("pending", "solved", "closed"):
            r["sla_timer"] = None                       # nothing owed the customer while it waits on them
        if ch:
            self.tev(rng, out, t, r, "ticket.updated", actor, role, changes=ch)

    def comment(self, rng, out, t, r, author, role, body, public=True):
        self.extra["comment_n"] += 1
        self.tev(rng, out, t, r, "ticket.comment_added", author, role,
                 comment={"id": self.extra["comment_n"], "author_id": author, "author_role": role,
                          "public": public, "body": body})

    def sla_hours(self, r, metric):
        base = {"urgent": 1, "high": 4, "normal": 8, "low": 24}[r["priority"]]
        return base / 2 if r["policy"] == "premium" else base if metric == "first_reply_time" else base * 1.5

    def set_sla(self, t, r, metric):
        r["sla_timer"] = [metric, t + self.sla_hours(r, metric) * HOUR]
        if metric == "first_reply_time":
            r["frd"] = iso(self.real(r["sla_timer"][1]))
        else:
            r["nrd"] = iso(self.real(r["sla_timer"][1]))

    def create(self, rng, out, t, cause, svc=None, symptom=None, seen_at=None):
        org, user = self.requester(rng)
        if org is None:
            return
        persona = user["persona"]
        scen = self.scenario_now(t)
        if cause == "outage":
            subject, parts = outage_words(rng, persona, svc, symptom, self.cal(self.sim(seen_at)),
                                          self.cal(t), org["plan"])
            cat, topic = "outage", svc
            prio = "urgent" if org["plan"] == "enterprise" and rng.random() < 0.6 else \
                "high" if org["plan"] in ("business", "enterprise") or rng.random() < 0.3 else "normal"
        else:
            cat = weighted(rng, CATEGORIES)
            if scen == "price-change" and rng.random() < 0.5:
                cat = "billing"
            if scen == "launch" and rng.random() < 0.4:
                cat = pick(rng, ["howto", "feature"])
            subject, parts, topic = ordinary_words(rng, persona, cat, scen)
            prio = "high" if cat == "access" and rng.random() < 0.4 else "low" if cat == "feature" else "normal"
        self.extra["ticket_n"] += 1
        tid = self.extra["ticket_n"]
        body = compose(rng, persona, user["name"], parts)
        tags = [cat] + ([org["plan"]] if org["plan"] in ("business", "enterprise") else []) + \
            (["price_change"] if scen == "price-change" and cat == "billing" else []) + \
            (["launch"] if scen == "launch" and cat in ("howto", "feature") else [])
        r = {"id": tid, "subject": subject, "status": "new", "priority": prio, "requester": user["id"],
             "org": org["id"], "assignee": None, "group": "Billing" if cat == "billing" else "Support",
             "tags": tags, "via": "api" if persona == "technical" and rng.random() < 0.3 else
             pick(rng, ["email", "email", "web"]), "category": cat, "incident": None,
             "policy": "premium" if org["plan"] in ("business", "enterprise") else "standard", "frd": None,
             "nrd": None, "reopens": 0, "created_at": iso(self.real(t)), "updated_at": None,
             "cause": cause, "service": svc, "symptom": symptom, "seen_at": seen_at, "topic": topic,
             "persona": persona, "name": user["name"], "sla_timer": None, "breaches": [], "fix": None,
             "rounds": 0, "chases": 0, "step": "triage", "next": None}
        self.set_sla(t, r, "first_reply_time")
        self.res[str(tid)] = r
        self.tev(rng, out, t, r, "ticket.created", user["id"], "end-user",
                 comment={"id": self.comment_id(), "author_id": user["id"], "author_role": "end-user",
                          "public": True, "body": body})
        r["next"] = self.agent_time(rng, t, r)

    def comment_id(self):
        self.extra["comment_n"] += 1
        return self.extra["comment_n"]

    def agent_time(self, rng, t, r):
        """When someone on the team next picks this ticket up: the more new tickets waiting, the later; urgent
        first; outside the shifts, after the next one starts."""
        start = self.next_staffed(t)
        on = max(1, len(self.staffed(start)))
        waiting = sum(1 for x in self.res.values() if x["status"] == "new")
        mean = 25 * 60 * (1 + waiting / (on * 6))
        mean *= {"urgent": 0.25, "high": 0.5, "normal": 1.0, "low": 1.5}[r["priority"]]
        return start + rng.expovariate(1 / mean)

    def owner(self, rng, t, r):
        if r["assignee"]:
            return r["assignee"]
        on = [a for a in self.staffed(t) if a[2] == r["group"]] or self.staffed(t) or AGENTS
        return pick(rng, on)[0]

    def agent_name(self, aid):
        return next((a[1] for a in AGENTS if a[0] == aid), None) or next(n for i, n in ENGINEERS if i == aid)

    def reply(self, rng, out, t, r, aid, kind, status, **k):
        """A public reply from the team: the SLA timer it meets is stopped; then the status."""
        first = r["name"].split()[0]
        feat = SERVICES.get(r["service"] or "", (r["service"] or "it",))[0]
        sym = {"errors": "errors", "slow": "latency"}.get(r["symptom"], "errors")
        self.comment(rng, out, t, r, aid, "agent",
                     agent_reply(rng, kind, first, self.agent_name(aid), feat=feat, symptom=sym,
                                 incident=r["incident"] or (r["fix"] or "").split("@")[0], at=self.fixed_at(r, t), **k))
        r["sla_timer"] = None
        if status != r["status"]:
            self.change(rng, out, t, r, aid, status=status)
        if status == "solved":
            r["solved_at"] = t

    def fixed_at(self, r, t):
        """When the fix went out (the incident's resolution, on the customers' clock), in words."""
        inc = self.extra["incidents"].get(r["fix"] or f"{r['incident']}@{r['service']}")
        return clock_words(self.cal(self.sim(inc["resolved"])) if inc and inc["resolved"] else self.cal(t) - 600)

    def customer(self, rng, out, t, r, kind, **k):
        body = customer_reply(rng, kind, r["persona"], r["name"], **k)
        self.comment(rng, out, t, r, r["requester"], "end-user", body)
        if r["status"] == "solved":
            r["reopens"] += 1
        if r["status"] in ("pending", "solved"):
            self.change(rng, out, t, r, r["requester"], "end-user", status="open")
        if r["sla_timer"] is None:
            self.set_sla(t, r, "next_reply_time")

    def step(self, rng, out, r):
        """The ticket's step due at r["next"]: the team's, or the customer's."""
        t, s = r["next"], r["step"]
        upto = self.real(t)
        cat = r["category"]
        if s == "triage":                                   # first pick-up: assign, prioritise, answer
            aid = self.owner(rng, t, r)
            self.change(rng, out, t, r, aid, assignee=aid)
            if cat == "outage":
                if not self.link(rng, out, t, r, aid):
                    self.reply(rng, out, t, r, aid, "details", "pending")
                    r["step"], r["next"] = "details", t + rng.expovariate(1 / (40 * 60))
            elif cat == "slow":
                self.reply(rng, out, t, r, aid, "slow", "pending")
                r["step"], r["next"] = "vpn", t + rng.expovariate(1 / (2 * HOUR))
            elif cat == "bug":
                self.reply(rng, out, t, r, aid, "bug", "open")
                if rng.random() < 0.5:
                    self.escalate(rng, out, t, r, aid)
                    r["step"], r["next"] = "bugfix", t + rng.uniform(1, 4) * DAY
                else:
                    r["step"], r["next"] = "bugfix", t + rng.uniform(4, 30) * HOUR
            elif cat == "feature":
                self.reply(rng, out, t, r, aid, "feature", "solved")
                self.after_solved(rng, t, r)
            else:
                where = slug = None
                if cat == "howto":
                    hit = next((h for h in HOWTO if h[1] == r["topic"]), None)
                    where = hit[2] if hit else "Workflows > New"
                    slug = r["topic"].replace(" ", "-")
                self.reply(rng, out, t, r, aid, cat, "pending", where=where, slug=slug)
                r["step"], r["next"] = "answer", t + rng.expovariate(1 / (3 * HOUR))
        elif s == "answer":                                 # the customer, on an answer to a question
            x = rng.random()
            if x < 0.6:
                self.customer(rng, out, t, r, "thanks")
                r["step"], r["next"] = "solve", self.agent_time(rng, t, r)
            elif x < 0.8 and r["rounds"] < 2:
                r["rounds"] += 1
                self.customer(rng, out, t, r, "more")
                r["step"], r["next"] = "again", self.agent_time(rng, t, r)
            else:                                           # no reply: a nudge, then solved on its own
                r["step"], r["next"] = "nudge", t + rng.uniform(20, 30) * HOUR
        elif s == "again":
            aid = self.owner(rng, t, r)
            self.reply(rng, out, t, r, aid, "more", "pending")
            r["step"], r["next"] = "answer", t + rng.expovariate(1 / (3 * HOUR))
        elif s == "nudge":
            aid = self.owner(rng, t, r)
            self.reply(rng, out, t, r, aid, "followup", "pending")
            r["step"], r["next"] = "auto-solve", t + 2 * DAY
        elif s == "auto-solve":
            self.change(rng, out, t, r, None, "system", status="solved")
            r["solved_at"] = t
            self.after_solved(rng, t, r, quiet=True)
        elif s == "solve":
            aid = self.owner(rng, t, r)
            self.change(rng, out, t, r, aid, status="solved")
            r["solved_at"] = t
            self.after_solved(rng, t, r)
        elif s == "vpn":
            if rng.random() < 0.7:
                self.customer(rng, out, t, r, "vpn")
                r["step"], r["next"] = "solve", self.agent_time(rng, t, r)
            else:
                r["step"], r["next"] = "auto-solve", t + 2 * DAY
        elif s == "details":                                # the customer sends what they saw
            self.customer(rng, out, t, r, "details", at=clock_words(self.cal(self.sim(r["seen_at"]))),
                          page=SERVICES.get(r["service"], (0, 0, r["service"]))[2])
            r["step"], r["next"] = "escalate", self.agent_time(rng, t, r)
        elif s == "escalate":
            aid = self.owner(rng, t, r)
            if not self.link(rng, out, t, r, aid):
                self.reply(rng, out, t, r, aid, "escalated", "open")
                self.escalate(rng, out, t, r, aid)
                r["step"], r["next"] = "unrepro", t + rng.uniform(1, 2) * DAY
        elif s == "chase":                                  # still broken: the customer chases, the team answers
            if r["chases"] < 3:
                r["chases"] += 1
                self.customer(rng, out, t, r, "chase")
                r["step"], r["next"] = "still", self.agent_time(rng, t, r)
            else:
                r["step"], r["next"] = "unrepro", t + DAY
        elif s == "still":
            self.reply(rng, out, t, r, self.owner(rng, t, r), "still", "open")
            r["step"], r["next"] = "chase", t + rng.uniform(6, 18) * HOUR
        elif s == "unrepro":
            eng = r["assignee"] if r["group"] == "Engineering" else self.owner(rng, t, r)
            self.reply(rng, out, t, r, eng, "unrepro", "solved")
            self.after_solved(rng, t, r)
        elif s == "fixed":                                  # the world's incident resolved: tell them
            aid = self.owner(rng, t, r)
            if r["incident"] is None:
                iid = self.extra["incidents"][r["fix"]]["id"]
                self.change(rng, out, t, r, aid, incident=iid, tags=r["tags"] + [f"incident_{iid}"])
            if rng.random() < 0.6:
                self.reply(rng, out, t, r, aid, "fixed", "solved")
                self.after_solved(rng, t, r, reopen=0.08)
            else:
                self.reply(rng, out, t, r, aid, "fixed", "pending")
                r["step"], r["next"] = "confirm", t + rng.expovariate(1 / (2 * HOUR))
        elif s == "confirm":
            if rng.random() < 0.85:
                self.customer(rng, out, t, r, "confirm")
                r["step"], r["next"] = "solve", self.agent_time(rng, t, r)
            else:
                r["step"], r["next"] = "auto-solve", t + 2 * DAY
        elif s == "bugfix":
            eng = r["assignee"] if r["group"] == "Engineering" else self.owner(rng, t, r)
            self.reply(rng, out, t, r, eng, "bugfix", "solved")
            self.after_solved(rng, t, r)
        elif s == "reopen":                                 # the customer writes again on a solved ticket
            self.customer(rng, out, t, r, "reopen")
            r["step"], r["next"] = "reopened", self.agent_time(rng, t, r)
        elif s == "reopened":
            aid = self.owner(rng, t, r)
            if r["cause"] == "outage":
                self.reply(rng, out, t, r, aid, "escalated", "open")
                self.escalate(rng, out, t, r, aid)
                r["step"], r["next"] = "unrepro", t + rng.uniform(0.5, 1.5) * DAY
            else:
                self.reply(rng, out, t, r, aid, "followup", "solved")
                self.after_solved(rng, t, r, reopen=0)
        elif s == "rate":
            good = rng.random() > (0.45 if r["cause"] == "outage" else 0.1) + 0.15 * len(r["breaches"]) \
                + 0.15 * r["reopens"]
            note = pick(rng, ["", "Quick and helpful, thanks!", "Great support as always.", "Solved my problem."]) \
                if good else pick(rng, ["", "Took far too long.", "The outage cost us a morning.",
                                        "Had to chase several times.", "Not really solved."])
            self.tev(rng, out, t, r, "ticket.satisfaction_rated", r["requester"], "end-user",
                     satisfaction={"score": "good" if good else "bad", "comment": note})
            r["rated"] = True
            r["step"], r["next"] = "close", r["solved_at"] + CLOSE_AFTER
        elif s == "close":
            self.change(rng, out, t, r, None, "system", status="closed")
            r["step"], r["next"] = None, None
            r["ended"] = self.real(t)

    def link(self, rng, out, t, r, aid):
        """An outage ticket linked to the world's incident that covers what the customer saw, if one is known by
        now: still open, the customer is told it is being worked on; already resolved, that it is fixed."""
        iid = self.incident_for(r["service"], r["seen_at"], self.real(t))
        if not iid:
            return False
        inc = self.extra["incidents"][iid]
        self.change(rng, out, t, r, aid, incident=inc["id"], tags=r["tags"] + [f"incident_{inc['id']}"])
        if inc["resolved"] is None:
            self.reply(rng, out, t, r, aid, "aware", "open")
            r["step"], r["next"] = "chase", t + rng.uniform(3, 10) * HOUR
        else:
            r["fix"] = iid
            r["step"], r["next"] = "fixed", t + 60
        return True

    def escalate(self, rng, out, t, r, aid):
        eng = pick(rng, ENGINEERS)[0]
        self.change(rng, out, t, r, aid, group="Engineering", assignee=eng, tags=r["tags"] + ["escalated"])

    def after_solved(self, rng, t, r, quiet=False, reopen=0.04):
        """What follows a solve: perhaps the customer writes again (reopened), perhaps rates it, then closed."""
        if not quiet and rng.random() < reopen:
            r["step"], r["next"] = "reopen", t + rng.uniform(2, 30) * HOUR
        elif not r.get("rated") and rng.random() < 0.35:
            r["step"], r["next"] = "rate", t + rng.uniform(0.5, 24) * HOUR
        else:
            r["step"], r["next"] = "close", t + CLOSE_AFTER

    # ---- time passing
    def advance(self, until):
        """Minute by minute from where the last tick stopped: each simulated minute drawn from its own seed, so a
        stream ticked in many steps is the same as one run at once."""
        x = self.extra
        out = []
        if "epoch" not in x:
            self.setup()
        self.read_world()
        rng0 = random.Random(f"helpdesk:{self.seed}:start")
        if not x["started"]:
            x["started"] = True
            for _ in range(self.size):
                self.new_org(rng0, out, 0.0, created=self.real(0) - rng0.uniform(30, 900) * DAY)
            self.rates()
        while (x["minute"] + 1) * 60 <= until:
            m = x["minute"]
            t0 = m * 60.0
            rng = random.Random(f"helpdesk:{self.seed}:{m}")
            self.plan_scenarios(rng, t0)
            had = len(x["orgs"])
            self.org_changes(rng, out, t0)
            if len(x["orgs"]) != had or m % 60 == 0:
                self.rates()
            self.world_minute(rng, t0)
            for _ in range(self.poisson(rng, self.baseline_rate(t0))):
                heapq.heappush(x["arrivals"], [t0 + rng.uniform(0, 60), "ordinary", None, None, None])
            self.minute(rng, out, t0)
            if m % 10 == 9:
                self.views(out, t0 + 60, m)
            x["minute"] = m + 1
        self.clock = max(self.clock, until)
        return sorted(out, key=lambda e: e[0])

    def views(self, out, t, m):
        """The helpdesk's views of the work escalated to engineering, counted by status, as a collector polls its
        views' counts every ten (simulated) minutes; and the unsolved tickets, by status. (Its own generator, so the
        tickets are what they were without it.)"""
        rng = random.Random(f"helpdesk:{self.seed}:views:{m}")
        eng, unsolved = {s: 0 for s in ("new", "open", "pending", "solved")}, {s: 0 for s in ("new", "open", "pending")}
        for r in self.res.values():
            if r["group"] == "Engineering" and r["status"] in eng:
                eng[r["status"]] += 1
            if r["status"] in unsolved:
                unsolved[r["status"]] += 1
        views = ([{"id": 360001 + i, "title": f"Escalated to Engineering: {s}", "count": n}
                  for i, (s, n) in enumerate(eng.items())] +
                 [{"id": 360101 + i, "title": f"Unsolved tickets: {s}", "count": n}
                  for i, (s, n) in enumerate(unsolved.items())])
        self.event(rng, out, t, "views.counted", None, "system", views=views)
        self.extra["views_last"] = [self.real(t), views]

    def rates(self):
        self.extra["rate_cache"] = sum(self.weight(o) for o in self.extra["orgs"].values() if o["status"] == "active")

    def minute(self, rng, out, t0):
        """Everything due in [t0, t0 + 60), in time order: arrivals, the tickets' steps, SLA timers running out."""
        x, end = self.extra, t0 + 60
        while True:
            cands = []
            if x["arrivals"] and x["arrivals"][0][0] < end:
                cands.append((x["arrivals"][0][0], 0, None))
            for k, r in self.res.items():
                if r["next"] is not None and r["next"] < end:
                    cands.append((r["next"], 1, k))
                if r["sla_timer"] and r["sla_timer"][1] < end:
                    cands.append((r["sla_timer"][1], 2, k))
            if not cands:
                return
            when, kind, k = min(cands, key=lambda c: (c[0], c[1], int(c[2] or 0)))
            if kind == 0:
                a = heapq.heappop(x["arrivals"])
                self.create(rng, out, max(a[0], t0), a[1], a[2], a[3], a[4])
            elif kind == 1:
                r = self.res[k]
                r["next"] = max(r["next"], r.get("_at", -1e18) + self.anchor[2])     # a real second after its last
                if r["next"] >= end:
                    continue
                self.step(rng, out, r)
            else:
                r = self.res[k]
                metric, due = r["sla_timer"]
                r["sla_timer"] = None
                r["breaches"].append(metric)
                self.tev(rng, out, due, r, "ticket.sla_breached", None, "system",
                         sla={"metric": metric, "due_at": iso(self.real(due))})

    def setup(self):
        self.extra.update({"epoch": self.real(0), "started": False, "minute": 0, "orgs": {}, "users": {},
                           "org_n": 500, "user_n": 70000, "ticket_n": 10000, "comment_n": 900000,
                           "arrivals": [], "incidents": {}, "svc_inc": {}, "world_pos": 0, "wbuf": [],
                           "rate_cache": 0.0, "scenarios": [], "fixed_scenarios": False})
        a = getattr(self, "_args", None)
        for s in (getattr(a, "scenario", None) or "").split(","):
            if s.strip():
                name, _, at = s.strip().partition("@")
                if name not in ("price-change", "launch"):
                    raise SystemExit(f"helpdesk: --scenario {name!r}: price-change or launch")
                start = duration(at) if at else DAY
                self.extra["scenarios"].append([name, start, start + (2 if name == "price-change" else 3) * DAY])
                self.extra["fixed_scenarios"] = True

    def prune(self, now):
        """Forget the tickets closed more than an hour ago (real): at --speed 48 a day holds weeks of them."""
        self.res = {k: r for k, r in self.res.items() if r["next"] is not None or r.get("ended", now) > now - HOUR}

    def readings(self):
        a = getattr(self, "_args", None)
        out = []
        last = self.extra.get("views_last")
        if getattr(a, "metrics", False) and last and last[0] != self.extra.get("views_said"):   # each count once
            self.extra["views_said"] = last[0]
            out = [exposition("helpdesk_view_tickets", {"view": v["title"]}, v["count"], last[0]) for v in last[1]]
        if not getattr(a, "sensor", None):
            return out
        n = sum(1 for r in self.res.values() if r["status"] not in ("solved", "closed"))
        return out + [{"reading": n, "sensor": a.sensor}]

    def truth(self):
        keep = ("status", "priority", "category", "cause", "service", "incident", "org", "reopens", "breaches")
        return {k: {f: r[f] for f in keep} for k, r in sorted(self.res.items(), key=lambda kv: int(kv[0]))}


def args(p):
    p.add_argument("--world", help="the world's minutes (world.py's world.jsonl; default .world.jsonl beside --state)")
    p.add_argument("--scenario", help="price-change and/or launch, each NAME[@WHEN] (default: now and then at random)")
    p.add_argument("--sensor", help="print the unsolved tickets after each tick as this push sensor's reading")
    p.add_argument("--metrics", action="store_true", help="after each tick, its views' counts as metric samples "
                                                          "(Prometheus's text exposition format)")


if __name__ == "__main__":
    main(Helpdesk, __doc__, args)
