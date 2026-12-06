# A panel that shows local text by reference, without the text entering the record

Status: **proposal for the owner (2026-12-06); not built.** It adds a data source that a panel would call, so under
the Design Bible (§4.2) it stops for the owner. From the at-work comment-ledger pilot (index: [at-work.md](at-work.md)).

## The job

Some work's text must not be copied: a document under review, a comment matrix, a log with sensitive lines. The pilot
kept the record reference-only (ids, `file#row`, anchors, SHA-256 hashes) and passed a canary test (0 of 21 markers in
the home, the logs or VictoriaMetrics). That is the right default for the append-only record, where one leaked line
means wiping the whole home.

But then no page can show what a comment says, or the span a claim cites. To decide, the owner opens the spreadsheet.
That is the biggest usability gap the pilot found for "lineage at hand".

## The gap

- The Design Bible's S11 Document lists "a block's own files" as a producer, and notes that "the general `file:` source
  is not built" (docs/DESIGN-BIBLE.md, S11).
- Every source a panel can query (model, SQL, PromQL, events) reads ergostat's stores. Nothing resolves a reference
  against the owner's files at view time.

## Design

A **reference resolver**, declared in the model, and a document panel that uses it:

```yaml
references:
  comment:                                 # the kind of ref, as items carry it (data.ref: "matrix.xlsx#R42")
    run: python3 ledger/resolve.py {ref}   # prints the text, on this machine, read-only
    under: workspace/                      # the only folder it may read (the OS sandbox enforces it)
    most: 20000                            # characters returned
```

- On a page, a C8 Document panel names it: `rows: "model: item {item} | ref comment"`, a model-query step `ref`. The
  server runs the resolver when the page asks, and returns the text in that response only.
- **Never stored.** The text is not an event or a metric. It is not in the server's log or the query cache, and it is
  not in a saved dashboard's snapshot. The response is `Cache-Control: no-store`. A unit test proves it with a canary
  (resolve it, then grep the home, the logs and a VictoriaMetrics export).
- **Never given to an AI session** unless a block's `read:` already grants that folder. The resolver is a page
  feature, not a tool.
- The panel says where the text came from, small and grey: "from matrix.xlsx row 42 on this machine, not stored". If
  the file changed since the ref's hash was recorded, it says "changed since recorded" (the hash is already in the
  record).
- The verifier's "the promised text is at …" can then show both spans side by side with C8's existing `diff:`.

The Bible's addition is a source, not a component or a shape: the output is S11 Document, drawn by C8.

## Alternatives

- **Put the text in events.** No: it breaks the reference-only rule, and an append-only record cannot be scrubbed of
  one line.
- **A link that opens the file** (`file://…#R42`). It works today and is the fallback. Browsers rarely open an anchor
  inside a spreadsheet, though, and it leaves the page.
- **A separate, prunable text store.** That is a second store of work text to approve, back up and wipe. The resolver
  keeps the text where it already lives.

## What it would make worse

- It runs the owner's program at page view. It is sandboxed, read-only, time-limited and size-capped, but it is still
  code run by a GET. It should be a POST from the panel, refused for remote viewers.
- A remote or shared view of the page cannot show the text, and must say why ("only on the machine that has the
  files"), never show an error.
- Screenshots and browser history can hold the text. That is outside ergostat, and the panel should say so in its help.
