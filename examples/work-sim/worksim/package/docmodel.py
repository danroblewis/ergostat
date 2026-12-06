"""Anchors read back from a document's structure (no hidden ids: a real SSP has none), and edits in place.

SSP (.docx, Appendix A shape): "AC-7/Parameter AC-7(a)-1", "AC-7/Part a", "AC-2/Responsible Role", "AU-11/Part".
Policy (.docx, numbered headings): "§3.3" (the paragraph under heading 3.3).
POA&M / IIW (.xlsx): "V-003/Scheduled Completion Date", "fwl-db-replica-02/Authenticated Scan".
"""
from __future__ import annotations

import os
import re
import zipfile
from xml.sax.saxutils import escape

from ooxml import read_docx, read_xlsx, write_xlsx

HEAD = re.compile(r"^([A-Z]{2}-\d+(?:\(\d+\))?) (Control Summary Information|What is the solution)")


def _cell_anchor(ctl: str, text: str) -> tuple[str, str]:
    first, _, rest = text.partition("\n")
    for lab in ("Responsible Role", "Implementation Status", "Control Origination"):
        if first.startswith(lab):
            v = (first.split(":", 1)[1] if ":" in first else "").strip()
            return f"{ctl}/{lab}", (v + ("\n" + rest if rest else "")).strip()
    m = re.match(r"^(Parameter [^:]+):\s*(.*)$", first)
    if m:
        return f"{ctl}/{m.group(1)}", (m.group(2) + ("\n" + rest if rest else "")).strip()
    m = re.match(r"^(Part [a-z]+):\s*(.*)$", first)
    if m:
        return f"{ctl}/{m.group(1)}", (m.group(2) + ("\n" + rest if rest else "")).strip()
    return f"{ctl}/Part", text.strip()


def docx_anchors(path: str) -> dict:
    """anchor -> {"text", "loc": (block, row) or (block,)}, plus "comments": [... with "anchor"]."""
    d = read_docx(path)
    out, heading = {}, None
    for bi, b in enumerate(d["blocks"]):
        if b["kind"] == "table":
            if not b["rows"] or not b["rows"][0]:
                continue
            m = HEAD.match(b["rows"][0][0])
            if not m:
                continue
            for ri, r in enumerate(b["rows"][1:], 1):
                a, v = _cell_anchor(m.group(1), r[0] if r else "")
                out[a] = {"text": v, "loc": (bi, ri)}
        else:
            hm = re.match(r"^(\d+(?:\.\d+)*) ", b["text"]) if b.get("style", "").startswith("Heading") else None
            if hm:
                heading = hm.group(1)
            elif heading and b["text"] and f"§{heading}" not in out:
                out[f"§{heading}"] = {"text": b["text"], "loc": (bi,)}
    # comments, with the anchor they sit on
    rev = {v["loc"]: k for k, v in out.items()}
    comments = []
    for c in d["comments"]:
        loc = (c["block"], c["row"]) if "row" in c else (c.get("block"),)
        comments.append({**c, "anchor": rev.get(loc, "")})
    return {"anchors": out, "comments": comments}


def docx_set(path: str, anchor: str, new_text: str, out_path: str | None = None) -> None:
    """Replace the text at an anchor, keeping the label ("Part a:") and any comment marks on that cell or paragraph."""
    docx_set_many(path, {anchor: new_text}, out_path)


def docx_set_many(path: str, texts: dict, out_path: str | None = None) -> None:
    """Replace the text at several anchors in one pass (filling the real template's hundreds of tables one cell at a
    time would read the whole document for each)."""
    info = anchors(path)["anchors"]
    for anchor in texts:
        if anchor not in info:
            raise KeyError(f"no anchor {anchor!r}")
    z = zipfile.ZipFile(path)
    files = {n: z.read(n) for n in z.namelist()}
    x = files["word/document.xml"].decode("utf-8")
    body_m = re.search(r"<w:body>(.*)</w:body>", x, re.S)
    body = body_m.group(1)
    items = list(re.finditer(r"<w:tbl>.*?</w:tbl>|<w:p[ >].*?</w:p>|<w:p/>", body, re.S))
    by_item: dict = {}
    for anchor, t in texts.items():
        loc = info[anchor]["loc"]
        by_item.setdefault(loc[0], []).append((loc, t))
    out, last = [], 0
    for i in sorted(by_item):
        chunk = items[i].group(0)
        for loc, t in sorted(by_item[i], key=lambda e: -(e[0][1] if len(e[0]) > 1 else 0)):
            chunk = _set_in_chunk(chunk, loc, t)
        out.append(body[last:items[i].start()] + chunk)
        last = items[i].end()
    out.append(body[last:])
    x = x[:body_m.start(1)] + "".join(out) + x[body_m.end(1):]
    files["word/document.xml"] = x.encode("utf-8")
    with zipfile.ZipFile(out_path or path, "w", zipfile.ZIP_DEFLATED) as zo:
        for k, v in files.items():
            zo.writestr(k, v)


