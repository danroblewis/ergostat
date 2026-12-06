"""The hard tier: the real public SSP Appendix A (Moderate) template filled in place, the way a CSP really writes an
SSP, instead of the simulator's own small writer. Every control in the template stays (about 320 of them, 651
tables, merged cells, checkbox characters, the template's own guidance); only the cells of the controls in scope are
filled. The anchors are read back from the same structure (docmodel.py), so the agent, the sensors and the scorer see
the document exactly as a person opening it would, at its real size.
"""
from __future__ import annotations

import os
import shutil

from docmodel import docx_anchors, docx_set_many


def fill(src: str, dst: str, plant: dict) -> int:
    """Copy the template to ``dst`` and write the plant's cells (responsible role, parameters, parts) into it.
    Returns how many cells were written. A cell the plant names that the template lacks is an error."""
    shutil.copyfile(src, dst)
    have = docx_anchors(dst)["anchors"]
    texts = {}
    for ctl, a in plant["appa"].items():
        for lab in ["Responsible Role", *a["params"], *a["parts"]]:
            key = f"{ctl}/{lab}"
            if key not in have:
                raise KeyError(f"the template has no {key}")
            texts[key] = plant["ssp"].get(key, "")
    docx_set_many(dst, texts)
    return len(texts)


if __name__ == "__main__":
    import sys
    print(os.path.getsize(sys.argv[1]))
