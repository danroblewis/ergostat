"""The validation gate for the solver's terms (ergostat/layout/gate.py): deterministic splits, the metrics, the
status transitions (a passing gate validates, never admits; only the owner admits), and the generated index."""

from __future__ import annotations

import json

import pytest

from ergostat.layout import gate


@pytest.fixture
def status_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "STATUS_DIR", tmp_path)
    return tmp_path


def test_split_is_deterministic_and_disjoint():
    ids = [f"img{i}" for i in range(200)]
    a = gate.split(ids, 0.3, "m1")
    assert a == gate.split(reversed(ids), 0.3, "m1")
    tr, te = a
    assert not set(tr) & set(te) and len(tr) + len(te) == 200 and 40 < len(te) < 80
    assert gate.split(ids, 0.3, "m2") != a


def test_metrics():
    assert gate.kendall_tau([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1)
    assert gate.kendall_tau([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1)
    assert gate.auc([2, 3], [0, 1]) == pytest.approx(1)
    assert gate.auc([1], [1]) == pytest.approx(0.5)
    assert gate.pearson([1, 2, 3], [2, 4, 6]) == pytest.approx(1)
    assert gate.information_gain([0.5, 0.5], [0.25, 0.25]) == pytest.approx(1)
    assert gate.nss([0, 0, 0, 10], [3]) > 1


def _gate():
    return gate.Gate(term="m9.example", module="M2", currency="F", level="page", metric="tau", baseline="reading order",
                     ceiling="split half", dataset=gate.Dataset("UEyes", "CC BY 4.0", True))


def test_a_passing_gate_validates_and_never_admits(status_dir):
    g = _gate()
    r = g.score(model=[0.6 + 0.01 * (i % 3) for i in range(30)], baseline=[0.3] * 30, ceiling=[0.9] * 30)
    assert r.passed and 0 < r.normalised < 1
    gate.save(gate.new_record("m9.example", "M2", "F", "page"))
    rec = g.record(r, fitted="test", now="2026-12-06")
    assert rec["status"] == "component-validated"
    assert rec["provenance"]["dataset"] == "UEyes" and rec["provenance"]["shippable"] is True
    assert json.loads((status_dir / "m9.example.json").read_text())["status"] == "component-validated"
    with pytest.raises(AssertionError):
        gate.set_status("m9.example", "admitted", by="agent", why="no")
    assert gate.set_status("m9.example", "admitted", by="owner", why="seen")["status"] == "admitted"
    assert "| UEyes |" in g.card(r)


def test_a_term_whose_data_cover_one_screen_stays_proposed_however_well_it_passes(status_dir):
    """The owner, 2026-12-06: a gate on single screenshots says nothing of a page taller than a screen."""
    g = _gate()
    r = g.score(model=[0.6 + 0.01 * (i % 3) for i in range(30)], baseline=[0.3] * 30)
    rec = gate.new_record("m9.example", "M2", "F", "page")
    rec["scope"] = {"screens": "one", "says": "single screenshots"}
    gate.save(rec)
    rec = g.record(r, fitted="test", now="2026-12-06")
    assert r.passed and rec["gate"]["passed"] and rec["status"] == "proposed"


def test_the_eye_terms_validated_on_one_screen_are_proposed():
    for term in ("m1.glance", "m1.prior", "m2.ttff", "m2.reach", "m3.find-off"):
        rec = gate.load(term)
        assert rec["status"] == "proposed" and rec["scope"]["screens"] == "one", term
        assert rec["history"][-1]["to"] == "proposed"


def test_a_failing_gate_stays_proposed_and_a_bad_transfer_fails_it(status_dir):
    g = _gate()
    r = g.score(model=[0.3] * 30, baseline=[0.3] * 30)
    assert not r.passed
    assert g.record(r, now="2026-12-06")["status"] == "proposed"
    g2 = _gate()
    r2 = g2.score(model=[0.6 + 0.01 * (i % 3) for i in range(30)], baseline=[0.3] * 30)
    g2.transfer(gate.Dataset("FiWI", "unstated", False), model=[0.1] * 10, baseline=[0.3] * 10)
    assert g2.record(r2, now="2026-12-06")["status"] == "proposed"


def test_sync_imports_every_status_file(status_dir):
    gate.save(gate.new_record("m1.prior", "M1", "E", "page"))
    gate.save(gate.new_record("waste", "M7", "C", "row", status="admitted", placeholder=True))
    text = gate.sync().read_text()
    assert 'import s_m1_prior from "./m1.prior.json";' in text and '"waste": s_waste as StatusRecord' in text


def test_the_repository_status_files_are_well_formed():
    recs = gate.all_records() if gate.STATUS_DIR.exists() else []
    assert recs
    for r in recs:
        assert r["status"] in gate.STATUSES and r["module"] in gate.MODULES and r["currency"] in gate.CURRENCIES
        assert r["level"] in gate.LEVELS
        if not r["placeholder"]:
            assert r["status"] != "admitted" or any(h["by"] == "owner" for h in r["history"]), r["id"]
