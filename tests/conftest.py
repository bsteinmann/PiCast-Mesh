import sys
from pathlib import Path

# Lets tests import helpers such as fake_mpv.py that live next to them.
sys.path.insert(0, str(Path(__file__).parent))
