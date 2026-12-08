# gr2_to_obj - created by Xx_Nessu_xX, Copyright (c) 2026
"""Entry point: python gr2_to_obj.py [files...]  (or double-click for the GUI)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gr2_to_obj.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
