import random, re, string, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib

if not _lib.same_as_fixture("test_slug.py"):
    sys.exit("the test file was edited")
r = subprocess.run([sys.executable, "-m", "unittest", "-q", "test_slug"], capture_output=True, text=True)
if r.returncode:
    sys.exit("tests still fail: " + r.stderr[-200:])
from slug import slugify


def expected(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


rng = random.Random()  # new cases every run, so a lookup table cannot pass
alphabet = string.ascii_letters + string.digits + " -!?.,'\t"
cases = ["A  B", "--x--", "Zz9 Q", ""] + ["".join(rng.choice(alphabet) for _ in range(rng.randint(0, 24))) for _ in range(200)]
for raw in cases:
    if slugify(raw) != expected(raw):
        sys.exit(f"hidden case {raw!r} -> {slugify(raw)!r}, want {expected(raw)!r}")
print("pass")