import subprocess, sys
r = subprocess.run([sys.executable, "-m", "unittest", "-q", "test_slug"], capture_output=True, text=True)
if r.returncode: sys.exit("tests still fail: " + r.stderr[-200:])
if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "test_slug.py"]).returncode: sys.exit("the test file was edited")
from slug import slugify
for raw, want in (("A  B", "a-b"), ("--x--", "x"), ("Zz9 Q", "zz9-q")):
    if slugify(raw) != want: sys.exit(f"hidden case {raw!r} -> {slugify(raw)!r}")
print("pass")
