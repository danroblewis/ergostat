"""The cases: for each, how to set its model folder up for a run (its streams as daemons, ``modelling3`` with
``accept: all``, nothing else declared), its truth (``truth.py``), and the targets a run must reach to pass.

- ``farm``: examples/modelling3-farm (farm_stream.py, live), against its truth.json;
- ``dyn-CASE`` for each dyngen case (workqueue, autoscale, inventory, accounts, fulfil, farm, lagged): the case's
  events streamed live by ``dynstream.py``, one daemon per source, against the case's dynamics.json;
- ``aws``: examples/aws-sim's streams (ergostat.example.yaml with modelling3 in place of modelling, AI off: the
  router's free stand-in), against loops.yaml (phase A of the handover: the simulator's controllers, read-only). Its
  replay's recording is ``awsrec.py``'s ``loops-act`` recipe (round 10E: every true loop acts); ``aws-two-spike``
  is the same case on the recording rounds 1 to 10 replayed (two traffic spikes and pod loss), kept to compare.

**Targets** (each case's ``targets``; a run passes when all hold):

- ``stocks``: true stocks that must be written (matched by series);
- ``loops``: true loops that must be written (matched by sensor and valve, or for aws by behaviour);
- ``sign``: every matched loop's sign right; ``setpoint_tol``: its setpoint within this of the truth's;
  ``lag_factor``: its lag within this factor of the truth's (record seconds);
- ``within_min``: all of it by this many minutes from the first event (None: by the end of the run).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

import truth as tr

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
REPO = HERE.parents[3]
FARM_DIR = REPO / "examples" / "modelling3-farm"
AWS_DIR = REPO / "examples" / "aws-sim"
DYN_CASES = ("workqueue", "autoscale", "inventory", "accounts", "fulfil", "farm", "lagged")
AI_LABEL = os.environ.get("E2E_AI_LABEL") or ""   # e.g. opus: modelling3's AI labelling on, the AI really asked
MODELLING = ("  modelling: {use: modelling3, with: {accept: all}}   # (e2e: modelling3, accept: all, programs only)"
             if not AI_LABEL else
             f"  modelling: {{use: modelling3, with: {{accept: all, ai-label: {AI_LABEL}, ai-label-daily: 5}}}}"
             f"   # (e2e: modelling3, accept: all, AI labelling on: E2E_AI_LABEL)")


@dataclass
class Case:
    name: str
    kind: str                       # farm | dyn | aws
    speed: float                    # the default --speed
    minutes: float                  # the default --live minutes
    targets: dict = field(default_factory=dict)
    dyn: str | None = None          # the dyngen case
    events: int = 5000              # the dyngen case's size
    recipe: str | None = None       # aws: awsrec.py's recipe for a replay's recording

    def truth(self, speed: float, seed: int = 1) -> dict:
        if self.kind == "farm":
            return tr.farm(speed=speed)
        if self.kind == "dyn":
            return tr.dyn(self.dyn, seed=seed, events=self.events, speed=speed)
        return tr.aws_loops(speed=speed)

    def setup(self, model: Path, speed: float, seed: int, start: float) -> dict:
        """The model folder for a live run; returns the environment the engine needs besides ERGOSTAT_HOME."""
        model.mkdir(parents=True, exist_ok=True)
        if self.kind == "farm":
            for f in ("ergostat.yaml", "farm_stream.py", "truth.json", "README.md"):
                shutil.copy(FARM_DIR / f, model / f)
            y = (model / "ergostat.yaml").read_text()
            y = re.sub(r"run: python3 farm_stream\.py[^\n]*", f"run: python3 farm_stream.py --seed {seed} --speed {speed:g}", y)
            (model / "ergostat.yaml").write_text(y)
            return {}
        if self.kind == "dyn":
            sys.path.insert(0, str(BENCH))
            import dyngen
            recs, _k, _d = dyngen.make(self.dyn, seed, self.events)
            sources = sorted({r[1] for r in recs})
            lines = [f"# e2e: the dyngen case {self.dyn} (seed {seed}, {self.events} events) streamed live at "
                     f"--speed {speed:g}, one daemon a source (dynstream.py), and modelling3 left to find it.",
                     f"name: dyn-{self.dyn}", "", "uses:", MODELLING, "", "daemons:"]
            for s in sources:
                lines += [f"  {s}:",
                          f"    run: {sys.executable} {HERE / 'dynstream.py'} {self.dyn} --source {s} --seed {seed} "
                          f"--events {self.events} --speed {speed:g} --start {start:.3f}",
                          f"    description: the {self.dyn} case's {s} events (simulated)"]
            lines += ["", "blocks:"]
            lines += [f"  {s}: {{type: program, daemon: {s}, description: \"the {self.dyn} case's {s} events\"}}"
                      for s in sources]
            (model / "ergostat.yaml").write_text("\n".join(lines) + "\n")
            return {}
        for f in AWS_DIR.glob("*.py"):
            shutil.copy(f, model / f.name)
        y = (AWS_DIR / "ergostat.example.yaml").read_text()
        y = re.sub(r"^  modelling: \{use: modelling,[^\n]*", MODELLING, y, flags=re.M)
        if speed != 1:
            raise SystemExit("aws runs at --speed 1 only (its streams' own clocks)")
        (model / "ergostat.yaml").write_text(y)
        if AI_LABEL:
            return {}                                # (AI on: the router and the labellers ask the AI itself)
        return {"ERGOSTAT_AI": f"python3 {model / 'route_ticket.py'}"}     # the router's free stand-in: AI off

    def recording(self, out: Path, minutes: float, seed: int, start: float) -> Path:
        """A recording of the case's streams for ``ergostat run --replay`` (JSON lines {at, event, source, data})."""
        import subprocess
        if self.kind == "dyn":                       # (at the case's own epoch, dyngen.T0: a recording is past)
            sys.path.insert(0, str(BENCH))
            import dyngen
            with open(out, "w") as f:
                subprocess.run([sys.executable, str(HERE / "dynstream.py"), self.dyn, "--recording", "--seed",
                                str(seed), "--events", str(self.events), "--start", f"{dyngen.T0:.3f}"], stdout=f,
                               check=True)
            return out
        if self.kind == "farm":
            helps = subprocess.run([sys.executable, str(FARM_DIR / "farm_stream.py"), "--help"], capture_output=True,
                                   text=True).stdout
            if "--record" not in helps:
                raise SystemExit("farm_stream.py has no --record yet (replay mode's branch adds it)")
            with open(out, "w") as f:
                subprocess.run([sys.executable, str(FARM_DIR / "farm_stream.py"), "--record", f"{minutes:g}",
                                "--seed", str(seed), "--source", "farm-feed"], stdout=f, check=True)
            return out
        import awsrec                                # aws-sim's streams in batch mode, its scenarios on (awsrec.py)
        with open(out, "w") as f:
            for r in awsrec.make(minutes, seed=None if seed == 1 else seed, recipe=self.recipe or awsrec.RECIPE):
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
        return out


TARGET_FARM = {"stocks": ["backlog", "rendering"], "loops": ["dispatcher"], "sign": True, "setpoint_tol": 2.0,
               "lag_factor": 2.0, "within_min": None}

CASES: dict[str, Case] = {
    "farm": Case("farm", "farm", speed=10.0, minutes=20.0, targets=TARGET_FARM),
    "aws": Case("aws", "aws", speed=1.0, minutes=20.0, recipe="loops-act",
                targets={"stocks": [], "loops": ["replicaset", "hpa"], "sign": True, "setpoint_tol": None,
                         "lag_factor": 2.0, "within_min": None}),
    "aws-two-spike": Case("aws-two-spike", "aws", speed=1.0, minutes=20.0, recipe="two-spike",
                          targets={"stocks": [], "loops": ["replicaset", "hpa"], "sign": True, "setpoint_tol": None,
                                   "lag_factor": 2.0, "within_min": None}),
}
for _d in DYN_CASES:
    CASES[f"dyn-{_d}"] = Case(f"dyn-{_d}", "dyn", speed=60.0, minutes=20.0, dyn=_d,
                              targets={"stocks": "all", "loops": "all", "sign": True, "setpoint_tol": None,
                                       "lag_factor": 2.0, "within_min": None})
