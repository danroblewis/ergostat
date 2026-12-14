"""The owner's manual workflow, done by the program for one object, step by step, printed.

    python3 walkthrough.py EVENTS.jsonl [VALUE]

With no VALUE it picks, as the owner would after a first query, an id from the class with the most distinct values
recurring in other classes (an EC2 instance's id on the aws-sim record).
"""

import sys
from collections import Counter, defaultdict

import flat
import infer


def short(p):
    return p.replace("data.", "").replace("detail.", "d.").replace("object.", "o.")


def main():
    path = sys.argv[1]
    times, rows = flat.read(path)
    res = infer.infer(times, rows)
    cls_of = infer.cls_of_row
    subj = res["subjects"]

    print("STEP 1. Run queries, find something interesting, take an id out of it.")
    print("  events per class (the record's shapes; the top 12):")
    for c, n in sorted(res["classes"].items(), key=lambda kv: -kv[1])[:12]:
        print(f"    {n:7}  {c}")
    want = sys.argv[2] if len(sys.argv) > 2 else None
    if want is None:
        c = "ec2-feed/aws.eventbridge[detail-type=EC2 Instance State-change Notification]"
        k = subj[c]["key"][0]
        vals = Counter(str(infer.scalar(rows[i].get(k))) for i in res_rows(res, c))
        want = next(v for v, n in vals.most_common() if n >= 4)
        print(f"  the instances' state changes, by {short(k)}: {len(vals)} values, each seen {min(vals.values())} to "
              f"{max(vals.values())} times; take {want}")

    print(f"\nSTEP 2. Search for {want} across ALL events, in any field.")
    hits = defaultdict(Counter)
    found = []
    for i, r in enumerate(rows):
        for p, v in r.items():
            if any(str(x) == want for x in flat.values(v)):
                hits[cls_of[i]][p] += 1
                found.append(i)
    for c, ps in sorted(hits.items(), key=lambda kv: -sum(kv[1].values())):
        print(f"    {sum(ps.values()):5} events  {c}")
        for p, n in ps.most_common():
            print(f"             under {short(p)} ({n})")

    print("\nSTEP 3. Scope it down: keep the classes whose events are ABOUT it (it is their subject), drop the ones that")
    print("  only mention it (another object's events that name it), and the readings (a series beside it).")
    about, mention = [], []
    for c, ps in hits.items():
        k = subj.get(c, {}).get("key", [None])[0]
        names = [k] + subj.get(c, {}).get("equivalent", []) if k else []
        (about if any(p in names for p in ps) else mention).append(c)
    proj = next(p for p in res["materializations"] if any(want in str(it) for it in p["_item_rows"]))
    for c in about:
        r = "a reading class" if proj["classes"].get(c, {}).get("reading") else "lifecycle"
        print(f"    about it:   {c}  (key {short(subj[c]['key'][0])}; {r})")
    for c in mention:
        k = subj.get(c, {}).get("key", ["?"])[0]
        print(f"    mentions:   {c}  (its subject is {short(k)}: a link from that object to this one)")

    print("\nSTEP 4. Remove the id: it is the key, not a field. Each class names it its own way:")
    for c in about:
        s = subj[c]
        print(f"    {c.split('/', 1)[1][:70]}: {short(s['key'][0])}" +
              (f"  (= {', '.join(short(x) for x in s['equivalent'][:3])})" if s["equivalent"] else ""))

    print("\nSTEP 5. Which few-valued fields are unique in combination with it: candidate composite keys.")
    life = [c for c in about if not proj["classes"].get(c, {}).get("reading")]
    idx = [i for c in life for i in res_rows(res, c)]
    key_of = {c: subj[c]["key"][0] for c in life}
    ident = [str(infer.scalar(rows[i].get(key_of[cls_of[i]]))) for i in idx]
    common = set.intersection(*(set(rows[i]) for i in idx[:1] + [res_rows(res, c)[0] for c in life]))
    low, scope = [], []
    for p in sorted(common):
        vals = {str(rows[i].get(p)) for i in idx}
        if 1 <= len(vals) <= 10 and p not in ("type", "source"):
            low.append((p, len(vals)))
    print(f"    over the {len(idx)} lifecycle events of all {len(set(ident))} such objects, fields in every class:")
    for p, k in low:
        per = defaultdict(set)
        for i, o in zip(idx, ident):
            per[o].add(str(rows[i].get(p)))
        const = sum(1 for v in per.values() if len(v) == 1) / len(per)
        role = "constant per object: scope, part of an equivalent composite key" if const == 1 and k <= 3 else \
            "constant per object: an attribute" if const >= 0.95 else "changes within an object: state-like"
        print(f"      {short(p):40} arity {k:2}   constant in {const:4.0%} of objects  -> {role}")
        if const == 1 and k <= 3 and p not in ("source", "data.version"):
            scope.append(p)
    combos = [(p,) for p, _ in low] + [(a, b) for (a, _), (b, _) in zip(low, low[1:])]
    print("    is any few-valued combination unique per object WITHOUT the id? (it would be the key itself)")
    for cmb in combos[:6]:
        groups = defaultdict(set)
        for i, o in zip(idx, ident):
            groups[tuple(str(rows[i].get(p)) for p in cmb)].add(o)
        print(f"      ({', '.join(short(p) for p in cmb)}): {len(groups)} groups for {len(set(ident))} objects -> "
              f"{'a key' if len(groups) >= len(set(ident)) else 'not a key'}")
    print(f"    so the key is {short(key_of[life[0]])}, or equivalently "
          f"[{', '.join(short(p) for p in scope)}, {short(key_of[life[0]])}]")

    print("\nSTEP 6. Fold-up rules: the state from the events, the fields set by them.")
    sf = proj["state_field"]
    st = proj["states"] if sf else proj["class_states"]
    print(f"    state signal: {short(sf) if sf else 'the event class'} (chosen over "
          f"{', '.join(str(a['field'] and short(a['field'])) for a in proj['state_alternatives'])})")
    print(f"    starts in {st['start']}, finished in {st['finished']}")
    print("    transitions seen (directly follows, how many objects):")
    for k, n in list(st["dfg"].items())[:10]:
        print(f"      {k:40} {n}")
    print(f"    attributes (set once): {[short(x) for x in proj['attributes']][:10]}")
    print(f"    changing fields (latest wins): {[short(x) for x in proj['changing']][:10]}")
    print(f"    readings beside it: {[c.split('/', 1)[1] for c in proj['reading_classes']]}")
    it = next(k for k in proj["_item_rows"] if want in str(k))
    ix = sorted(proj["_item_rows"][it], key=lambda i: times[i])
    folded = {}
    seq = []
    for i in ix:
        if proj["classes"][cls_of[i]]["reading"]:
            continue
        for p in proj["attributes"]:
            if p in rows[i]:
                folded.setdefault(short(p), rows[i][p])
        for p in proj["changing"]:
            if p in rows[i]:
                folded[short(p)] = rows[i][p]
        if sf and rows[i].get(sf) is not None:
            if not seq or seq[-1] != rows[i][sf]:
                seq.append(rows[i][sf])
    print(f"    the object {want} folded: states {' -> '.join(map(str, seq))}")
    for k in list(folded)[:12]:
        print(f"      {k}: {str(folded[k])[:70]}")

    print("\nSTEP 7. Validate the fold-ups over every object, and keep the rules that hold as invariants.")
    v = proj["validation"]
    print(f"    {v['items_checked']} objects checked; violations: {v['violations'] or 'none'}")
    print("    invariants proposed: one start state per object; nothing after a finished state; only the transitions")
    print("    above; attributes never change; a duplicate delivery (the same event id twice) folds once.")
    dup = Counter(str(rows[i].get("data.id")) for c in life for i in res_rows(res, c) if rows[i].get("data.id"))
    print(f"    duplicate deliveries among them: {sum(n - 1 for n in dup.values() if n > 1)}")


def res_rows(res, c):
    return [i for i, x in enumerate(infer.cls_of_row) if x == c]


if __name__ == "__main__":
    main()
