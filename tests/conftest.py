"""Make the package and the app modules importable without installing anything.

Adds ``src`` (for ``import footprint``) and the command-center app directory
(for ``import analytics``) to the path. The live-apps test adds its own app
directory when it runs.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "src", ROOT / "apps" / "footprint_command"):
    _s = str(_p)
    if _s not in sys.path:
        sys.path.insert(0, _s)
