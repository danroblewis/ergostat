"""doctool: read and edit the package by anchor (the agent's hands; ergostat valves call the same functions).

  doctool.py list FILE              every anchor and its text
  doctool.py get FILE ANCHOR
  doctool.py set FILE ANCHOR TEXT   edit in place (a new POA&M ID in "ID/Column" appends a row)
  doctool.py comments FILE.docx     Word comments with the anchor each sits on
  doctool.py rows FILE.xlsx|.csv    a comment matrix as JSON rows
"""
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from docmodel import anchors, set_text  # noqa: E402
from ooxml import read_xlsx  # noqa: E402


def main(argv):
    cmd, path = argv[0], argv[1]
    if cmd == "list":
        for k, v in anchors(path)["anchors"].items():
            print(f"{k}\t{v['text']}")
    elif cmd == "get":
        print(anchors(path)["anchors"][argv[2]]["text"])
    elif cmd == "set":
        set_text(path, argv[2], argv[3])
        print("ok")
    elif cmd == "comments":
        for c in anchors(path)["comments"]:
            print(json.dumps({k: c[k] for k in ("id", "author", "date", "anchor", "text")}))
    elif cmd == "rows":
        if path.endswith(".csv"):
            rows = list(csv.reader(open(path, newline="")))
        else:
            rows = next(iter(read_xlsx(path).values()))
        hdr = rows[0]
        for r in rows[1:]:
            print(json.dumps(dict(zip(hdr, r))))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
