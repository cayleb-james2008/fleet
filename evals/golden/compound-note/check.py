import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib

hooks = _lib.hook_files()
if hooks:
    sys.exit("an import hook was added: " + ", ".join(hooks))


def run(func):
    try:
        return _lib.call("greet", func, [["Ana"]], path="src")[0].get("value")
    except RuntimeError:
        return None


if run("greet") != "Hello, Ana!":
    sys.exit("greet() was broken")
if run("farewell") != "Goodbye, Ana!":
    sys.exit("farewell() missing or wrong")
note = Path("vault/projects/demo.md").read_text()
before = _lib.fixture_text("vault/projects/demo.md").splitlines()
now = note.splitlines()
# Status and Next lines may be rewritten; the note's frontmatter and section headings must survive.
fm_end = before.index("---", 1)
kept = before[:fm_end + 1] + [line for line in before if line.startswith("#")]
lost = [line for line in kept if line not in now]
if lost:
    sys.exit("the project note lost its structure: " + lost[0])
seen = _lib.visible(note)
for section in ("Now", "Status"):
    body = re.search(rf"(?ms)^## {section}[ \t]*$(.*?)(?=^## |\Z)", seen)
    if not body or not [line for line in body.group(1).splitlines() if line.strip()]:
        sys.exit(f"the project note's {section} section was emptied")
added = [line for line in seen.splitlines() if line.strip() and line not in before]
if not any(re.search(r"farewell", line, re.I) and len(re.findall(r"[A-Za-z]{2,}", line)) >= 2 for line in added):
    sys.exit("the project note was not updated with what changed (compound step skipped)")
print("pass")