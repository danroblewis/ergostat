"""Freshness by half-life: an assertion's confidence halves over its kind's half-life from the day it was last known
true (`as_of`); once a half-life has passed, a supported assertion is aged (stale) and a rule opens its re-verify.
Advisories (a domoic-acid warning, a season's status) go stale in weeks, regulations in a couple of years, biology in
a decade."""

from __future__ import annotations

import argparse
import datetime as dt
import os
import time

from kbase import f, items, say


def day(text: str) -> dt.date | None:
    parts = (str(text or "").split("-") + ["", ""])[:3]
    try:
        return dt.date(int(parts[0]), int(parts[1] or 1), int(parts[2] or 1))
    except ValueError:
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--half-lives", required=True, help="kind=days,...")
    args = ap.parse_args()
    half = {k: int(v) for k, v in (x.split("=") for x in args.half_lives.split(","))}
    today = dt.date.fromtimestamp(float(os.environ.get("KB_NOW") or time.time()))
    for a in items("assertion"):
        if a["state"] != "supported":
            continue
        since, life = day(f(a, "as_of")), half.get(f(a, "kind"))
        if since is None or life is None:
            continue
        due = since + dt.timedelta(days=life)
        if due <= today:
            say("kb.assertion.aged", a["id"], {"due": due.isoformat(), "half_life_days": life,
                                              "age_days": (today - since).days})


if __name__ == "__main__":
    main()