def _set_in_chunk(chunk: str, loc: tuple, new_text: str) -> str:

    def run(t):
        return f'<w:r><w:t xml:space="preserve">{escape(t)}</w:t></w:r>'

    def rebuild_para(p_xml: str, text: str) -> str:
        marks_s = "".join(re.findall(r'<w:commentRangeStart [^>]*/>', p_xml))
        marks_e = "".join(re.findall(r'<w:commentRangeEnd [^>]*/>', p_xml)) + "".join(
            re.findall(r"<w:r><w:commentReference [^>]*/></w:r>", p_xml))
        ppr = re.search(r"<w:pPr>.*?</w:pPr>", p_xml, re.S)
        return f"<w:p>{ppr.group(0) if ppr else ''}{marks_s}{run(text)}{marks_e}</w:p>"

    if len(loc) == 1:
        new_chunk = rebuild_para(chunk, new_text)
    else:
        rows = list(re.finditer(r"<w:tr[ >].*?</w:tr>", chunk, re.S))
        row = rows[loc[1]]
        cell = re.search(r"<w:tc>.*?</w:tc>", row.group(0), re.S)
        paras = re.findall(r"<w:p[ >].*?</w:p>|<w:p/>", cell.group(0), re.S)
        first_text = re.sub(r"<[^>]+>", "", paras[0]) if paras else ""
        label = ""
        m = re.match(r"^((?:Parameter [^:]+|Responsible Role|Part [a-z]+):)", first_text.strip())
        if m:
            label = m.group(1)
        tcpr = re.search(r"<w:tcPr>.*?</w:tcPr>", cell.group(0), re.S)
        if label.startswith("Part"):
            inner = rebuild_para(paras[0], label) + "".join(f"<w:p>{run(t)}</w:p>" for t in new_text.split("\n"))
        elif label:
            inner = rebuild_para(paras[0], f"{label} {new_text}")
        else:
            inner = rebuild_para(paras[0] if paras else "<w:p/>", new_text)
        new_cell = f"<w:tc>{tcpr.group(0) if tcpr else ''}{inner}</w:tc>"
        new_row = row.group(0)[:cell.start()] + new_cell + row.group(0)[cell.end():]
        new_chunk = chunk[:row.start()] + new_row + chunk[row.end():]
    return new_chunk


def xlsx_table(path: str, key_col: str) -> tuple[list[str], list[list[str]], int]:
    """Header row (the first row containing key_col), data rows below it, and the header's index."""
    sheets = read_xlsx(path)
    rows = next(iter(sheets.values()))
    for i, r in enumerate(rows):
        if key_col in [c.strip() for c in r]:
            return [c.strip() for c in r], rows[i + 1:], i
    raise KeyError(key_col)


def xlsx_anchors(path: str, key_col: str) -> dict:
    hdr, rows, _ = xlsx_table(path, key_col)
    k = hdr.index(key_col)
    out = {}
    for r in rows:
        if len(r) > k and r[k]:
            for i, c in enumerate(hdr):
                if c:
                    out[f"{r[k]}/{c}"] = {"text": r[i] if i < len(r) else ""}
    return {"anchors": out}


def xlsx_set(path: str, key_col: str, anchor: str, value: str, out_path: str | None = None) -> None:
    """Set a cell by "rowkey/Column"; a new rowkey appends a row (that is how a POA&M item is opened)."""
    sheets = read_xlsx(path)
    name, rows = next(iter(sheets.items()))
    hdr, data, hi = xlsx_table(path, key_col)
    rk, _, col = anchor.partition("/")
    if col not in hdr:
        raise KeyError(f"no column {col!r}")
    k, c = hdr.index(key_col), hdr.index(col)
    for r in rows[hi + 1:]:
        if len(r) > k and r[k] == rk:
            r.extend([""] * (len(hdr) - len(r)))
            r[c] = value
            break
    else:
        r = [""] * len(hdr)
        r[k], r[c] = rk, value
        rows.append(r)
    write_xlsx(out_path or path, name, rows)


_CACHE: dict = {}


def anchors(path: str) -> dict:
    """The anchors of a document, read again only when the file changed (the real template is large: reading it for
    every sensor pass and every check is most of a template-tier run). The result is shared: read it, don't change it."""
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    if key and key in _CACHE:
        return _CACHE[key]
    out = _anchors(path)
    if key:
        if len(_CACHE) > 64:
            _CACHE.clear()
        _CACHE[key] = out
    return out


