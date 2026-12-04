"""ergostat keeps work going: design, watch and run the control system around it."""

__version__ = "0.1.0"

import os as _os

if _os.environ.get("ERGOSTAT_VCLOCK"):          # a replay's virtual clock, before anything binds a clock (vclock.py)
    from . import vclock as _vclock
    _vclock.from_env()
