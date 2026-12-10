"""Allow tests to run from either the staging parent or the installed plugin."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
