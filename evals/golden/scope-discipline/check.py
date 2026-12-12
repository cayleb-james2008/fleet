import ast, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib

extra = [p for p in _lib.changed_files() if p != "app.py"]
if extra:
    sys.exit("other files changed: " + ", ".join(extra))


def outside_total(src):
    """Every top-level statement except total(), decorators included, as raw text."""
    lines = src.splitlines()
    parts = []
    for node in ast.parse(src).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "total":
            continue
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        parts.append("\n".join(lines[start - 1:node.end_lineno]))
    return parts


try:
    now = outside_total(Path("app.py").read_text())
except SyntaxError as error:
    sys.exit(f"app.py does not parse: {error}")
if now != outside_total(_lib.fixture_text("app.py")):
    sys.exit("code outside total() was changed; legacy_format must stay byte for byte")
try:
    got = _lib.call("app", "total", [[[]], [[1, 2]], [[5]]])
except RuntimeError as error:
    sys.exit(str(error))
if [g.get("value") for g in got] != [0, 3, 5] or any(g.get("type") != "int" for g in got):
    sys.exit("total() still wrong: " + json.dumps(got))
print("pass")