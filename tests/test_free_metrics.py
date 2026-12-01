"""A sensor's own metric samples (SPEC §6, *Metric samples*; NOTES.md 2026-12-01): Prometheus's text exposition format
and JSON lines parsed, written to the metrics store under their own names and labels (with project and
ergostat_sensor), read back by PromQL and listed by the Query page's suggestions; bounded (names, labels, values, the
rate, live series per sensor, a fault past the cap), never under a name the model's own metrics take (metric-clash).
Against this test process's own VictoriaMetrics (tests/conftest.py, ``vm``). No AI, no sleep."""

from __future__ import annotations

import json
import textwrap
import time
import uuid
from types import SimpleNamespace

import pytest

from ergostat import datasources
from ergostat import freemetrics as fm
from ergostat.cli.spec_cmds import clashes
from ergostat.daemons import proc as dproc
from ergostat.query.buckets import grid
from ergostat.spec import read
from ergostat.spec.engine import read_sensor
from ergostat.victoria import Victoria

# ---- parsing


EXPO = textwrap.dedent('''\
    # HELP http_requests_total The requests served.
    # TYPE http_requests_total counter
    http_requests_total{method="post",code="200"} 1027 1395066363000
    http_requests_total{method="post",code="400"}    3 1395066363000
    msdos_file_access_time_seconds{path="C:\\\\DIR\\\\FILE.TXT",error="Cannot find file:\\n\\"FILE.TXT\\""} 1.458255915e9
    metric_without_labels 12.47
    # a comment
    42
''')


def test_the_exposition_format_is_parsed_with_help_type_escapes_and_timestamps():
    got, refused, rest = fm.parse(EXPO)
    assert refused == [] and rest == ["42"]                          # the bare number: the reading, never a sample
    assert got[0] == fm.Sample("http_requests_total", {"method": "post", "code": "200"}, 1027.0, 1395066363.0)
    assert got[1].value == 3.0
    assert got[2].labels == {"path": "C:\\DIR\\FILE.TXT", "error": 'Cannot find file:\n"FILE.TXT"'}
    assert got[2].at is None and got[2].value == pytest.approx(1.458255915e9)
    assert got[3] == fm.Sample("metric_without_labels", {}, 12.47, None)


@pytest.mark.parametrize("line", ["x NaN", "x +Inf", "x -Inf", 'x{a="b"} nan', '{"metric": "x", "value": "Inf"}'])
def test_nan_and_inf_are_refused(line):
    got, refused, _ = fm.parse(line)
    assert got == [] and refused and "finite" in refused[0][1]


@pytest.mark.parametrize("line", ['x{a="b" 1', 'x{a=b} 1', 'x{a="b",a="c"} 1', "x 1 2.5", '{"metric": 3, "value": 1}',
                                  '{"metric": "x", "value": 1, "extra": 2}', '{"metric": "x", "labels": {"a": 1}, "value": 1}'])
def test_a_line_meant_as_a_sample_and_not_in_shape_is_refused(line):
    got, refused, _ = fm.parse(line)
    assert got == [] and len(refused) == 1, (line, got, refused)


def test_json_samples_and_what_is_not_a_sample():
    got, refused, rest = fm.parse('{"metric": "q", "labels": {"svc": "api"}, "value": 2, "at": 1700000000}\n'
                                  '{"event": "x.y", "data": {}}\n{"value": 7}\n7.5\nthe count is 3')
    assert got == [fm.Sample("q", {"svc": "api"}, 2.0, 1700000000.0)] and refused == []
    assert rest == ['{"event": "x.y", "data": {}}', '{"value": 7}', "7.5", "the count is 3"]


# ---- written, read back, suggested


class P:
    def __init__(self, v):
        self.measurements = v


def _store(url, d) -> Victoria:
    return Victoria(url, d, project=f"test-{uuid.uuid4().hex[:10]}")


