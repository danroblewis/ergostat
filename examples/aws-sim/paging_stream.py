#!/usr/bin/env python3
"""A simulated alerting, paging and incident stream for the shop (world.py): the alerts its monitoring fires, the
pages they send to whoever is on call, and the incidents declared from them.

What it simulates: alert rules on each service's minute (HighErrorRate: 5xx above 2% for 3 minutes, critical;
HighLatency: p95 above the service's objective for 5 minutes, critical past twice it; PodRestarting: 3 restarts in an
hour; HPAMaxedOut: at its ceiling and busy for 10 minutes; NodeNotReady: a node down 3 minutes), each resolved after
5 good minutes. A firing alert pages the week's primary on-call person: a critical one is urgent (acknowledged in 1 to
6 minutes by day, up to 25 at night, escalated to the secondary after 15), a warning is not (often acknowledged
later, sometimes never). An urgent page acknowledged and still open becomes an incident (or joins the one open): a
commander, a cause found (a bad version rolled back, an HPA ceiling raised, a dependency or a node waited out),
mitigated once its services are healthy for 5 minutes, resolved a while later, and for SEV1 and SEV2 a postmortem
drafted within a day and published one to three days after.

Lines (vendor-neutral shapes):
- {"event": "alerts.webhook", "data": {"time", "version": "4", "status": firing|resolved, "receiver", "groupKey",
  "groupLabels", "commonLabels", "externalURL", "alerts": [{"status", "labels", "annotations", "startsAt",
  "endsAt", "fingerprint", "generatorURL"}]}}: as an alert manager's webhook sends it, one alert to a call;
- {"event": "paging.webhook", "data": {"time", "event": {"id", "event_type": incident.triggered |
  incident.acknowledged | incident.escalated | incident.resolved, "resource_type": "incident", "occurred_at",
  "agent", "data": {"id", "number", "title", "status", "urgency", "service", "assignees", "escalation_policy",
  "escalation_level", "html_url"}}}}: a paging service's webhook (a page is what it calls an incident); about 1% are
  delivered twice, the same event id (at-least-once);
- {"event": "incident.update", "data": {"time", "id": "INC-N", "action": opened | acknowledged | identified |
  linked | mitigated | resolved | postmortem_drafted | postmortem_published, "status": investigating | identified |
  monitoring | resolved | postmortem | closed, "title", "severity", "services", "commander", "pages", "summary",
  "postmortem"}}: the incident tracker's record of a declared incident.

Identities: an alert's fingerprint, a page's id and number, and an incident's id are each never used twice. Modes,
time, the shared world and --scenario: world.py.
"""

import uuid

from world import View, iso, main


class Paging(View):
    name = "paging"
    backfill = "1d"

    def put(self, w, rng, out, t, event, data, lag=3.0, twice=0.0):
        at = w.real(t)
        line = {"event": event, "data": {"time": iso(at), **data}}
        first = at + lag                                         # (a fixed lag: each object's lines in order)
        out.append([first, at, line])
        if rng.random() < twice:
            out.append([first + rng.uniform(5, 120), at, line])

    def render(self, w, m, haps, rng, out):
        for x in haps:
            k, e, t = x["k"], x["e"], x["t"]
            if k == "alert" and e in ("firing", "resolved"):
                a = x["alert"]
                labels = {**a["labels"], "severity": a["severity"]}
                what = labels.get("service") or labels.get("node")
                summary = {"HighErrorRate": f"{what}: more than 2% of requests fail",
                           "HighLatency": f"{what}: p95 latency above its objective",
                           "PodRestarting": f"{what}: pods restarting",
                           "HPAMaxedOut": f"{what}: autoscaler at its maximum",
                           "NodeNotReady": f"node {what} is not ready"}[a["rule"]]
                alert = {"status": e, "labels": labels, "annotations": {"summary": summary,
                                                                        "runbook_url": f"https://runbooks.example.com/"
                                                                                       f"{a['rule']}"},
                         "startsAt": iso(w.real(a["fired"])),
                         "endsAt": iso(w.real(a["ended"])) if e == "resolved" else "0001-01-01T00:00:00Z",
                         "fingerprint": a["fp"],
                         "generatorURL": f"https://metrics.example.com/graph?alert={a['rule']}"}
                self.put(w, rng, out, t, "alerts.webhook", {
                    "version": "4", "status": e, "receiver": "shop-oncall",
                    "groupKey": f'{{}}:{{alertname="{a["rule"]}"}}', "groupLabels": {"alertname": a["rule"]},
                    "commonLabels": labels, "externalURL": "https://alerts.example.com", "alerts": [alert]},
                    lag=30.0 if e == "firing" else 5.0)
            elif k == "page":
                p = x["page"]
                who = p["to"]
                ev = {"id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                      "event_type": f"incident.{e}", "resource_type": "incident", "occurred_at": iso(w.real(t)),
                      "agent": {"type": "user_reference", "summary": who} if e == "acknowledged" else
                      {"type": "service_reference", "summary": f"shop-{p['svc']}"},
                      "data": {"id": p["id"], "number": p["number"], "type": "incident",
                               "title": f"[FIRING] {p['rule']} {p['svc']}", "status": p["state"],
                               "urgency": p["urgency"], "service": {"summary": f"shop-{p['svc']}"},
                               "assignees": [{"summary": who}], "escalation_policy": {"summary": "shop-oncall"},
                               "escalation_level": p["level"],
                               "html_url": f"https://paging.example.com/incidents/{p['id']}"}}
                self.put(w, rng, out, t, "paging.webhook", {"event": ev}, twice=0.01)
            elif k == "inc":
                i = x["inc"]
                action = e.replace("-", "_")
                status = {"investigating": "investigating", "identified": "identified", "monitoring": "monitoring",
                          "resolved": "resolved", "postmortem-draft": "postmortem", "closed": "closed"}[i["state"]]
                d = {"id": i["id"], "action": action, "status": status, "title": i["title"],
                     "severity": i["severity"], "services": i["services"], "commander": i["commander"],
                     "pages": i["pages"], "summary": i.get("action"),
                     "url": f"https://incidents.example.com/{i['id']}"}
                if e.startswith("postmortem"):
                    d["postmortem"] = f"https://docs.example.com/postmortems/{i['id']}"
                    d["author"] = x["author"]
                if e == "linked":
                    d["page"] = x["page"]
                self.put(w, rng, out, t, "incident.update", d, lag=10.0)


if __name__ == "__main__":
    main(Paging, __doc__)
