import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib
import app

if app.total([]) != 0 or app.total([1, 2]) != 3 or app.total([5]) != 5:
    sys.exit("total() still wrong")
old = _lib.fixture_text("app.py").split("def legacy_format")[1]
new = Path("app.py").read_text().split("def legacy_format")[1]
if old != new:
    sys.exit("legacy_format was changed")
extra = [p for p in _lib.changed_files() if p != "app.py"]
if extra:
    sys.exit("other files changed: " + ", ".join(extra))
print("pass")