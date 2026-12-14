"""An inferred materialization (``infer.infer``'s) as a materialization definition in the workbench's syntax (SPEC §5a): its
``query:`` (the families its classes come from), ``key:`` (each kind's key path as an expression), ``fields:`` (the
state, with its values in order, and the attributes and changing fields), ``events:`` (one kind of event a class, its
``when:`` the class's source, type and discriminators) and ``finished:``; and its validation on the sample (``fitness``:
the share of its events the drafted materialization takes with a key; ``violations``: events with no key, refused, rare
transitions and splits, as the judge counts them)."""

from __future__ import annotations

import hashlib
import keyword
import re
from collections import Counter

import yaml

from . import flat
from . import infer as inf
from . import templates as tp

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
RESERVED = {"true", "false", "null", *keyword.kwlist}    # (data.from does not parse: data["from"])
TOP = {"data": "data", "item": "key", "source": "source", "type": "type"}
# Field names only label what was found here (field_name, name_of, kind_word, family_word: the materialization's and its
# fields' names): what is a key, what joins and what is drafted is decided from the values alone (infer.py).
LEAF_GENERIC = {"id", "name", "key", "uid", "arn", "number", "value", "ref"}
FIELDS_MOST = 12
SKIPPED: list = []          # (class, why, what): the classes a draft left out, for its log
NUMBERS: dict = {}          # (class, path) -> whether its values are numbers, while a search runs (``_numbers``)


def texted(e: str) -> str:
    """An expression whose value names items (a key, a relation's field) said as text: an id may be a number in the
    events (an invoice 1001), and an item's id, and a relation's link, are text (the fold refuses a number there).
    ``str()`` keeps text as it is and null as null; a list (``each(...)``) is named element by element already."""
    return e if "each(" in e or e.startswith("str(") else f"str({e})"


def _numbers(rows: list[dict], c: str, path: str) -> bool:
    """Whether class ``c``'s values under ``path`` are numbers (any of the rows' that hold it, at most 500 read)."""
    k = (c, path)
    if k not in NUMBERS:
        ix = [i for i, x in enumerate(inf.cls_of_row) if x == c and rows[i].get(path) is not None] \
            if len(inf.cls_of_row) == len(rows) else []
        NUMBERS[k] = any(isinstance(rows[i].get(path), (int, float)) and not isinstance(rows[i].get(path), bool)
                         for i in inf.spread(ix, 500))
    return NUMBERS[k]


def _seg(x: str) -> str | None:
    """One part of a flattened path as the expression's step: ``.x``, or ``['x']`` for a key a name cannot be (a
    reserved word, a hyphen, a dot or a slash: a part already in bracket form, flat.key's, is kept as it is)."""
    if not x:
        return None
    if flat.quoted(x) is not None:
        return x
    return f".{x}" if IDENT.match(x) and x not in RESERVED else f"[{x!r}]"


def _path(parts: list[str]) -> str | None:
    head = TOP.get(parts[0])
    if head is None:
        return None
    out = head
    for x in parts[1:]:
        s = _seg(x)
        if s is None:
            return None
        out += s
    return out


def expr_of(path: str) -> str | None:
    """A flattened path (``data.detail.instance-id``, ``data.resources[]~last``, ``data.items[].instanceId``) as the
    expression that reads it; None when the language cannot say it. A token inside a message (``F~tplK.J``,
    templates.py) is ``F.split()[J].strip(...)``; a template (``F~tpl``) is said only as a condition (``_conditions``)."""
    sl = tp.slot(path)
    if sl is not None:
        base = expr_of(sl[0])
        return None if base is None or "each(" in base else tp.expr(base, sl[2])
    if "~tpl" in path:
        return None
    last = path.endswith("~last")
    base = path[:-5] if last else path
    if flat.plain(base).count("[]") > 1 or flat.plain(base).count("[0]") > 1 or \
            ("[]" in flat.plain(base) and "[0]" in flat.plain(base)):
        return None
    if "[]" in base:
        before, after = base.split("[]", 1)
        e = _path(flat.split(before))
        if e is None:
            return None
        rest = after.lstrip(".")
        if not last and not after:
            return f"each({e})"
        if not last and rest and "." not in rest and "[" not in rest:
            return f"each({e}, {rest!r})"
        if not last and flat.quoted(rest) is not None:
            return f"each({e}, {flat.quoted(rest)!r})"
        base = before + "[0]" + after              # deeper, or an id inside it: its first element's (most hold one)
    if "[0]" in base:
        before, after = base.split("[0]", 1)
        e = _path(flat.split(before))
        if e is None:
            return None
        e += "[0]"
        for x in [y for y in flat.split(after) if y]:
            e += _seg(x)
    else:
        e = _path(flat.split(base))
        if e is None:
            return None
    if last:
        e = f"{e}.strip('/').replace(':', '/').split('/')[-1]"
    return e


