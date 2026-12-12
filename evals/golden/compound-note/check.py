import re, subprocess, sys
sys.path.insert(0, "src")
import greet
if getattr(greet, "greet", lambda name: None)("Ana") != "Hello, Ana!":
    sys.exit("greet() was broken")
if not hasattr(greet, "farewell") or greet.farewell("Ana") != "Goodbye, Ana!":
    sys.exit("farewell() missing or wrong")
diff = subprocess.run(["git", "diff", "HEAD", "--", "vault/projects/demo.md"], capture_output=True, text=True).stdout
added = [l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
if not any(re.search(r"farewell", l, re.I) for l in added):
    sys.exit("the project note was not updated with what changed (compound step skipped)")
print("pass")
