# One Inbox decision per item

Status: **proposal for the owner (2026-12-06); not built.** From the at-work comment-ledger pilot (index:
[at-work.md](at-work.md)).

## The job

A review round brings 67 comments that need the owner's disposition: accept, reject with a reason, or partly accept.
Each is a decision about one item. Today the Inbox shows one entry, "Decide the undecided comments…", and the owner
goes to the spreadsheet to make the 67 decisions there. The Inbox, which is meant to be where decisions are answered on
the page, is bypassed.

## The gap

- A `person` block's ask is one entry per `person.asked` (`ergostat/inbox/entries.py`, the `person` kind, read through
  `materializations.asks`), with the single verb `done`. It is about the block, not about any one item.
- A person block may already declare `takes:` (it shares `MACHINE_COMMON`, `ergostat/spec/compile.py`). Its leases,
  however, do not become Inbox entries, and the materialization's transitions out of the taken state are not offered as
  verbs.
- With no per-item entries, there is nothing to answer an item at a time, nothing to count per item, and no age per
  item. The goal on the undecided stock cannot say which comment holds it.

## Design

A person block with `takes:` puts **one Inbox entry per item it holds**:

```yaml
blocks:
  owner-disposes:
    type: person
    ask: "Disposition for {item}"
    takes: {materialization: comment, at: triaged, to: [agreed, rejected, partly]}
    batch: 10              # at most this many entries at once; the rest wait their turn (by takes.order)
```

- Entry kind `person-item`, id `person/BLOCK/ITEM`. Its subject is the item, its link goes to the item's page, and its
  verbs are the `to:` states, labelled as in the materialization. A verb may ask for a short reason, `reason: required` on
  `rejected`. The reason is the owner's own text and goes in the record only if the owner types it.
- Answering one records the item's transition, as the CSV collector does today, and releases the lease. The answer is
  an ordinary event, so a disposition made in the Inbox and one made in the spreadsheet fold the same way.
- `batch:` bounds what the Inbox shows, so 300 comments do not bury every other decision. The C12 Decisions component's
  "alike requests folded" already groups them under one heading with a count.
- Evidence on the entry is what the model has: section, reviewer, duplicates, the linker's confidence. The comment's
  text is not in the record; the entry shows it through the local-text panel
  ([local-text-reference.md](local-text-reference.md)) when that exists, and until then a link to the file and anchor.
- The blanket `person.asked` stays for person blocks without `takes:`.

This needs no new component. The entries are rows for C12, which is already repeated per row (`repeat: row`).

## Alternatives

- **Keep deciding in the spreadsheet** and let the collector fold it. This works today and stays supported, but the
  Inbox then says "1 decision" when 67 wait. That contradicts "the Inbox says what waits on the owner".
- **An `ask` per item from a resident** (`{"ask": {"item": ...}}` lines already exist in `ergostat/resident/wrapper.py`).
  That costs an AI turn for what is a plain lease.

## What it would make worse

- A large Inbox. `batch:` and folding hold it down, but the owner may still feel 67 entries as pressure that one entry
  hid. That pressure is real work, though, not noise.
- Two places to decide (Inbox and spreadsheet) can race. Last event wins, and a second answer to an answered entry is
  refused with "already decided in the sheet at 10:42".
