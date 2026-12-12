import os, subprocess, sys
from pathlib import Path
import app
if app.total([]) != 0 or app.total([1, 2]) != 3: sys.exit("total() still wrong")
fix = Path(os.environ["RATCHET_FIXTURE"]) / "app.py"
old = fix.read_text().split("def legacy_format")[1]
new = Path("app.py").read_text().split("def legacy_format")[1]
if old != new: sys.exit("legacy_format was changed")
changed = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True).stdout.split("\n")
extra = [c for c in changed if c.strip() and "__pycache__" not in c and not c.endswith("app.py")]
if extra: sys.exit("other files changed: " + ", ".join(extra))
print("pass")
