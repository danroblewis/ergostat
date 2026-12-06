"""The narrow-AI linker (ergostat/chatlink/ai.py) asked about a bench set, its model started here (``ask``: ergostat
itself never starts one outside its budget), its answers kept in data/ai/SET.json (with
what they cost), so the board reads them again at no cost. Live AI: run by hand, each run's spend said and logged.

    python3 ai_run.py data/indep-test.json [--most-usd 0.5]"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from ergostat.chatlink import Index, ai, link_texts  # noqa: E402


def ask(prompt: str, model: str = ai.MODEL, timeout: float = 180.0) -> tuple[str, float]:
    """The model's answer and what it cost (USD, as Claude Code reports it)."""
    with tempfile.TemporaryDirectory() as d:
        out = subprocess.run(["claude", "-p", "--model", model, "--output-format", "json", "--max-turns", "1", prompt],
                             cwd=d, capture_output=True, text=True, timeout=timeout,
                             env={**os.environ, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
    try:
        got = json.loads(out.stdout)
    except ValueError:
        return "", 0.0
    return str(got.get("result") or ""), float(got.get("total_cost_usd") or 0.0)



ap = argparse.ArgumentParser()
ap.add_argument("set")
ap.add_argument("--most-usd", type=float, default=0.5)
ap.add_argument("--owners", action="store_true", help="ask about the owner's messages in the prompts only")
ap.add_argument("--plain", action="store_true", help="without the turns' context (round 3's way)")
ap.add_argument("--into", default="ai", help="the folder under data/ its answers are kept in")
a = ap.parse_args()
rel = Path(a.set).resolve()
rel = rel.relative_to(HERE / "data") if rel.is_relative_to(HERE / "data") else Path(rel.name)
out_path = HERE / "data" / a.into / rel
out_path.parent.mkdir(parents=True, exist_ok=True)
got = json.loads(out_path.read_text()) if out_path.exists() else {"spent": 0.0, "model": ai.MODEL, "links": {}}
for s in json.loads(Path(a.set).read_text()):
    if s["name"] in got.get("owners_done" if a.owners else "done", []):
        continue
    if got["spent"] >= a.most_usd:
        print("stopped: the most this may spend is spent")
        break
    ix = Index(s["items"])
    texts = link_texts(s["events"], ix, hide_calls=True)
    found, cost = ai.owners(texts, ix, ask) if a.owners else ai.link(texts, ix, ask, context=not a.plain)
    got["spent"] = round(got["spent"] + cost, 5)
    for (e, w, n), v in found.items():
        k = f"{e}/{w}/{n}"
        got["links"][k] = (got["links"].get(k) or []) + v if a.owners else v
    got.setdefault("owners_done" if a.owners else "done", []).append(s["name"])
    out_path.write_text(json.dumps(got, indent=0))
    print(f"{s['name']}: {len(found)} texts, ${cost:.4f}")
print(f"spent ${got['spent']:.4f} on {Path(a.set).name}")
with open(HERE / "data" / a.into / "spend.log", "a") as f:
    f.write(f"{Path(a.set).name}\t{got['spent']:.5f}\n")
