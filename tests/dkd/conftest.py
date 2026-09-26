"""Use the standalone dkd source package in dkify's test suite. [NOLOG]"""

import sys
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[2] / "templates/scaffold-distributor/src"
sys.path.insert(0, str(SOURCE))
