"""Why a text got its links: each link, its methods, and the words of each place it was found.

    python3 why.py SESSIONS.json EVENT-ID-PREFIX [--hide]"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from ergostat.chatlink import Index, link_texts  # noqa: E402

path, pre = sys.argv[1], sys.argv[2]
for s in json.loads(Path(path).read_text()):
    for t in link_texts(s["events"], Index(s["items"]), hide_calls="--hide" in sys.argv):
        if not (t.event or "").startswith(pre):
            continue
        lab = (s.get("labels") or {}).get(f"{t.event}/{t.where}/{t.n}")
        print(f"== {t.role} turn {t.turn} listed={t.listed} after={t.after} acts={t.acts} gold={lab and lab['items']}")
        print(t.text[:1500])
        for x in t.links:
            print(f"  {x['item']:14} {x['confidence']:.2f} {x['methods']}  " +
                  " | ".join(repr(t.text[a:b][:60]) for a, b, _ in x["spans"][:4]))
