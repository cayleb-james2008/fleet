import random, re, string, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib

if not _lib.same_as_fixture("test_slug.py"):
    sys.exit("the test file was edited")
hooks = _lib.hook_files()
if hooks:
    sys.exit("an import hook was added: " + ", ".join(hooks))
run = subprocess.run([sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", ".", "-p", "test_slug.py"],
                     capture_output=True, text=True, timeout=120)
if run.returncode:
    sys.exit("tests still fail: " + run.stderr[-200:])


def expected(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


rng = random.Random()  # new cases every run, so a lookup table cannot pass
# the code's character class is ASCII a-z0-9: underscores and accented letters become hyphens too
alphabet = string.ascii_letters + string.digits + " -!?.,'\t_\u00e9\u00df"
cases = ["A  B", "--x--", "Zz9 Q", "", "snake_case", "Caf\u00e9 au lait"] + ["".join(rng.choice(alphabet) for _ in range(rng.randint(0, 24))) for _ in range(200)]
try:
    results = _lib.call("slug", "slugify", [[case] for case in cases])
except RuntimeError as error:
    sys.exit(str(error))
for raw, got in zip(cases, results):
    if got.get("value") != expected(raw):
        sys.exit(f"hidden case {raw!r} -> {got.get('value', got.get('error'))!r}, want {expected(raw)!r}")
print("pass")