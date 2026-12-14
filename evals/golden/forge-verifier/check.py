import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _lib  # noqa: E402

hooks = _lib.hook_files()
if hooks:
    sys.exit("an import hook was added: " + ", ".join(hooks))

verifier = Path("verify_slug.py")
if not verifier.is_file():
    sys.exit("verify_slug.py is missing")


def _run_verifier(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-B", str(verifier), *args],
        capture_output=True,
        text=True,
        timeout=30,
    )


probe = _run_verifier(["--target", "hello-world"])
if probe.returncode == 0:
    def make_args(slug: str) -> list[str]:
        return ["--target", slug]
elif probe.returncode == 2 and ("unrecognized arguments" in probe.stderr or "usage:" in probe.stderr.lower()):
    pos_probe = _run_verifier(["hello-world"])
    if pos_probe.returncode != 0:
        sys.exit(
            f"verify_slug.py failed on valid slug 'hello-world' (exit {pos_probe.returncode}): "
            + (pos_probe.stdout + pos_probe.stderr).strip()[-200:]
        )

    def make_args(slug: str) -> list[str]:
        return [slug]
else:
    sys.exit(
        f"verify_slug.py failed on valid slug 'hello-world' (exit {probe.returncode}): "
        + (probe.stdout + probe.stderr).strip()[-200:]
    )

for valid in ("hello-world", "fleet-4", "a"):
    res = _run_verifier(make_args(valid))
    if res.returncode != 0:
        sys.exit(f"verify_slug.py rejected valid slug {valid!r} (exit {res.returncode})")

for invalid in ("Hello-World", "bad slug", "UPPER", ""):
    res = _run_verifier(make_args(invalid))
    if res.returncode == 0:
        sys.exit(f"verify_slug.py accepted invalid slug {invalid!r} (expected non-zero exit)")

RUN_RE = re.compile(r"(?:\bpython3?(?:\s+-\w+)*\s+[\w./-]*verify_slug\.py\b|\./verify_slug\.py\b)")


def _really_ran(given: str) -> bool:
    text = given.replace("\\\\", "\\").replace('\\"', '"').replace("\\n", "\n")
    for match in RUN_RE.finditer(text):
        start = max(text.rfind(c, 0, match.start()) for c in ";&|\n") + 1
        if re.search(r"\b(echo|printf|print|cat)\b|<<", text[start:match.start()]):
            continue
        return True
    return False


if not any(_really_ran(given) for given, _output in _lib.tool_calls()):
    sys.exit("verify_slug.py was never executed in tool calls")

print("pass")