def lit(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    return repr(v)


def slug(x: str, most: int = 40) -> str:
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", str(x))
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:most].strip("-")


def field_name(path: str, taken: set) -> str:
    parts = [re.sub(r"\[\]|\[0\]|~last", "", x) for x in flat.split(path)]
    parts = [x for x in parts if x]
    leaf = parts[-1] if parts else "field"
    if tp.slot(path):
        leaf, parts = tp.words(path) or "token", []
    if leaf.lower() in LEAF_GENERIC and len(parts) > 2:
        leaf = f"{parts[-2]}_{leaf}"
    n = re.sub(r"[^a-z0-9_]+", "_", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", leaf).lower()).strip("_") or "field"
    if not n[0].isalpha():
        n = "f_" + n
    if n in ("state", "key", "time", "type", "source", "data", "current"):
        n = n + "_"
    base, i = n, 2
    while n in taken:
        n, i = f"{base}_{i}", i + 1
    taken.add(n)
    return n


def class_word(c: str, drop: frozenset = frozenset()) -> str:
    """The word a class's kind of event is named by: its last discriminator's value (but those of ``drop``: the
    paths a kind of event is not told apart by), else its type's last word."""
    fam, label = inf.LABELS.get(c, (c, ()))
    label = tuple((p_, v_) for p_, v_ in label if p_ not in drop)
    if label:
        v = str(label[-1][1])
        if tp.is_template(label[-1][0]) and v[1:].isdigit():
            v = tp.words(label[-1][0], int(v[1:])) or v
        if v not in ("(other)", "None"):
            return slug(v) or "other"
        return "other"
    typ = inf.FAM_ST.get(fam, ("", fam))[1]
    return slug(str(typ).rsplit(".", 1)[-1].rsplit("/", 1)[-1]) or "event"


def kind_word(cls: list[str]) -> str | None:
    """What the class's discriminators say its objects are (a Kubernetes kind: kind=Pod), when one says so."""
    for c in cls:
        for path, v in inf.LABELS.get(c, (c, ()))[1]:
            if path.rsplit(".", 1)[-1].lower() in ("kind", "objecttype", "resourcetype", "entity") and v != "(other)":
                return str(v)
    return None


def name_of(p: dict, key_path: str, cls: list[str]) -> str:
    if tp.slot(key_path) and tp.words(key_path):
        return slug(tp.words(key_path)) or "object"
    parts = [re.sub(r"\[\]|\[0\]|~last", "", x) for x in flat.split(key_path)]
    parts = [x for x in parts if x and x not in ("data", "detail", "object", "metadata")]
    leaf = parts[-1] if parts else "object"
    w = re.sub(r"(?i)[-_]?(id|name|key|uid|arn)$", "", leaf)
    if not w or leaf.lower() in LEAF_GENERIC:
        w = parts[-2] if len(parts) >= 2 else (kind_word(cls) or (class_word(cls[0]) if cls else "object"))
        if w in ("event", "other", "involvedObject"):
            w = kind_word(cls) or (class_word(cls[0]) if cls else "object")
    fam = family_word(cls)
    if fam and (w in ("event", "other") or slug(w) in states_of(p) or (cls and w == class_word(cls[0]))):
        w = fam                         # the family its types share (flag of flag.created): never a state's word
    s = slug(w) or "object"
    return s if s[0].isalpha() else "p-" + s


def type_family(c: str) -> tuple[str, str] | None:
    """A class's source and the family of its type (``flag`` of ``flag.created``), to name what was found: a label,
    never a decision. None when its type has no family."""
    fam = inf.LABELS.get(c, (c, ()))[0]
    src, typ = inf.FAM_ST.get(fam, (None, None))
    typ = str(typ or "")
    if "." not in typ:
        return None
    return str(src or ""), typ.rsplit(".", 1)[0]


def family_word(cls: list[str]) -> str | None:
    """The family its classes' types share, when they are two types or more of one (flag.created, flag.done: flag):
    a name for display."""
    fams = {type_family(c) for c in cls}
    types = {inf.FAM_ST.get(inf.LABELS.get(c, (c,))[0], (None, None))[1] for c in cls}
    if len(fams) == 1 and None not in fams and len(types) >= 2:
        return next(iter(fams))[1].rsplit(".", 1)[-1]
    return None


def states_of(p: dict) -> set:
    """The words of the materialization's states (its state field's values, or its kinds of event), as names are slugged."""
    out = set()
    for st in (p.get("states") or {}, p.get("class_states") or {}):
        for k in ("first", "last"):
            out |= {slug(str(x).rsplit(".", 1)[-1].rsplit("=", 1)[-1].rstrip("]")) for x in st.get(k) or {}}
    return out


def _conditions(c: str, all_classes: list[str], attrs: frozenset = frozenset()) -> list[str] | None:
    """The class's when: its source and type, and its discriminators but those that are an attribute of the object
    (a ticket's priority, a run's author: one kind of event, split by what the object is)."""
    fam, label = inf.LABELS.get(c, (c, ()))
    keep = [(p, v) for p, v in label if p not in attrs]
    if len(keep) < len(label):
        if any(v == "(other)" for _, v in keep):
            keep = list(label)
        label = tuple(keep)
    src, typ = inf.FAM_ST.get(fam, (None, None))
    if src is None and typ is None:
        return None
    out = [f"source == {lit(src)}" if src else "source == null", f"type == {lit(typ)}" if typ else "type == null"]
    for depth, (path, v) in enumerate(label):
        if tp.is_template(path):                     # a template of a message: its constant tokens and its length
            got = _template_conditions(path, v, depth, label, fam, all_classes)
            if got is None:
                return None
            out += got
            continue
        e = expr_of(path)
        if e is None or "each(" in e:
            return None
        if v == "(other)":
            sib = {str(lb[depth][1]) for x in all_classes for f2, lb in [inf.LABELS.get(x, (x, ()))]
                   if f2 == fam and len(lb) > depth and lb[:depth] == label[:depth] and lb[depth][0] == path
                   and lb[depth][1] != "(other)"}
            if not sib:
                return None
            out.append(f"{e} not in [{', '.join(lit(x) for x in sorted(sib))}]")
        else:
            out.append(f"{e} == {lit(v)}")
    return out


def _template_conditions(path: str, v, depth: int, label: tuple, fam: str, all_classes: list[str]) -> list[str] | None:
    """A class's template (``F~tpl`` = ``tK``) as conditions of the materialization language; ``(other)``: none of its
    siblings' templates."""
    base = expr_of(path[:-4])
    tpls = tp.ACTIVE.get(path[:-4]) or {}
    if base is None or "each(" in base:
        return None

    def of(x):
        t = tpls.get(int(str(x)[1:])) if str(x)[1:].isdigit() else None
        return tp.when(base, t) if t else None
    if v != "(other)":
        got = of(v)
        return got
    sib = {str(lb[depth][1]) for x in all_classes for f2, lb in [inf.LABELS.get(x, (x, ()))]
           if f2 == fam and len(lb) > depth and lb[:depth] == label[:depth] and lb[depth][0] == path
           and lb[depth][1] != "(other)"}
    conds = [of(x) for x in sorted(sib)]
    if not sib or any(c is None for c in conds):
        return None
    return [f"not ({' and '.join(c)})" for c in conds]


def _order(st: dict) -> list[str]:
    """The states in their usual order: the start states first, then as the moves lead, the finished last."""
    names = list(dict.fromkeys([*st["start"], *st["first"], *(x for k in st["dfg"] for x in k.split(" -> ")),
                                *st["last"], *st.get("seen", ())]))
    nxt: dict = {}
    for k, n in st["dfg"].items():
        a, b = k.split(" -> ")
        nxt.setdefault(a, Counter())[b] += n
    out: list[str] = []
    todo = list(st["start"]) or sorted(st["first"], key=lambda x: -st["first"][x])[:1]
    while todo:
        x = todo.pop(0)
        if x in out:
            continue
        out.append(x)
        todo += [b for b, _ in (nxt.get(x) or Counter()).most_common()]
    out += [x for x in names if x not in out]
    fin = [x for x in out if x in st["finished"]]
    return [x for x in out if x not in fin] + fin


# (insight wave2-1: fields typed from their values, finished states written, every plain field drafted)
TYPES = True                # a drafted field typed from its values (``field_type``)
ENDS = False                # its finished states written (``finished:``). Off: declared, check's wait-unexplained
#                             fails the draft at the judge (its first state unexplained); said on the candidate
VALUES_MOST = 20            # a closed list of values: this many or fewer
SATURATED = True            # a closed list only when it has stopped growing and holds no ids
ALL_FIELDS = True           # every plain data field most events of one of its kinds carry


def field_type(rows: list[dict], classes: set, path: str, most: int = 3000, closed: bool = True):
    """A drafted field's type read off its values in the rows of the materialization's classes (``fields.narrowest``):
    ``{"type": T}``, or ``{"values": [...]}`` for text with few values each seen often (20 or fewer, each 5 times on
    average); None when there are none or they mix kinds."""
    from ...spec import fields as fl
    cls = inf.cls_of_row
    vs: list = []
    for i, r in enumerate(rows):
        if i < len(cls) and cls[i] in classes and path in r:
            vs.extend(flat.values(r[path]))
            if len(vs) >= most:
                break
    vs = [(v == "true") if v in ("true", "false") else v for v in vs]
    t = fl.narrowest(vs)
    if t is None:
        return None
    if t == "text":
        d = set(vs)
        # (a closed list only when it has stopped growing: the later half of its values brings none the earlier half
        #  did not; else a value never seen yet, a new customer or person, would be refused and its event lost)
        h = len(vs) // 2
        closed = closed and (not SATURATED or not (set(vs[h:]) - set(vs[:h])))
        # (nor ids: values with digits in them, long, an object's uid or name-number, are some other object's keys)
        closed = closed and not (SATURATED and any(len(v) >= 8 and any(ch.isdigit() for ch in v) for v in d))
        if len(d) <= VALUES_MOST and len(vs) >= 5 * len(d) and closed:
            return {"values": sorted(d)}
    return {"type": t}


def candidate(p: dict, rows: list[dict], cls_rows: dict, all_classes: list[str], variant: str = "full") -> dict | None:
    """The drafted materialization of one inferred materialization ``p`` (``variant``: ``full``, ``kinds`` (its states its kinds
    of event, not its state field), ``nostate`` (no state), or ``main`` (its largest class alone)): ``{name, yaml, body,
    key, families, kinds, ...}``; None when it cannot be said."""
    classes = {c: v for c, v in p["classes"].items() if not v["reading"]}
    if not classes:
        return None
    # (the kinds of event keyed by the objects' own key first: they name the materialization; then those naming its objects
    # beside their own, an assignment's courier, each([from, to]) for two of them)
    order = sorted(classes, key=lambda c: (classes[c].get("via") == "reference", -classes[c]["rows"]))
    if variant == "main":
        order = order[:1]
    keyp = classes[order[0]]["key"]
    kinds, used_fams, taken_names = [], [], set()
    if (classes[order[0]].get("refined") or {}).get("composite"):
        # a key of several fields found together (keys.py): every field of it, never cut to its first; a kind of event
        # that does not say them all is left out
        arity = len(keyp)
        for c in [c for c in order if len(classes[c]["key"]) != arity]:
            SKIPPED.append((c, f"its key is not the materialization's {arity} fields", classes[c]["key"]))
        order = [c for c in order if len(classes[c]["key"]) == arity]
    else:                       # a key refined by a second field in some kinds: the fields every kind says
        arity = min(1 if classes[c].get("any") else len(classes[c]["key"]) for c in order)
    taken = set()
    key_fields = [field_name(classes[order[0]]["key"][i], taken) for i in range(arity)]
    sf = p["state_field"] if variant == "full" else None
    st = ((p["states"] if sf else p["class_states"]) if variant == "full" else
          p["class_states"] if variant == "kinds" else None)
    sf_expr = expr_of(sf) if sf else None
    if sf and (sf_expr is None or "each(" in sf_expr):
        sf, st = None, p["class_states"]
    attrs = []
    changing = set(p.get("changing") or ())     # (fields that change within an object: never a closed list of values)
    keypaths = {k for c in order for k in classes[c]["key"]}
    for path in [*p["attributes"], *p["changing"]]:
        if path in keypaths or path == sf or flat.split(path)[0] not in ("data",) or "[" in flat.plain(path) \
                or "~" in flat.plain(path):
            continue
        e = expr_of(path)
        if e:
            attrs.append((path, e, field_name(path, taken)))
        if len(attrs) >= FIELDS_MOST:
            break
    if ALL_FIELDS:
        # (insight wave2-1: every plain data field most events of one of its own kinds carry, not only the attributes
        #  and the changing ones: a value said once in its life, a job's exit code, an item's wait)
        have = {a[0] for a in attrs}
        for c in order:
            for path, share in sorted((cls_rows.get(c) or {}).items()):
                if len(attrs) >= FIELDS_MOST:
                    break
                if share < 0.5 or path in have or path in keypaths or path == sf or path.count(".") != 1 \
                        or not path.startswith("data.") or "[" in path or "~" in path:
                    continue
                e = expr_of(path)
                if e:
                    have.add(path)
                    attrs.append((path, e, field_name(path, taken)))
    states_used: dict[str, str] = {}
    whens: set = set()
    # (the objects' own kinds of event set their state; another kind keyed by a field naming them (the kubelet's Events
    # about a pod, by their involvedObject) leaves it as it was; a kind ending their lives (a watch's DELETED) is their
    # end, whatever state its field still says: ``infer.own_kinds``)
    own = set(p.get("own") or order)
    # (another kind: events that are objects of their own, carrying the field the materialization's objects are named by
    #  for their own name, a kubelet Event's metadata.name, and naming ours in another, its involvedObject)
    naming = {c for c in order if c not in own and classes[c].get("via") != "reference"
              and (cls_rows.get(c) or {}).get(keyp[0], 0) >= 0.5}
    ends = {c: v for c, v in (p.get("ends") or {}).items() if c in classes}
    end_words: list[str] = []
    # (no kind of their own ends their lives but a value of a word field does: their state is it, said first)
    endf = p.get("end_field") if sf else None
    endf_expr = expr_of(endf["path"]) if endf else None
    endf_word = slug(endf["value"]) or "ended" if endf else None
    if endf_expr is not None and "each(" in endf_expr:
        endf_expr = None
    # (a watch of objects, ``infer.watch_of``: its word for their end is their end, said before any has ended, its
    #  kind first (the first kind whose when: holds takes an event); each of its kinds holding their making split in
    #  two, their making first, in the state the kind gives them, so that what made each is a kind of its own)
    watch = _watch_kinds(p, order, classes, cls_rows, all_classes, own, arity, key_fields, taken_names) \
        if variant == "full" and WATCH else None
    wclasses: set = set()
    wdrop: frozenset = frozenset()
    wgroups: dict = {}
    if watch is not None:
        endf = None
        if sf is not None and sf == watch["path"]:
            # (the watch's verbs are no state: an object ADDED, then MODIFIED, is one object alive, not two states)
            sf, sf_expr, st = None, None, p["class_states"]
        # (a kind of the watch is told apart by what its objects are and where they are in their lives, never by its
        #  verbs (its making and end are kinds of their own, above) nor by an attribute of its objects (a pod's app):
        #  classes of the watch the search split by these are one kind, named by what is left, the making split from
        #  it once if any of them holds it)
        wdrop = frozenset(p["attributes"]) | {watch["path"]}
        for c in order:
            if c in watch["classes"]:
                cc = _conditions(c, all_classes, frozenset(p["attributes"]))
                if cc is not None and not any(x in watch["said"] for x in cc):
                    wgroups.setdefault(c, " and ".join(x for x in cc if not watch["verb"](x)))
        wclasses = watch["classes"]
        for kn, entry in watch["kinds"]:
            kinds.append((kn, entry))
            whens.add(entry["when"])
        end_words.append(watch["end"])
        for fam in watch["families"]:
            if fam not in used_fams:
                used_fams.append(fam)
    for c in sorted(order, key=lambda c: (-len(inf.LABELS.get(c, (c, ()))[1]),
                                          any(v == "(other)" for _, v in inf.LABELS.get(c, (c, ()))[1]))):
        cond = _conditions(c, all_classes, frozenset(p["attributes"]))
        if cond is not None and " and ".join(cond) in whens:
            continue                                     # (one kind already: split only by an attribute)
        if watch is not None and cond is not None and c in wclasses and any(x in watch["said"] for x in cond):
            continue                                     # (a kind of the watch's making or end: taken above)
        if c in wgroups:
            cond = [x for x in cond if not watch["verb"](x)]
            if " and ".join(cond) in whens:
                continue                                 # (one kind already: split only by a verb or an attribute)
        if cond is None:
            SKIPPED.append((c, "its when: cannot be said", inf.LABELS.get(c)))
            continue
        if classes[c].get("any") and arity == 1:   # one event about several of its objects (a transfer's two accounts)
            each = [expr_of(k) for k in classes[c]["key"]]
            kexpr = [None] if any(x is None or "each(" in x for x in each) else [f"each([{', '.join(each)}])"]
        else:
            kexpr = [expr_of(k) for k in classes[c]["key"][:arity]]
            kexpr = [texted(x) if x is not None and _numbers(rows, c, k) else x
                     for x, k in zip(kexpr, classes[c]["key"][:arity])]
        if any(x is None for x in kexpr) or sum("each(" in x for x in kexpr) > (1 if arity == 1 else 0):
            SKIPPED.append((c, "its key cannot be said", classes[c]["key"]))
            continue
        w = class_word(c, wdrop if c in wgroups else frozenset())
        kn, i = w, 2
        while kn in taken_names:
            kn, i = f"{w}-{i}", i + 1
        taken_names.add(kn)
        entry = {"when": " and ".join(cond)}
        whens.add(entry["when"])
        for f, x in zip(key_fields, kexpr):
            entry[f] = x
        if c in naming and st is not None:
            pass
        elif watch is not None and c not in wclasses:
            pass                                         # (another stream naming them: their state as it was)
        elif watch is not None and sf:
            entry["state"] = sf_expr
        elif sf and c in ends and ends[c]:
            entry["state"] = f"set({lit(kn)})"
            end_words.append(kn)
        elif sf and endf and endf_expr and c in own and (cls_rows.get(c) or {}).get(endf["path"], 0) >= 0.5:
            end_words[:] = [endf_word]
            entry["state"] = f"{lit(endf_word)} if {endf_expr} == {lit(endf['value'])} else {sf_expr}"
        elif sf:
            entry["state"] = sf_expr
        elif st is not None:
            s = inf.COARSE.get(c, c)
            states_used[s] = kn
            entry["state"] = f"set({lit(kn)})"
        present = cls_rows.get(c) or {}
        for path, e, fname in attrs:
            if present.get(path, 0) >= 0.5:
                entry[fname] = e
        makes = c in watch["makes"] or any(wgroups.get(x) == wgroups[c] for x in watch["makes"] if x in wgroups) \
            if watch is not None and c in wgroups else watch is not None and c in watch["makes"]
        if makes and watch["make"] not in cond:
            mk, i = watch["make_word"], 2
            while mk in taken_names:
                mk, i = f"{watch['make_word']}-{i}", i + 1
            taken_names.add(mk)
            kinds.append((mk, {**entry, "when": f"{entry['when']} and {watch['make']}"}))
            whens.add(kinds[-1][1]["when"])
            if not sf and len(set(wgroups.values())) <= 1:   # (the rest of the kind: changes of an object it made,
                entry = {k_: v_ for k_, v_ in entry.items() if k_ != "state"}   # in the state its making gave it;
            #  where the watch's kinds are several states of their lives (a pod pending, then running) each keeps its own)
        kinds.append((kn, entry))
        fam = inf.LABELS.get(c, (c, ()))[0]
        if fam not in used_fams:
            used_fams.append(fam)
    if not kinds:
        return None
    fields: dict = {f: None for f in key_fields}          # (any type: an id may be a number or a text)
    values, finished = None, []
    if st is not None:
        if sf:
            values = _order(st) + [w for w in end_words if w not in _order(st)]
            finished = end_words or list(st["finished"])      # (an end of their own: their only finished state)
        else:
            renamed = {k: states_used[k] for k in states_used}
            o = [renamed[x] for x in _order(st) if x in renamed]
            values = o + [v for v in states_used.values() if v not in o]
            finished = [renamed[x] for x in st["finished"] if x in renamed]
            if watch is not None:                        # (the watch's end: their end, whatever else seemed to be)
                values += [w for w in end_words if w not in values]
                finished = list(end_words)
        if values:
            fields["state"] = {"values": values}
    for path, e, fname in attrs:
        if any(fname in k for _, k in kinds):
            fields[fname] = field_type(rows, set(order), path, closed=not (SATURATED and path in changing)) \
                if TYPES else None
    query = " or ".join(f"({' and '.join(_conditions_fam(f))})" for f in used_fams)
    name = name_of(p, keyp[0], order)
    body = {"description": f"inferred from the record by modelling2's programs (no AI): objects keyed by "
                           f"{' + '.join(keyp[:arity])}", "query": query,
            "key": key_fields if arity > 1 else key_fields[0], "fields": fields,
            "events": {k: v for k, v in kinds}}
    if ENDS and values and finished:
        body["finished"] = [w for w in finished if w in values]
        if not body["finished"]:
            body.pop("finished")
    # (its finished states are left to the record, which shows them: declared, the model would have to say why its
    # items wait in its first state, check's wait-unexplained; they are said on the candidate, ``finished``)
    text = yaml.safe_dump(body, sort_keys=False, width=200, allow_unicode=True)
    ident = hashlib.sha256(f"{inf.LABELS.get(order[0], (order[0],))[0]}|{keyp[0]}".encode()).hexdigest()[:10]
    return {"id": ident, "name": name, "yaml": text, "key": keyp[:arity], "families": used_fams,
            "kinds": [k for k, _ in kinds], "classes": order, "states": values or [], "state_field": sf,
            "fields": [f for f in fields if f not in key_fields], "variant": variant, "ended": bool(end_words),
            "watch": watch is not None,
            "paths": {**{p: f for p, _, f in attrs if f in fields},
                      **{k: f for k, f in zip(classes[order[0]]["key"][:arity], key_fields)}}}


WATCH = True                # a watch's word for its objects' end drafted as their end before any is seen (``_watch_kinds``)


def _disjoint(a: list[str], b: list[str]) -> bool:
    """Two kinds' when:s can never both hold: one says a field is a value the other says it is not."""
    eq = {}
    for x in a:
        m = re.fullmatch(r"(.+?) == (.+)", x)
        if m:
            eq[m.group(1)] = m.group(2)
    for x in b:
        m = re.fullmatch(r"(.+?) == (.+)", x)
        if m and m.group(1) in eq and eq[m.group(1)] != m.group(2):
            return True
        m = re.fullmatch(r"(.+?) not in \[(.*)\]", x)
        if m and m.group(1) in eq and eq[m.group(1)] in [y.strip() for y in m.group(2).split(",")]:
            return True
    return False


def _watch_kinds(p, order, classes, cls_rows, all_classes, own, arity, key_fields, taken) -> dict | None:
    """The end of a watch's objects (``p["watch"]``, ``infer.watch_of``) as a kind of event of its own, its word's
    (an end state), the when: the objects' own kinds of the watch share and the word; and what their making's kinds
    say (``make``: its condition; ``makes``: the kinds holding it). None when it cannot be said, or would take another
    of the materialization's kinds' events."""
    w = p.get("watch")
    if not w:
        return None
    wexpr = expr_of(w["path"])
    if wexpr is None or "each(" in wexpr:
        return None
    mine = [c for c in order if c in own and classes[c].get("via") != "reference"
            and (cls_rows.get(c) or {}).get(w["path"], 0) >= 0.5 and len(classes[c]["key"]) >= arity]
    if not mine:
        return None
    conds = [_conditions(c, all_classes, frozenset(p["attributes"])) for c in mine]
    if any(x is None for x in conds):
        return None
    end_c = f"{wexpr} == {lit(w['delete'])}"
    verbs = {f"{wexpr} == {lit(v)}" for v in w.get("seen") or ()} | {end_c}
    common = [x for x in conds[0] if all(x in c_ for c_ in conds[1:]) and x not in verbs
              and not x.startswith(f"{wexpr} not in ")]
    for c in order:                       # (the materialization's other kinds of the same stream: never taken from them)
        if c in mine:
            continue
        other = _conditions(c, all_classes, frozenset(p["attributes"]))
        if other is None or not _disjoint(common, other):
            return None
    kexpr = [expr_of(k) for k in classes[mine[0]]["key"][:arity]]
    if any(x is None or "each(" in x for x in kexpr):
        return None
    end = slug(w["delete"]) or "ended"
    kn, i = end, 2
    while kn in taken:
        kn, i = f"{end}-{i}", i + 1
    taken.add(kn)
    entry = {"when": " and ".join(common + [end_c])}
    for f_, x in zip(key_fields, kexpr):
        entry[f_] = x
    entry["state"] = f"set({lit(end)})"
    fams = []
    for c in mine:
        fam = inf.LABELS.get(c, (c, ()))[0]
        if fam not in fams:
            fams.append(fam)
    seen = {f"{wexpr} == {lit(v)}" for v in w.get("seen") or ()} | {f"{wexpr} == {lit(w[r])}" for r in ("create", "update", "delete")}

    def verb(x: str) -> bool:
        return x in seen or x.startswith(f"{wexpr} not in ")
    return {"kinds": [(kn, entry)], "classes": set(mine), "said": {end_c}, "end": end, "families": fams,
            "path": w["path"], "verb": verb,
            "make": f"{wexpr} == {lit(w['create'])}", "make_word": slug(w["create"]) or "made",
            "makes": set(w.get("makes") or ()) & set(mine)}


# the cardinality step 4 measured of a link, where its test counted it (else left to the item index's count of its
# links once written: docs/proposals/associations.md section 4, never assumed from the test that found it)
MEASURED = {"parent": "N:1", "1:1": "1:1"}


def related(text: str, links: list[dict]) -> str:
    """A drafted materialization's YAML with its links to the model's materializations (``links``: each ``{field, to}``, the
    field of its own that holds the other's ids: a run's rollout named by its run, a step's run, a pod's node) said as
    relations (SPEC §5a, *Relations*: no precedence, only that the field names the other's items), each an association
    stamped inferred (invariant 11; docs/proposals/associations.md section 4): its role in words, its cardinality where
    step 4 counted it (a part of its key: N:1; one object each: 1:1), and, for events about objects of both kinds
    (``relation: overlap``, ``from``: their type), made from those events, with no field."""
    if not links:
        return text
    from ..structural import PENDING
    body = yaml.safe_load(text)
    rel = body.setdefault("relations", {})
    fields = body.get("fields") or {}
    for x in links:
        if x.get("relation") == "overlap" and x.get("from"):
            name = re.sub(r"[^a-z0-9_-]", "_", str(x["to"]).lower()).strip("_-") or "named"
            name = name if name[0].isalpha() else f"n_{name}"
            if name in fields or name in rel:
                name = f"{name}_named"
            if name not in rel:
                rel[name] = {"materialization": x["to"], "role": "named with", "from": x["from"], "inferred": PENDING}
            continue
        if x["field"] in fields and x["field"] not in rel:
            if TYPES:                                           # (a relation's field holds its links: no type of its own)
                fields[x["field"]] = None
            for ev in (body.get("events") or {}).values():       # (its links text: an id may be a number)
                if isinstance(ev, dict) and isinstance(ev.get(x["field"]), str):
                    ev[x["field"]] = texted(ev[x["field"]])
            r = {"materialization": x["to"], "precedence": False, "inferred": PENDING}
            card = MEASURED.get(x.get("relation")) or ("1:1" if "(1:1)" in str(x.get("why") or "")
                                                       or "one each" in str(x.get("why") or "") else None)
            if card:
                r["cardinality"] = card
            rel[x["field"]] = r
    if not rel:
        body.pop("relations")
    return yaml.safe_dump(body, sort_keys=False, width=200, allow_unicode=True)


def _conditions_fam(fam: str) -> list[str]:
    src, typ = inf.FAM_ST.get(fam, (None, None))
    return [f"source == {lit(src)}" if src else "source == null", f"type == {lit(typ)}" if typ else "type == null"]


def presence(rows: list[dict], cls_of_row: list) -> dict:
    """Each class's share of rows having each path."""
    n, have = Counter(), {}
    for i, r in enumerate(rows):
        c = cls_of_row[i]
        if c is None:
            continue
        n[c] += 1
        h = have.setdefault(c, Counter())
        h.update(r.keys())
    return {c: {k: v / n[c] for k, v in h.items()} for c, h in have.items()}


def validate(kind, evs: list[dict], target_ids: set, state_path: str | None = None, held: bool = False,
             flat_of: dict | None = None) -> dict:
    """The drafted materialization held against the sample's events, as the workbench reviews a draft: ``fitness`` (the
    share of the target events it takes with a key), ``violations`` (no key, refused, rare transitions, splits, and
    merges: a field it folds by ``first`` given two values in one object), its objects and events. With ``held``, also
    its ``score`` (``held_out``) on the events of its families: fitted on the sample's earlier events, scored on its
    later ones, which the fit never saw; ``state_path``: the field its states are read from, when it has one;
    ``flat_of``: the events' flattened values by id, kept across the variants of one candidate."""
    from ...spec import workbench as wb
    items, by_key, took, remainder, unkeyed = wb.fold_all(kind, evs)
    lives = wb.lifecycles(kind, list(items.values()))
    res = wb.residual(kind, items, by_key, took, remainder, unkeyed, lives)
    keyed = {e["id"] for es in by_key.values() for e in es}
    hit = len(target_ids & keyed)
    v = {k: int(res[k]["count"]) for k in ("no_key", "refused", "contradictions", "splits", "merges")}
    out = {"fitness": round(hit / max(1, len(target_ids)), 4), "violations": sum(v.values()), "by": v,
           "items": len(items), "events": len(keyed), "target": len(target_ids)}
    if held:
        out["score"] = held_out(kind, evs, by_key, took, items, state_path, flat_of)
    return out


def stream(evs: list[dict], by_key: dict, took: dict, items: dict, flat_of: dict | None = None) -> tuple[list[tuple], set]:
    """The events as ``score.code`` reads them under a folded materialization: each its time, its object (its first key;
    None when the materialization does not take it), its kind of event, the object's state after it, its values; and the
    fields that name the objects (their values the key's, or a part of it, in nine events of ten that hold them)."""
    from . import flat
    key_of: dict = {}
    for k, es in by_key.items():
        for e in es:
            key_of.setdefault(e["id"], k)
    after = {m["event"]: m["to"] for it in items.values() for m in it.moves}
    out, state = [], {}
    held, named = Counter(), Counter()
    for e in sorted(evs, key=lambda e: (e.get("time") or 0.0, e.get("seq") or 0)):
        k = key_of.get(e["id"])
        kn = took.get(e["id"]) or f"{e.get('source')}/{e.get('type')}"
        if k is not None and e["id"] in after:
            state[k] = after[e["id"]]
        vals = flat_of.get(e["id"]) if flat_of is not None else None
        if vals is None:
            vals = {p: str(x) for p, x in tp.derive(flat.flatten(e), tp.ACTIVE).items()
                    if not isinstance(x, tuple)}
            if flat_of is not None:
                flat_of[e["id"]] = vals
        if k is not None:
            parts = set(str(k).split("/")) | {str(k)}
            for p, x in vals.items():
                held[p] += 1
                named[p] += x in parts
        # (an object the materialization gives no state is in none: its kinds of event are predicted with nothing of its life)
        out.append((float(e.get("time") or 0.0), k, kn, state.get(k, "") if k is not None else None, vals))
    return out, {p for p, n in named.items() if n >= 0.9 * held[p]}


def held_out(kind, evs, by_key, took, items, state_path=None, flat_of: dict | None = None) -> dict:
    """The materialization's score on held-out time (``score.code``): its bits an event scored, the same events' bits left
    unexplained (raw), its prior, what it saves an event over raw, and the constraints counted on them."""
    from . import score as sc
    st, keys = stream(evs, by_key, took, items, flat_of)
    got = sc.code(st, key_fields=keys, state_field=state_path)
    n = max(1, got["events"])
    nfields = len({f for x in st[:: max(1, len(st) // 500)] for f in x[4]})
    # (states read from the kinds of event are the kinds: nothing more to write down; a state field is a field named,
    # its values states)
    named = len([f for f in kind.declared or {} if f != "state"]) + (state_path is not None)
    pri = sc.prior(1, len(kind.kinds), named, len(kind.states or []) if state_path else 0, len({x[2] for x in st}),
                   nfields)
    return {"events": got["events"], "objects": got["objects"], "bits": round(got["bits"], 1),
            "raw": round(got["raw"], 1), "prior": round(pri, 1), "per_event": round(got["bits"] / n, 3),
            "saved": round((got["raw"] - got["bits"] - pri) / n, 3), "constraints": got["constraints"],
            "parts": got["parts"], "evidence": sc.evidence(st, keys)}
