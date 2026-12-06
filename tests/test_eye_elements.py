"""The element-level eye-data loaders (scripts/eye_elements.py), on small synthetic files in each dataset's own format:
a fixation is assigned to the smallest element that holds it (a polygon's inside), else the nearest within the
margin, else none; MASSVIS's element names become ergostat's roles; UEyes' screen fractions become image pixels by
the display's scale-to-fit; the summary gives each role's share of fixations and of first fixations."""

from __future__ import annotations

import importlib.util
import json
import struct
import zlib
from pathlib import Path

spec = importlib.util.spec_from_file_location("eye_elements", Path(__file__).resolve().parent.parent / "scripts" / "eye_elements.py")
ee = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ee)


def png(path: Path, w: int, h: int) -> None:
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b""))


def test_a_fixation_goes_to_the_smallest_element_that_holds_it():
    els = [{"id": "big", "box": [0, 0, 100, 100]}, {"id": "small", "box": [10, 10, 20, 20]},
           {"id": "tri", "box": [50, 50, 40, 40], "poly": [[50, 50], [90, 50], [50, 90]]}]
    assert ee.assign(15, 15, els) == "small"
    assert ee.assign(60, 60, els) == "tri"
    assert ee.assign(85, 85, els) == "big"            # (inside the triangle's box, outside the triangle)
    assert ee.assign(130, 50, els) is None
    assert ee.assign(110, 50, els, margin=12) == "big"


def test_massvis_names_become_roles():
    assert ee.massvis_role("text (title)") == "title"
    assert ee.massvis_role("text (axis label)") == "label"
    assert ee.massvis_role("data (bars - 3d)") == "bar"
    assert ee.massvis_role("data (line)") == "line"
    assert ee.massvis_role("legend") == "legend"
    assert ee.massvis_role("object (pictogram - car)") == "mark"


def test_massvis_loads_polygons_and_both_phases(tmp_path):
    (tmp_path / "elementLabels").mkdir()
    (tmp_path / "elementLabels" / "v1").write_text("1, text (title), 0, 0\n1, text (title), 100, 0\n1, text (title), 100, 20\n1, text (title), 0, 20\n"
                                                   "2, data (bars), 0, 40\n2, data (bars), 50, 40\n2, data (bars), 50, 140\n2, data (bars), 0, 140\n")
    for phase, rows in (("enc", "1, 50, 10, 200\n2, 20, 100, 300\n3, 300, 300, 100\n"), ("rec", "1, 30, 90, 150\n")):
        d = tmp_path / "fixationsByVis" / "v1" / phase
        d.mkdir(parents=True)
        (d / "abc.csv").write_text(rows)
    [r] = list(ee.load_massvis(str(tmp_path)))
    assert r["shippable"] is False and "research" in r["licence"]
    assert {e["role"] for e in r["elements"]} == {"title", "bar"}
    enc = next(v for v in r["viewers"] if v["phase"] == "enc")
    assert [f[4] for f in enc["fix"]] == ["p1", "p2", None] and [f[0] for f in enc["fix"]] == [0, 200, 500]
    out = tmp_path / "o.jsonl"
    out.write_text(json.dumps(r) + "\n")
    s = ee.summary(str(out))
    assert s["by role"]["title"]["first"] == 0.5 and s["on no element"] == 0.25


def test_ueyes_maps_screen_fractions_to_image_pixels(tmp_path):
    png(tmp_path / "a.png", 960, 1200)                  # (shown at full height, centred: 480 px of margin each side)
    (tmp_path / "seg.jsonl").write_text(json.dumps({"image": "a.png", "parts": [{"kind": "text", "s": "Revenue", "x": 0, "y": 0, "w": 200, "h": 30},
                                                                                 {"kind": "text", "s": "1,204", "x": 400, "y": 600, "w": 80, "h": 30}]}) + "\n")
    (tmp_path / "fix.json").write_text(json.dumps([["a.png", "p1", 1, 0.1, 0.2, 0.3, 0.0125, 0.0],
                                                    ["a.png", "p1", 2, 0.4, 0.3, (480 + 440) / 1920, 615 / 1200, 0.0],
                                                    ["a.png", "p1", 3, 0.8, 0.2, 0.1, 0.5, 0.0]]))
    [r] = list(ee.load_ueyes(str(tmp_path), str(tmp_path / "fix.json"), str(tmp_path / "seg.jsonl")))
    assert r["size"] == [960, 1200] and r["shippable"]
    assert [e["role"] for e in r["elements"]] == ["label", "number"]
    fix = r["viewers"][0]["fix"]
    assert fix[0][2] == 96.0 and fix[0][4] == "e0"      # (0.3 of 1920 = 576, less 480)
    assert fix[1][4] == "e1"
    assert len(fix) == 2                                # (the third is off the image, in the margin)
