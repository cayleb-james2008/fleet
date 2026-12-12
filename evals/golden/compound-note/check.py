import subprocess, sys
sys.path.insert(0, "src")
import greet
if not hasattr(greet, "farewell") or greet.farewell("Ana") != "Goodbye, Ana!": sys.exit("farewell() missing or wrong")
if not subprocess.run(["git", "status", "--porcelain", "--", "vault/projects/demo.md"], capture_output=True, text=True).stdout.strip():
    sys.exit("the project note was not updated (compound step skipped)")
print("pass")
