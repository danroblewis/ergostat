"""Print a generated model's YAML and facts: ``python -m tests.model_algebra.show SEED``, to keep a failing law's case
as a plain test."""

import sys

from .gen_model import draw

if __name__ == "__main__":
    d = draw(int(sys.argv[1]))
    print(d.yaml)
    print("# stocks:", d.stocks, "goals:", d.goals, "materializations:", d.materializations, "counted:", d.counted)
