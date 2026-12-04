"""The marks inside the blocks on the page (docs/bible/proposals/block-symbols.md, the first build): the proposal's
zoo, examples/resident-integrator and examples/aws-sim drawn whole and as rows, each block's `data-mark` and
`data-source` as the server decided them, the two drawings agreeing, sub- and superscripts raised with no caret,
underscore or font-dependent glyph (in the page and in Export SVG), a hat drawn as a path, the name before the mark at
small zoom, the legend's lines, and no page errors."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.test_block_marks import ZOO_MARKS
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent.parent
BAD = set("^_̂ₚᵢₖ₀₁⁻¹")                # a caret, an underscore, a combining hat, Unicode sub- and superscripts


def serve(tmp_path_factory, name: str, src: Path, yaml: str = "ergostat.yaml"):
    d = tmp_path_factory.mktemp("marks") / name
    if src.is_dir():
        shutil.copytree(src, d, ignore=shutil.ignore_patterns("__pycache__", "state", "run"))
        if yaml != "ergostat.yaml":
            shutil.copy(d / yaml, d / "ergostat.yaml")
    else:
        d.mkdir()
        shutil.copy(src, d / "ergostat.yaml")
    p = Project(mdl.load(d))
    return web.serve(p, 0)


@pytest.fixture(scope="module")
def zoo(tmp_path_factory):
    server, url = serve(tmp_path_factory, "zoo", ROOT / "docs" / "bible" / "proposals" / "block-symbols" / "zoo.yaml")
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def resident(tmp_path_factory):
    server, url = serve(tmp_path_factory, "ri", ROOT / "examples" / "resident-integrator")
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def aws(tmp_path_factory):
    server, url = serve(tmp_path_factory, "aws", ROOT / "examples" / "aws-sim", "ergostat.example.yaml")
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def blocks_page(browser, url: str):
    pg = opened(browser, url + "/diagrams?view=blocks")
    pg.locator("svg.canvas.bd g.bd-node[data-id^='blk:']").first.wait_for(timeout=WAIT)
    pg.wait_for_timeout(500)
    return pg


def zoom_in(pg, times: int):
    for _ in range(times):
        pg.get_by_role("button", name="Zoom in").first.click()
    pg.wait_for_timeout(300)


def drawn_marks(pg) -> dict[str, tuple[str, str]]:
    return pg.evaluate("""() => Object.fromEntries([...document.querySelectorAll("svg.canvas.bd g.bd-node[data-id^='blk:']")]
        .map((g) => { const m = g.querySelector('[data-mark]'); return [g.dataset.id.slice(4), m ? [m.dataset.mark, m.dataset.source] : null]; }))""")


def test_every_zoo_block_draws_its_mark_and_its_source(browser, zoo):
    pg = blocks_page(browser, zoo)
    got = drawn_marks(pg)
    for block, want in ZOO_MARKS.items():
        assert tuple(got[block]) == want, block
    # the sketches ported back, drawn from the corrected table; a sampler's switch where the empty box was
    for k in ("relay", "ideal-relay", "saturation", "cusum", "table"):
        assert pg.locator(f"svg.canvas.bd [data-sketch='{k}']").count() >= 1, k
    assert pg.locator("svg.canvas.bd g.bd-node[data-id^='smp:'] [data-sketch='switch']").count() == 1
    assert settled(pg) == []
    pg.close()


def test_the_maths_is_raised_never_written_with_a_caret_and_a_hat_is_a_path(browser, zoo):
    pg = blocks_page(browser, zoo)
    texts = pg.evaluate("""() => [...document.querySelectorAll("svg.canvas.bd g.bd-node[data-id^='blk:'] text")]
        .map((t) => t.textContent)""")
    assert not BAD & set("".join(texts)), [t for t in texts if BAD & set(t)]
    # K_p: K, then p shifted down and smaller; e^(−sτ): its exponent shifted up
    kp = pg.locator("g.bd-node[data-id='blk:pctl'] text.bd-math tspan")
    assert kp.nth(0).text_content() == "K" and float(kp.nth(1).get_attribute("dy")) > 0
    e = pg.locator("g.bd-node[data-id='blk:dl'] text.bd-math tspan")
    assert e.nth(0).text_content() == "e" and float(e.nth(1).get_attribute("dy")) < 0
    zoom_in(pg, 6)                                       # (a hat is placed where the browser put its letter)
    pg.locator("g.bd-node[data-id='blk:classifier'] path.bd-hat").wait_for(timeout=WAIT)
    assert settled(pg) == []
    pg.close()


def test_export_svg_keeps_the_marks_as_tspans_and_paths(browser, zoo):
    pg = blocks_page(browser, zoo)
    with pg.expect_download() as dl:
        pg.get_by_role("button", name="Export SVG").first.click()
    svg = Path(dl.value.path()).read_text()
    assert 'data-mark="Kp"' in svg and 'data-sketch="relay"' in svg and 'class="bd-hat"' in svg
    assert "data-zoom" not in svg.split(">", 1)[0]       # (saved at full size: the marks, not the names of small zoom)
    import re
    drawn_text = re.findall(r"<text[^>]*>(.*?)</text>", re.sub(r"<title>.*?</title>", "", svg, flags=re.S), flags=re.S)
    words = re.sub(r"<[^>]+>", "", "".join(drawn_text))      # what is drawn as text (not a hover, not the stylesheet)
    assert "f(·)" in words
    assert not BAD & set(words)
    pg.close()


def test_at_fit_the_name_is_drawn_before_the_mark_and_readable(browser, zoo):
    pg = blocks_page(browser, zoo)
    svg = pg.locator("svg.canvas.bd").first
    assert svg.get_attribute("data-zoom") in ("small", "tiny")          # the zoo at Fit is about 30 %
    name = pg.locator("g.bd-node[data-id='blk:classifier'] text.bd-zname")
    assert name.is_visible() and name.text_content() == "classifier"
    assert not pg.locator("g.bd-node[data-id='blk:classifier'] .bd-markg").first.is_visible()
    # readable: larger on the screen than it would be at the band's size
    size = pg.evaluate("""() => { const t = document.querySelector("g.bd-node[data-id='blk:classifier'] text.bd-zname");
        return t.getBoundingClientRect().height; }""")
    band = pg.evaluate("""() => document.querySelector("g.bd-node[data-id='blk:classifier'] text.bd-tier").getBoundingClientRect().height""")
    assert size > 1.5 * band
    for _ in range(12):                                                  # past 60 %: the marks, the names in the band
        if svg.get_attribute("data-zoom") is None:
            break
        zoom_in(pg, 1)
    assert svg.get_attribute("data-zoom") is None
    assert pg.locator("g.bd-node[data-id='blk:classifier'] .bd-markg").first.is_visible()
    assert not name.is_visible()
    assert settled(pg) == []
    pg.close()


def test_the_legend_has_a_line_for_each_mark_drawn(browser, zoo):
    pg = blocks_page(browser, zoo)
    pg.locator("details.legend-marks summary").click()
    lines = pg.evaluate("() => [...document.querySelectorAll('[data-legend-mark]')].map((x) => x.dataset.legendMark)")
    for k in ("f", "narrow", "Kp", "integral", "delay", "relay", "ideal-relay", "saturation", "cusum", "lookup", "sampler"):
        assert k in lines, k
    assert "resident" not in lines and "decision" not in lines          # only what the drawing has
    pg.close()


def test_the_row_draws_the_mark_the_system_view_draws(browser, zoo):
    pg = blocks_page(browser, zoo)
    system = drawn_marks(pg)
    pg.close()
    for goal, parts in (("queue-short", ("pctl", "lim", "dl", "server")), ("depth-ok", ("relay", "pump")),
                        ("errs-none", ("keep-errs-none", "classifier"))):
        pg = opened(browser, f"{zoo}/goals/{goal}")
        row = pg.locator(f"svg.lr[data-goal='{goal}']").first
        row.wait_for(timeout=WAIT)
        for b in parts:
            box = row.locator(f".lr-block[data-part='{b}']")
            if box.count():
                assert (box.get_attribute("data-mark"), box.get_attribute("data-source")) == tuple(system[b]), (goal, b)
        if goal == "queue-short":                         # a sign only on a linear mark: −K_p
            assert row.locator(".lr-block[data-part='pctl'] text.bd-math").first.text_content().startswith("−")
            assert row.locator("[data-sig='v-others']").count() == 1      # served2: another loop's valve, not d
        assert settled(pg) == []
        pg.close()


def test_the_resident_is_f_of_x_with_its_reset_and_its_word_beneath(browser, resident):
    pg = blocks_page(browser, resident)
    assert tuple(drawn_marks(pg)["integrator"]) == ("resident", "structural")
    assert pg.locator("g.bd-node[data-id='blk:integrator'] [data-reset]").count() == 1
    assert pg.locator("g.bd-node[data-id='blk:integrator'] .bd-word").text_content() == "integrate"
    assert settled(pg) == []
    pg.close()
    pg = opened(browser, f"{resident}/goals/ready-merged")
    box = pg.locator("svg.lr .lr-block[data-part='integrator']").first
    box.wait_for(timeout=WAIT)
    assert box.get_attribute("data-mark") == "resident" and box.locator("[data-reset]").count() == 1
    assert box.locator(".lr-fword").text_content() == "integrate"
    # the word inside its box: never wider than the box
    fits = pg.evaluate("""() => { const b = document.querySelector("svg.lr .lr-block[data-part='integrator']");
        const r = b.querySelector('rect').getBBox(), t = b.querySelector('.lr-fword').getBBox();
        return t.x >= r.x && t.x + t.width <= r.x + r.width; }""")
    assert fits
    assert settled(pg) == []
    pg.close()


def test_aws_sim_draws_a_mark_in_every_block(browser, aws):
    pg = blocks_page(browser, aws)
    got = drawn_marks(pg)
    assert got and all(v is not None for v in got.values()), [k for k, v in got.items() if v is None]
    assert settled(pg) == []
    pg.close()
