"""Minimal, standard-library .docx and .xlsx reading and writing for the work simulator.

Writing makes small but valid Office files (Word and LibreOffice open them): a .docx of headings, paragraphs and
tables shaped like the FedRAMP SSP Appendix A control tables, with optional Word comments anchored to a cell's text;
a one-sheet .xlsx with inline strings. Reading handles both what this module writes and the real templates
(shared strings, comments.xml), which is the part a real collector would need.
"""
from __future__ import annotations

import re
import zipfile
from xml.sax.saxutils import escape

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

CT_DOCX = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>"""
RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>"""
DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>
</Relationships>"""


def _run(text: str, bold: bool = False) -> str:
    rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _para(text: str, bold: bool = False, comments: list[int] | None = None, style: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    if not comments:
        return f"<w:p>{ppr}{_run(text, bold)}</w:p>"
    starts = "".join(f'<w:commentRangeStart w:id="{c}"/>' for c in comments)
    ends = "".join(f'<w:commentRangeEnd w:id="{c}"/><w:r><w:commentReference w:id="{c}"/></w:r>' for c in comments)
    return f"<w:p>{ppr}{starts}{_run(text, bold)}{ends}</w:p>"


def write_docx(path: str, blocks: list[dict], comments: list[dict] | None = None, title: str = "") -> None:
    """blocks: {"h": text, "level": n} | {"p": text, "anchor": a} | {"table": [[cell, ...], ...], "anchors": [[a,...]]}.
    comments: {"id", "author", "date", "text", "anchor"}; a comment attaches to the paragraph or cell whose anchor
    matches. Anchors are not written into the file (real documents have none); they only place comments."""
    comments = comments or []
    by_anchor: dict[str, list[int]] = {}
    for c in comments:
        by_anchor.setdefault(c["anchor"], []).append(int(c["id"]))
    body = []
    for b in blocks:
        if "h" in b:
            body.append(_para(b["h"], bold=True, style=f"Heading{b.get('level', 1)}", comments=by_anchor.get(b.get("anchor", ""))))
        elif "p" in b:
            body.append(_para(b["p"], comments=by_anchor.get(b.get("anchor", ""))))
        elif "table" in b:
            rows = []
            anchors = b.get("anchors") or [[""] * len(r) for r in b["table"]]
            for r, ar in zip(b["table"], anchors):
                cells = []
                for i, cell in enumerate(r):
                    a = ar[i] if i < len(ar) else ""
                    paras = cell.split("\n") if cell else [""]
                    inner = "".join(_para(t, bold=(i == 0 and len(r) > 1), comments=by_anchor.get(a) if j == 0 else None)
                                    for j, t in enumerate(paras))
                    cells.append(f'<w:tc><w:tcPr><w:tcW w:w="{2400 if (i == 0 and len(r) > 1) else 7000}" w:type="dxa"/></w:tcPr>{inner}</w:tc>')
                rows.append("<w:tr>" + "".join(cells) + "</w:tr>")
            body.append('<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="9400" w:type="dxa"/>'
                        '<w:tblBorders><w:top w:val="single" w:sz="4"/><w:left w:val="single" w:sz="4"/>'
                        '<w:bottom w:val="single" w:sz="4"/><w:right w:val="single" w:sz="4"/>'
                        '<w:insideH w:val="single" w:sz="4"/><w:insideV w:val="single" w:sz="4"/></w:tblBorders></w:tblPr>'
                        + "".join(rows) + "</w:tbl>")
            body.append("<w:p/>")
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{"".join(body)}<w:sectPr/></w:body></w:document>'
    cx = "".join(
        f'<w:comment w:id="{c["id"]}" w:author="{escape(c["author"])}" w:date="{c["date"]}" w:initials="{escape(c["author"][:2])}">'
        + "".join(_para(t) for t in c["text"].split("\n")) + "</w:comment>" for c in comments)
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{escape(title)}</dc:title></cp:coreProperties>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT_DOCX)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/_rels/document.xml.rels", DOC_RELS)
        z.writestr("word/document.xml", doc)
        z.writestr("word/comments.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:comments {W}>{cx}</w:comments>')
        z.writestr("docProps/core.xml", core)


def _text(xml: str) -> str:
    xml = re.sub(r"<w:tab/>", "\t", xml)
    xml = re.sub(r"</w:p>", "\n", xml)
    t = re.sub(r"<[^>]+>", "", xml)
    t = t.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")
    return "\n".join(s.strip() for s in t.strip().split("\n")).strip()


def read_docx(path: str) -> dict:
    """Return {"blocks": [{"kind": "p"|"table", ...}], "comments": [{id, author, date, text, para_index | cell}]}.
    Tables come back as rows of cell texts; each comment says which block (and table cell) its range starts in."""
    z = zipfile.ZipFile(path)
    x = z.read("word/document.xml").decode("utf-8")
    body = re.search(r"<w:body>(.*)</w:body>", x, re.S).group(1)
    blocks, where = [], {}
    for m in re.finditer(r"<w:tbl>.*?</w:tbl>|<w:p[ >].*?</w:p>|<w:p/>", body, re.S):
        chunk = m.group(0)
        if chunk.startswith("<w:tbl>"):
            rows = []
            for ri, r in enumerate(re.findall(r"<w:tr[ >].*?</w:tr>", chunk, re.S)):
                cells = re.findall(r"<w:tc>.*?</w:tc>", r, re.S)
                rows.append([_text(c) for c in cells])
                for ci, c in enumerate(cells):
                    for cid in re.findall(r'<w:commentRangeStart w:id="(\d+)"', c):
                        where[cid] = {"block": len(blocks), "row": ri, "col": ci}
            blocks.append({"kind": "table", "rows": rows})
        else:
            style = re.search(r'<w:pStyle w:val="([^"]+)"', chunk)
            for cid in re.findall(r'<w:commentRangeStart w:id="(\d+)"', chunk):
                where[cid] = {"block": len(blocks)}
            blocks.append({"kind": "p", "text": _text(chunk), "style": style.group(1) if style else ""})
    comments = []
    if "word/comments.xml" in z.namelist():
        cx = z.read("word/comments.xml").decode("utf-8")
        for m in re.finditer(r'<w:comment ([^>]*)>(.*?)</w:comment>', cx, re.S):
            attrs = dict(re.findall(r'w:(\w+)="([^"]*)"', m.group(1)))
            comments.append({"id": attrs.get("id"), "author": attrs.get("author", ""), "date": attrs.get("date", ""),
                             "text": _text(m.group(2)), **where.get(attrs.get("id"), {})})
    return {"blocks": blocks, "comments": comments}


CT_XLSX = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>"""


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def write_xlsx(path: str, sheet: str, rows: list[list]) -> None:
    out = []
    for ri, r in enumerate(rows, 1):
        cells = []
        for ci, v in enumerate(r):
            ref = f"{_col(ci)}{ri}"
            if v is None or v == "":
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>')
        out.append(f'<row r="{ri}">{"".join(cells)}</row>')
    ws = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          f'<sheetData>{"".join(out)}</sheetData></worksheet>')
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          f'<sheets><sheet name="{escape(sheet)}" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wbrels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT_XLSX)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", wbrels)
        z.writestr("xl/worksheets/sheet1.xml", ws)