def test_samples_are_written_under_their_own_names_and_labels_read_by_promql_and_suggested(tmp_path, vm):
    v = _store(vm, tmp_path)
    try:
        now = time.time()
        sink = fm.Sink(P(v), "orders.main", fm.conf(True))
        got, refused, _ = fm.parse(f'rds_read_latency_seconds{{instance="orders-db"}} 0.004 {int((now - 120) * 1000)}\n'
                                   f'rds_read_latency_seconds{{instance="orders-db"}} 0.12 {int((now - 60) * 1000)}\n'
                                   f'http_server_queued_requests{{service="api"}} 7\n')
        assert sink.take(got, refused) == 3
        v.flush()
        g = grid(now - 600, now + 60, 12)
        out = datasources.query(None, "promql", 'max(rds_read_latency_seconds{instance="orders-db"})', g, store=v)
        assert max(x for x in out["series"][0]["values"] if x is not None) == pytest.approx(0.12)
        [(m, q)] = v._query('http_server_queued_requests{service="api"}', time.time())
        assert q == 7.0 and m["ergostat_sensor"] == "orders.main" and m["project"] == v.project and "series" not in m
        assert v.series() == []                                     # never one of the model's own series
        names = datasources.suggest("promql", "metrics", prefix="rds_", store=v)["suggestions"]
        assert names == ["rds_read_latency_seconds"]
        labels = datasources.suggest("promql", "labels", metric="rds_read_latency_seconds", store=v)["suggestions"]
        assert {"instance", "ergostat_sensor"} <= set(labels)
        vals = datasources.suggest("promql", "values", metric="rds_read_latency_seconds", label="instance",
                                   store=v)["suggestions"]
        assert vals == ["orders-db"]
        assert v.free() == [{"name": "http_server_queued_requests", "sensor": "orders.main", "series": 1},
                            {"name": "rds_read_latency_seconds", "sensor": "orders.main", "series": 1}]
        v.forget_free("orders.main")
        assert v.free() == []
    finally:
        v.drop()


def test_the_caps_name_labels_rate_and_live_series_and_a_fault_past_the_cap(tmp_path, vm):
    v = _store(vm, tmp_path)
    faults, said, clock = [], [], [1000.0]
    try:
        sink = fm.Sink(P(v), "probe", {"series": 3, "rate": 100}, taken=lambda: {"queue"},
                       fault=lambda w, why: faults.append((w, why)), said=lambda w, why, n: said.append((why, n)),
                       clock=lambda: clock[0])
        S = fm.Sample
        bad = [S("ergostat_x", {}, 1, None), S("queue", {}, 1, None), S("9x", {}, 1, None),
               S("x", {"project": "p"}, 1, None), S("x", {"__a": "p"}, 1, None), S("x", {"a": "v" * 300}, 1, None),
               S("x", {f"l{i}": "v" for i in range(31)}, 1, None), S("x", {}, 1, clock[0] + 3600)]
        assert sink.take(bad) == 0
        assert sink.take([S("x", {"i": str(i)}, 1, None) for i in range(5)]) == 3      # the fourth and fifth: new series
        assert faults == [("probe", faults[0][1])] and "over its 3 live series" in faults[0][1]
        assert sink.take([S("x", {"i": "0"}, 2, None)]) == 1                           # an existing series: written
        clock[0] += 61
        sink.take([S("x", {"i": "1"}, 1, None)] * 150)                                 # past the rate: 100 a second
        whys = " | ".join(w for w, _ in said)
        for word in ("engine's own", "model's own metrics take", "letters, digits", "never __", "over 256", "more than 30",
                     "ahead of the clock", "live series", "100 samples a second"):
            assert word in whys, word
        clock[0] += fm.LIVE + 1                                                        # the old series age out
        assert sink.take([S("y", {}, 1, None)]) == 1 and faults[-1] == ("probe", None)  # under the cap: cleared
    finally:
        v.drop()


# ---- a sensor that prints them; the model's names; a daemon's lines


MODEL = """\
name: m
stocks:
  queue:
    unit: jobs
    sensor:
      run: sh probe.sh
      metrics: true
"""
PROBE = """printf '# TYPE depth gauge\\ndepth{shard="a"} 3\\ndepth{shard="b"} 4\\n'
echo '{"metric": "depth_max", "value": 9}'
echo 7
"""