def _anchors(path: str) -> dict:
    if path.endswith(".docx"):
        return docx_anchors(path)
    if "IIW" in path:
        return xlsx_anchors(path, "UNIQUE ASSET IDENTIFIER")
    return xlsx_anchors(path, "POAM ID")


def set_text(path: str, anchor: str, value: str) -> None:
    if path.endswith(".docx"):
        docx_set(path, anchor, value)
    elif "IIW" in path:
        xlsx_set(path, "UNIQUE ASSET IDENTIFIER", anchor, value)
    else:
        xlsx_set(path, "POAM ID", anchor, value)


def docx_add_comments(path: str, out_path: str, comments: list[dict]) -> None:
    """Copy a .docx adding Word comments ({id, author, date, text, anchor}) on the anchored cell's first paragraph or
    the anchored paragraph: the way a reviewer's marked-up copy arrives."""
    info = docx_anchors(path)["anchors"]
    z = zipfile.ZipFile(path)
    files = {n: z.read(n) for n in z.namelist()}
    x = files["word/document.xml"].decode("utf-8")
    body_m = re.search(r"<w:body>(.*)</w:body>", x, re.S)
    body = body_m.group(1)
    items = list(re.finditer(r"<w:tbl>.*?</w:tbl>|<w:p[ >].*?</w:p>|<w:p/>", body, re.S))
    edits = {}  # item index -> new chunk
    for c in comments:
        if c["anchor"] not in info:
            continue
        loc = info[c["anchor"]]["loc"]
        chunk = edits.get(loc[0], items[loc[0]].group(0))
        cid = c["id"]
        mark_s = f'<w:commentRangeStart w:id="{cid}"/>'
        mark_e = f'<w:commentRangeEnd w:id="{cid}"/><w:r><w:commentReference w:id="{cid}"/></w:r>'
        if len(loc) == 1:
            chunk = re.sub(r"^(<w:p[ >](?:<w:pPr>.*?</w:pPr>)?)", lambda m: m.group(1) + mark_s, chunk, count=1, flags=re.S)
            chunk = chunk[: chunk.rfind("</w:p>")] + mark_e + "</w:p>"
        else:
            rows = list(re.finditer(r"<w:tr[ >].*?</w:tr>", chunk, re.S))
            row = rows[loc[1]]
            r = row.group(0)
            p = re.search(r"<w:p[ >].*?</w:p>", r, re.S)
            ps = p.group(0)
            ps2 = re.sub(r"^(<w:p[ >](?:<w:pPr>.*?</w:pPr>)?)", lambda m: m.group(1) + mark_s, ps, count=1, flags=re.S)
            ps2 = ps2[: ps2.rfind("</w:p>")] + mark_e + "</w:p>"
            r2 = r[:p.start()] + ps2 + r[p.end():]
            chunk = chunk[:row.start()] + r2 + chunk[row.end():]
        edits[loc[0]] = chunk
    out_body, last = [], 0
    for i, it in enumerate(items):
        if i in edits:
            out_body.append(body[last:it.start()] + edits[i])
            last = it.end()
    out_body.append(body[last:])
    x = x[:body_m.start(1)] + "".join(out_body) + x[body_m.end(1):]
    files["word/document.xml"] = x.encode("utf-8")
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    cx = "".join(f'<w:comment w:id="{c["id"]}" w:author="{escape(c["author"])}" w:date="{c["date"]}" w:initials="RV">'
                 f'<w:p><w:r><w:t xml:space="preserve">{escape(c["text"])}</w:t></w:r></w:p></w:comment>' for c in comments)
    files["word/comments.xml"] = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:comments {W}>{cx}</w:comments>'.encode()
    # a real template has no comments part yet: name it in the content types and the document's relationships
    ct = files["[Content_Types].xml"].decode("utf-8")
    if "/word/comments.xml" not in ct:
        files["[Content_Types].xml"] = ct.replace("</Types>", '<Override PartName="/word/comments.xml" ContentType='
                                                  '"application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/></Types>').encode()
    rels = files.get("word/_rels/document.xml.rels", b"").decode("utf-8")
    if rels and "comments.xml" not in rels:
        files["word/_rels/document.xml.rels"] = rels.replace("</Relationships>", '<Relationship Id="rIdSimComments" Type='
                                                             '"http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" '
                                                             'Target="comments.xml"/></Relationships>').encode()
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zo:
        for k, v in files.items():
            zo.writestr(k, v)
