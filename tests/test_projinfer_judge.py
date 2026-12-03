"""The shared score every structure search climbs (projinfer/score.py ``judge``): the known traps never score better
than the true structure (docs/MODELLING2.md, "The score every strategy climbs")."""

import random

from ergostat.numbers.projinfer import score as sc


def record(seed: int = 7):
    """Orders (created, paid, shipped: keyed by order_id), CI runs (started, finished) each followed by a rollout named
    by the run's number (started, progress, completed), and every event a host of three values and a unique
    request id."""
    rng = random.Random(seed)
    ev = []
    for n in range(240):
        t = rng.uniform(0, 100_000)
        oid = f"o-{n:05d}-{rng.randrange(10**6)}"
        cust = f"c{rng.randrange(40)}"
        for k, typ in enumerate(("order.created", "order.paid", "order.shipped")):
            ev.append((t + k * rng.uniform(50, 400), "shop/" + typ, {"data.order_id": oid, "data.customer": cust}))
    for run in range(100, 260):
        t = rng.uniform(0, 100_000)
        repo = rng.choice(["api", "web", "worker"])
        ev.append((t, "ci/run.started", {"data.run": str(run), "data.repo": repo}))
        ev.append((t + rng.uniform(60, 600), "ci/run.finished", {"data.run": str(run), "data.ok": "yes"}))
        t2 = t + 900
        ev.append((t2, "cd/rollout.started", {"data.run": str(run), "data.service": "svc-" + repo}))
        for _ in range(rng.randint(1, 3)):
            t2 += rng.uniform(20, 200)
            ev.append((t2, "cd/rollout.progress", {"data.run": str(run), "data.pct": str(rng.randrange(100))}))
        ev.append((t2 + 30, "cd/rollout.completed", {"data.run": str(run)}))
    ev.sort(key=lambda x: x[0])
    out = []
    for i, (t, c, v) in enumerate(ev):
        out.append((i, t, c, {**v, "data.host": rng.choice(["h1", "h2", "h3"]), "data.request_id": f"r{i:07d}"}))
    return out


KEY = {"shop": "data.order_id", "ci": "data.run", "cd": "data.run"}
KIND = {"shop": "order", "ci": "run", "cd": "rollout"}


def entries(evs, kind_of=None, key_of=None, extra_key=()):
    kind_of = kind_of or (lambda c: KIND[c.split("/")[0]])
    key_of = key_of or (lambda c: KEY[c.split("/")[0]])
    out = []
    for i, t, c, v in evs:
        k, p = kind_of(c), key_of(c)
        if k is None:
            out.append(sc.entry(i, t, c, vals=v))
        else:
            out.append(sc.entry(i, t, c, k, v.get(p), None, v, (p, *extra_key)))
    return out


def score(evs, ents, ref):
    kinds = {e[3] for e in ents if e[3] is not None}
    return sc.judge(ents, sc.prior(len(kinds), len({e[2] for e in ents if e[3]}), len(kinds), 0, 8, 8), ref)


def test_the_traps_score_worse_than_the_true_structure():
    evs = record()
    truth = entries(evs)
    ref = sc.reference(truth)
    assert "shop/order.created" in ref["once"] and ref["lives"]["cd/rollout.started"] != ref["lives"]["ci/run.started"]
    best = score(evs, truth, ref)
    assert best["blunt"] < 0.05 and best["predict"] > 0
    traps = {
        # a field of three values as the orders' key: orders merged, each created many times
        "host": entries(evs, key_of=lambda c: "data.host" if c.startswith("shop") else KEY[c.split("/")[0]]),
        # one event an object
        "records": entries(evs, key_of=lambda c: "data.request_id" if c.startswith("shop") else KEY[c.split("/")[0]]),
        # a CI run and the rollout named by its number, one kind of object
        "run+rollout": entries(evs, kind_of=lambda c: "order" if c.startswith("shop") else "run"),
        # one lifecycle cut in two kinds
        "cut": entries(evs, kind_of=lambda c: "order2" if c.endswith(("paid", "shipped")) else KIND[c.split("/")[0]]),
        # orders and runs, whose objects never meet, one kind
        "never meet": entries(evs, kind_of=lambda c: "rollout" if c.startswith("cd") else "order"),
    }
    for name, ents in traps.items():
        got = score(evs, ents, ref)
        assert got["bits"] > best["bits"], (name, got["bits"], best["bits"], got["parts"])
        assert got["blunt"] > best["blunt"], (name, got["parts"])
    assert score(evs, traps["host"], ref)["parts"].get("born twice")
    assert score(evs, traps["records"], ref)["parts"].get("records")
    assert score(evs, traps["run+rollout"], ref)["parts"].get("lifecycles merged")
    assert {"lifecycle cut", "records"} & set(score(evs, traps["cut"], ref)["parts"])   # (the piece left: one event each)
    assert score(evs, traps["never meet"], ref)["parts"].get("join naming nothing")


def test_a_field_called_part_of_the_key_is_coded_still():
    evs = record()
    ref = sc.reference(entries(evs))
    plain = score(evs, entries(evs), ref)
    claimed = score(evs, entries(evs, extra_key=("data.customer", "data.host")), ref)
    assert claimed["bits"] == plain["bits"]
    # the old way, the kind's key fields left out once its object is named, made it free
    stream = [(t, v.get(KEY[c.split("/")[0]]), c, None, v) for i, t, c, v in evs if c.startswith("shop")]
    assert sc.code(stream, key_fields={"data.order_id", "data.customer"})["bits"] < \
        sc.code(stream, key_fields={"data.order_id"})["bits"]


def test_a_kind_of_three_objects_without_a_lifecycle_is_a_coarse_key():
    evs = record()
    ref = {"once": [], "lives": {}}
    ents = entries(evs, key_of=lambda c: "data.host")
    got = sc.blunt(ents, ref)
    assert got["parts"].get("coarse key") and got["bad"]["order"] == got["by_kind"]["order"]


def test_the_code_without_detail_is_as_it_was():
    evs = record()
    stream = [(t, v.get(KEY[c.split("/")[0]]), c, None, v) for i, t, c, v in evs]
    got = sc.code(stream, key_fields={"data.order_id", "data.run"})
    assert "scored" not in got and "broken" not in got and got["events"] > 0