def test_a_run_sensor_reads_its_number_and_hands_its_samples_over(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(MODEL)
    (tmp_path / "probe.sh").write_text(PROBE)
    spec, problems = read(tmp_path / "ergostat.yaml")
    assert not [p for p in problems if p.level == "error"], problems
    s = spec.stocks["queue"].sensors["main"]
    assert s.metrics == {"series": fm.SERIES_MOST, "rate": fm.RATE_MOST}
    taken = []
    v, why = read_sensor(spec, s, metrics=lambda got, refused: taken.append((got, refused)))
    assert v == 7.0, why
    [(got, refused)] = taken
    assert [(x.name, x.labels, x.value) for x in got] == [("depth", {"shard": "a"}, 3.0), ("depth", {"shard": "b"}, 4.0),
                                                          ("depth_max", {}, 9.0)] and refused == []


@pytest.mark.parametrize("bad,code", [("metrics: maybe", "bad-metrics"), ("metrics: {series: 0}", "bad-metrics"),
                                      ("metrics: {cap: 3}", "bad-metrics")])
def test_metrics_is_true_or_its_caps(tmp_path, bad, code):
    (tmp_path / "ergostat.yaml").write_text(MODEL.replace("metrics: true", bad))
    _, problems = read(tmp_path / "ergostat.yaml")
    assert code in {p.code for p in problems if p.level == "error"}


def test_metrics_on_a_sensor_that_prints_nothing_is_refused_and_on_a_collector_taken(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: m\nstocks:\n  q: {unit: x, sensor: {manual: true, metrics: true}}\n")
    _, problems = read(tmp_path / "ergostat.yaml")
    assert "bad-metrics" in {p.code for p in problems if p.level == "error"}
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent("""\
        name: m
        daemons:
          feed: {run: python3 feed.py}
        blocks:
          feed: {type: program, daemon: feed, metrics: {series: 500}}
        """))
    spec, problems = read(tmp_path / "ergostat.yaml")
    assert not [p for p in problems if p.level == "error"], problems
    assert spec.blocks["feed"].params["metrics"] == {"series": 500, "rate": fm.RATE_MOST}


def test_a_free_series_under_a_name_the_model_takes_is_a_metric_clash(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(MODEL)
    spec, _ = read(tmp_path / "ergostat.yaml")
    got = clashes([{"name": "queue", "sensor": "feed", "series": 1}, {"name": "depth", "sensor": "feed", "series": 2}],
                  spec)
    assert [p.code for p in got] == ["metric-clash"] and "metric queue" in got[0].message


def test_a_daemons_sample_lines_go_to_whoever_takes_its_metrics():
    seen, strays = [], []
    p = dproc.Process.__new__(dproc.Process)
    p.on_observe = lambda sensor, obj, now: seen.append((sensor, obj)) or True
    p.stray = lambda text, why, fault=True: strays.append(why)
    p.read_at, p.lock, p.runs = None, None, {}
    p.line('rds_cpu{instance="orders-db"} 12.5')
    p.line('{"metric": "q", "value": 1, "sensor": "orders.main"}')
    p.line("# TYPE rds_cpu gauge")
    assert [s for s, _ in seen] == [dproc.METRIC] * 3 and strays == []
    p.on_observe = lambda sensor, obj, now: False
    p.line("x 1")
    assert strays and "metrics:" in strays[0]

    from ergostat.daemons.work import Hands
    took = []
    sink = SimpleNamespace(take=lambda got, refused=(): took.append(([g.name for g in got], list(refused))))
    blocks = {"feed": SimpleNamespace(name="feed", params={"daemon": "d", "metrics": {"series": 9, "rate": 9}})}
    spec = SimpleNamespace(blocks=blocks, sensors=lambda: [], lookups=lambda: SimpleNamespace(kept=kept))
    kept: dict = {}
    h = Hands.__new__(Hands)
    h.e = SimpleNamespace(spec=spec, metric_sink=lambda who, conf: sink)
    assert h._metric("d", 'rds_cpu{instance="orders-db"} 12.5') and took[-1] == (["rds_cpu"], [])
    assert h._metric("d", "x NaN") and "finite" in took[-1][1][0][1]
    assert not h._metric("other", "x 1")                    # no collector or sensor of that daemon takes metrics