def _unx(s: str) -> str:
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")


def read_xlsx(path: str, sheet: str | None = None) -> dict[str, list[list[str]]]:
    """Every sheet (or one) as rows of strings. Handles shared strings and inline strings."""
    z = zipfile.ZipFile(path)
    names = z.namelist()
    shared = []
    if "xl/sharedStrings.xml" in names:
        for si in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S):
            shared.append(_unx("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S))))
    wb = z.read("xl/workbook.xml").decode("utf-8")
    rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    target = {m[0]: m[1] for m in re.findall(r'Id="([^"]+)"[^>]*Target="([^"]+)"', rels)}
    target.update({m[1]: m[0] for m in re.findall(r'Target="([^"]+)"[^>]*Id="([^"]+)"', rels)})
    out = {}
    for name, rid in re.findall(r'<sheet [^>]*name="([^"]+)"[^>]*r:id="([^"]+)"', wb):
        name = _unx(name)
        if sheet and name != sheet:
            continue
        t = target.get(rid, "")
        part = "xl/" + t.lstrip("/").removeprefix("xl/")
        x = z.read(part).decode("utf-8")
        rows = []
        for r in re.findall(r"<row[^>]*>(.*?)</row>", x, re.S):
            row: dict[int, str] = {}
            for c in re.finditer(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', r, re.S):
                col = 0
                for ch in c.group(1):
                    col = col * 26 + ord(ch) - 64
                attrs, inner = c.group(2), c.group(3) or ""
                if 't="s"' in attrs:
                    v = re.search(r"<v>(.*?)</v>", inner)
                    val = shared[int(v.group(1))] if v else ""
                elif 't="inlineStr"' in attrs:
                    val = _unx("".join(re.findall(r"<t[^>]*>(.*?)</t>", inner, re.S)))
                else:
                    v = re.search(r"<v>(.*?)</v>", inner)
                    val = v.group(1) if v else ""
                row[col - 1] = val
            rows.append([row.get(i, "") for i in range(max(row) + 1)] if row else [])
        out[name] = rows
    return out
