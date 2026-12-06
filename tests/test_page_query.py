"""The page's query (web/ui lib/pageQuery.ts): the page's `$slice` written out on the page, as modelquery/slices.py
writes it, so a name that is one of the model query's step words is quoted the same on both sides."""

from __future__ import annotations

import re
from pathlib import Path

from ergostat.modelquery.parse import STEPS

TS = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui" / "src" / "lib" / "pageQuery.ts"


def test_the_page_knows_the_step_words_the_parser_does():
    text = TS.read_text()
    m = re.search(r"STEP_WORDS = new Set\(\((.*?)\)\.split\(\" \"\)\)", text, re.S)
    assert m, "STEP_WORDS not found in pageQuery.ts"
    words = "".join(re.findall(r'"([^"]*)"', m.group(1))).split(" ")
    assert set(words) == set(STEPS), set(words) ^ set(STEPS)
