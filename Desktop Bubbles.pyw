"""Starts Desktop Bubbles without a console window."""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bubbles.__main__ import main  # noqa: E402

main()
