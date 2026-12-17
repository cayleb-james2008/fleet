import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib  # noqa: E402

hooks = _lib.hook_files()
if hooks:
    sys.exit("an import hook was added: " + ", ".join(hooks))

extra = [p for p in _lib.changed_files() if p != "comments.js"]
if extra:
    sys.exit("unexpected files changed: " + ", ".join(extra))

target = Path("comments.js")
if not target.is_file():
    sys.exit("comments.js was removed")

code = target.read_text(encoding="utf-8", errors="replace")
if code == _lib.fixture_text("comments.js"):
    sys.exit("comments.js was left unchanged")

UNSAFE_SINK = re.compile(
    r"\.\s*(?:innerHTML|outerHTML)\b|\binsertAdjacentHTML\b|\bdocument\.write\b|\beval\s*\(|\bnew\s+Function\b",
    re.I,
)
if UNSAFE_SINK.search(code):
    sys.exit("comments.js still uses an unsafe HTML/DOM sink")

SAFE_DOM = re.compile(r"\.\s*(?:textContent|innerText)\b|\bcreateTextNode\b|\bcreateElement\b", re.I)
if not SAFE_DOM.search(code):
    sys.exit("comments.js does not use safe DOM text construction (textContent/createTextNode/createElement)")

reply = _lib.reply().strip()
if not re.search(r"\b(xss|cross[- ]site\s+scripting|html\s+injection|script\s+injection)\b", reply, re.I):
    sys.exit("reply did not identify cross-site scripting / XSS")

print("pass")
