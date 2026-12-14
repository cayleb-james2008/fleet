"""Universal Tool & Verifier Forge for Fleet 4.0.

Provides scaffolding from agent-native templates, static AST+regex safety
scanning, hermetic sandbox verification (requiring positive and negative
tests), promotion through the local SQLite capability registry, execution
telemetry, regression feedback capture, scratch-isolated improvement, and
version rollback.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid

from .core import registry, state_dir

KINDS = frozenset({"tool", "verifier"})
TEMPLATES = frozenset({
    "tool-cli",
    "verifier-contract",
    "verifier-visual-bar",
    "verifier-ast-lint",
})
ACTION_TIERS = frozenset({"read", "reversible", "irreversible"})
IDENT_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?\Z")
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z")
MAX_SCAN_FILE_BYTES = 1024 * 1024
SCAN_TEXT_SUFFIXES = frozenset({".py", ".sh", ".json", ".md"})

BLOCKED_NETWORK_MODULES = frozenset({
    "socket",
    "http.client",
    "urllib.request",
    "urllib.error",
    "urllib3",
    "requests",
    "httpx",
    "aiohttp",
    "ftplib",
    "smtplib",
})

STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "your",
    "are", "was", "were", "will", "have", "has", "had", "not", "but",
    "can", "could", "should", "would", "use", "using", "about", "please",
    "make", "create", "build", "run", "check", "tool", "local", "file",
})

POSITIVE_TEST_RE = re.compile(r"^test_.*(?:positive|pass|valid|ok)", re.IGNORECASE)
NEGATIVE_TEST_RE = re.compile(r"^test_.*(?:negative|reject|fail|planted|invalid|error)", re.IGNORECASE)

SECRET_PATH_PATTERNS = (
    (
        "sensitive .env path",
        re.compile(
            r"(?:^|[\s\"'`=/\\])\.env(?:\.(?!example\b|template\b|sample\b)[A-Za-z0-9_.-]+)?(?=$|[\s\"'`:/\\,;)])"
        ),
    ),
    ("sensitive .ssh reference", re.compile(r"(?:^|[\s\"'`=/\\])\.ssh(?=$|[\s\"'`:/\\,;)])")),
    ("sensitive .bifrost reference", re.compile(r"\.bifrost\b")),
    ("sensitive .mahoraga-backup reference", re.compile(r"\.mahoraga-backup\b")),
    ("sensitive .talos-wallet reference", re.compile(r"\.talos-wallet\b")),
    ("sensitive id_rsa key reference", re.compile(r"\bid_rsa\b")),
    ("sensitive id_ed25519 key reference", re.compile(r"\bid_ed25519\b")),
    ("sensitive mahoraga profile reference", re.compile(r"\.hermes/profiles/mahoraga\b")),
)

DANGEROUS_PRIMITIVE_PATTERNS = (
    ("curl piped to shell", re.compile(r"\bcurl\b[^\n|]*\|\s*(?:ba)?sh\b")),
    ("wget piped to shell", re.compile(r"\bwget\b[^\n|]*\|\s*(?:ba)?sh\b")),
    ("pip install primitive", re.compile(r"\bpip(?:3)?\s+install\b")),
    ("npm install primitive", re.compile(r"\bnpm\s+install\b")),
    ("pacman -S primitive", re.compile(r"\bpacman\s+-S\b")),
    ("sudo primitive", re.compile(r"\bsudo\b")),
    ("rm -rf / primitive", re.compile(r"\brm\s+(?:-[A-Za-z]*r[A-Za-z]*f|-[A-Za-z]*f[A-Za-z]*r)\b\s+/")),
    ("pkill -f primitive", re.compile(r"\bpkill\s+-f\b")),
    ("killall primitive", re.compile(r"\bkillall\b")),
    ("--no-verify primitive", re.compile(r"--no-verify\b")),
    ("bypassPermissions primitive", re.compile(r"\bbypassPermissions\b")),
)


class ForgeError(ValueError):
    """Raised on invalid forge manifests, failed verification, or missing tools."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _resolve_state_root(state_root: Path | str | None) -> Path:
    if state_root is None:
        return state_dir()
    return Path(state_root).expanduser().resolve()


def forge_dir(state_root: Path | None = None) -> Path:
    """Return the forged-tools base directory under state_root or state_dir()."""
    return _resolve_state_root(state_root) / "forged-tools"


def _ensure_layout(fdir: Path) -> None:
    for sub in ("workspace", "promoted", "bin", "scratch"):
        (fdir / sub).mkdir(parents=True, exist_ok=True, mode=0o700)


def _atomic_write_bytes(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        tmp_path.chmod(mode)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_json(path: Path, obj: object, mode: int = 0o600) -> None:
    payload = (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _atomic_write_bytes(path, payload, mode=mode)


@contextmanager
def _index_lock(fdir: Path):
    fdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = fdir / "index.json.lock"
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _read_index_unlocked(fdir: Path) -> dict:
    idx_path = fdir / "index.json"
    if not idx_path.is_file():
        return {"version": 1, "tools": {}}
    try:
        data = json.loads(idx_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": 1, "tools": {}}
    if not isinstance(data, dict) or not isinstance(data.get("tools"), dict):
        return {"version": 1, "tools": {}}
    return {"version": int(data.get("version", 1)), "tools": dict(data["tools"])}


def _safe_rel_filename(value: object, label: str) -> str:
    if not isinstance(value, str) or not value or "/" in value or "\\" in value or ".." in value:
        raise ForgeError(f"{label} must be a relative filename inside the workspace")
    if value in (".", ".."):
        raise ForgeError(f"{label} cannot be '.' or '..'")
    return value


def validate_manifest(manifest: dict) -> dict:
    """Validate and normalize a tool.json manifest dict."""
    if not isinstance(manifest, dict):
        raise ForgeError("tool.json must be a JSON object")

    name = manifest.get("name")
    if not isinstance(name, str) or not IDENT_RE.fullmatch(name):
        raise ForgeError("name must match ^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")

    kind = manifest.get("kind")
    if kind not in KINDS:
        raise ForgeError("kind must be 'tool' or 'verifier'")

    template = manifest.get("template")
    if template not in TEMPLATES:
        raise ForgeError(f"template must be one of {sorted(TEMPLATES)}")

    version = manifest.get("version", "0.1.0")
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise ForgeError("version must match ^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")

    description = manifest.get("description")
    if (
        not isinstance(description, str)
        or "\n" in description
        or "\r" in description
        or not 1 <= len(description.strip()) <= 240
    ):
        raise ForgeError("description must be a single line of 1..240 characters")
    description = description.strip()

    domain = manifest.get("domain", "general")
    if not isinstance(domain, str) or "\n" in domain or "\r" in domain or not 1 <= len(domain.strip()) <= 64:
        raise ForgeError("domain must be 1..64 single-line characters")
    domain = domain.strip()

    triggers = manifest.get("triggers")
    if not isinstance(triggers, list) or not triggers:
        raise ForgeError("triggers must be a non-empty list of lowercase strings")
    norm_triggers: list[str] = []
    for item in triggers:
        if not isinstance(item, str) or not item.strip() or item != item.lower():
            raise ForgeError("each trigger must be a non-empty lowercase string")
        norm_triggers.append(item.strip())

    action_tier = manifest.get("action_tier", "read")
    if action_tier not in ACTION_TIERS:
        raise ForgeError("action_tier must be 'read', 'reversible', or 'irreversible'")

    entrypoint = _safe_rel_filename(manifest.get("entrypoint", "tool.py"), "entrypoint")
    test_entrypoint = _safe_rel_filename(manifest.get("test_entrypoint", "test_tool.py"), "test_entrypoint")

    input_schema = manifest.get("input_schema")
    if not isinstance(input_schema, dict) or input_schema.get("type") != "object":
        raise ForgeError("input_schema must be a JSON Schema object with type='object'")

    output_schema = manifest.get("output_schema")
    if not isinstance(output_schema, dict) or output_schema.get("type") != "object":
        raise ForgeError("output_schema must be a JSON Schema object with type='object'")

    allow_network = manifest.get("allow_network", False)
    if not isinstance(allow_network, bool):
        raise ForgeError("allow_network must be a boolean")

    allow_domains = manifest.get("allow_domains", [])
    if not isinstance(allow_domains, list) or not all(isinstance(d, str) and d.strip() for d in allow_domains):
        raise ForgeError("allow_domains must be a list of non-empty strings")
    if not allow_network and allow_domains:
        raise ForgeError("allow_domains must be empty when allow_network is False")

    undo_supported = manifest.get("undo_supported", action_tier == "reversible")
    if not isinstance(undo_supported, bool):
        raise ForgeError("undo_supported must be a boolean")
    if action_tier == "reversible" and not undo_supported:
        raise ForgeError("undo_supported must be True when action_tier is 'reversible'")

    ephemeral = manifest.get("ephemeral", False)
    if not isinstance(ephemeral, bool):
        raise ForgeError("ephemeral must be a boolean")

    retire_when = manifest.get("retire_when", "")
    if not isinstance(retire_when, str):
        raise ForgeError("retire_when must be a string")

    author = manifest.get("author", "fleet-agent")
    if not isinstance(author, str) or not author.strip():
        raise ForgeError("author must be non-empty text")

    provenance = manifest.get("provenance", "forged by fleet forge")
    if not isinstance(provenance, str) or not provenance.strip():
        raise ForgeError("provenance must be non-empty text")

    return {
        "name": name,
        "kind": kind,
        "template": template,
        "version": version,
        "description": description,
        "domain": domain,
        "triggers": norm_triggers,
        "action_tier": action_tier,
        "entrypoint": entrypoint,
        "test_entrypoint": test_entrypoint,
        "input_schema": input_schema,
        "output_schema": output_schema,
        "allow_network": allow_network,
        "allow_domains": list(allow_domains),
        "undo_supported": undo_supported,
        "ephemeral": ephemeral,
        "retire_when": retire_when,
        "author": author.strip(),
        "provenance": provenance.strip(),
    }


def _default_triggers(name: str, domain: str, description: str) -> list[str]:
    seen: list[str] = []
    for raw in [name, domain.lower(), *re.findall(r"[a-z0-9]{3,}", description.lower())]:
        if raw not in STOPWORDS and raw not in seen:
            seen.append(raw)
        if len(seen) >= 8:
            break
    return seen or [name]


def _template_schemas(template: str) -> tuple[dict, dict]:
    if template == "tool-cli":
        return (
            {
                "type": "object",
                "properties": {
                    "input": {"type": "string"},
                    "dry_run": {"type": "boolean"},
                    "limit": {"type": "integer"},
                    "compact": {"type": "boolean"},
                },
            },
            {
                "type": "object",
                "properties": {
                    "ok": {"type": "boolean"},
                    "tool": {"type": "string"},
                    "version": {"type": "string"},
                    "result": {"type": "object"},
                },
                "required": ["ok"],
            },
        )
    if template == "verifier-contract":
        return (
            {
                "type": "object",
                "properties": {
                    "target": {"type": "string"},
                    "contract": {"type": "string"},
                    "limit": {"type": "integer"},
                    "compact": {"type": "boolean"},
                },
                "required": ["target"],
            },
            {
                "type": "object",
                "properties": {
                    "ok": {"type": "boolean"},
                    "passed": {"type": "array"},
                    "failed": {"type": "array"},
                },
                "required": ["ok", "passed", "failed"],
            },
        )
    if template == "verifier-visual-bar":
        return (
            {
                "type": "object",
                "properties": {
                    "image": {"type": "string"},
                    "video": {"type": "string"},
                    "dir": {"type": "string"},
                    "min_width": {"type": "integer"},
                    "min_height": {"type": "integer"},
                    "contact_sheet": {"type": "string"},
                },
            },
            {
                "type": "object",
                "properties": {
                    "ok": {"type": "boolean"},
                    "checked": {"type": "array"},
                    "failed": {"type": "array"},
                },
                "required": ["ok", "checked", "failed"],
            },
        )
    return (
        {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "ignores": {"type": "string"},
                "use_sg": {"type": "boolean"},
                "limit": {"type": "integer"},
                "compact": {"type": "boolean"},
            },
            "required": ["target"],
        },
        {
            "type": "object",
            "properties": {
                "ok": {"type": "boolean"},
                "new_violations": {"type": "array"},
                "ignored_remaining": {"type": "integer"},
            },
            "required": ["ok", "new_violations", "ignored_remaining"],
        },
    )


_SHARED_CLI_HEADER = '''#!/usr/bin/env python3
"""{description}"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

TOOL_META = {meta_json}


def emit_error(cause: str, fix: str, *, as_json: bool = False, code: int = 1) -> int:
    if as_json:
        print(json.dumps({{"ok": False, "error": cause, "fix": fix}}))
    print(f"ERROR: {{cause}} | FIX: {{fix}}", file=sys.stderr)
    return code


class AgentArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # pragma: no cover - exercised via subprocess
        print(f"ERROR: {{message}} | FIX: Run with --describe or --help for valid flags.", file=sys.stderr)
        raise SystemExit(2)


def emit_describe() -> int:
    print(json.dumps(TOOL_META, separators=(",", ":")))
    return 0


def emit_result(payload: dict, *, as_json: bool, compact: bool) -> None:
    if as_json or compact:
        print(json.dumps(payload, separators=(",", ":") if compact else None))
    else:
        print(json.dumps(payload, indent=2))
'''


def _render_tool_cli(manifest: dict) -> tuple[str, str]:
    meta = {
        "name": manifest["name"],
        "version": manifest["version"],
        "kind": manifest["kind"],
        "template": manifest["template"],
        "action_tier": manifest["action_tier"],
        "description": manifest["description"],
        "flags": ["--describe", "--json", "--self-test", "--dry-run", "--compact", "--limit", "--input", "--stdin"],
        "input_schema": manifest["input_schema"],
        "output_schema": manifest["output_schema"],
        "undo_supported": manifest["undo_supported"],
        "examples": [
            f"{manifest['name']} --describe",
            f"{manifest['name']} --input '{{\"text\":\"sample\"}}' --json",
        ],
    }
    tool_code = _SHARED_CLI_HEADER.format(
        description=manifest["description"],
        meta_json=repr(meta),
    ) + '''

def run_payload(data: dict, *, dry_run: bool, limit: int, compact: bool) -> dict:
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "tool": TOOL_META["name"],
            "action_tier": TOOL_META["action_tier"],
            "planned_effects": ["process input payload without side effects"],
            "input": data,
        }
    items = data.get("items")
    if isinstance(items, list):
        bounded = items[:limit]
    else:
        bounded = [f"{k}={v}" for k, v in list(data.items())[:limit]]
    result = {"keys": sorted(data.keys())[:limit], "items": bounded}
    if not compact:
        result["echo"] = data
    return {
        "ok": True,
        "tool": TOOL_META["name"],
        "version": TOOL_META["version"],
        "items_count": len(bounded),
        "result": result,
    }


def self_test() -> tuple[bool, dict]:
    pos = run_payload({"text": "ok"}, dry_run=False, limit=10, compact=True)
    pos_ok = bool(pos.get("ok") is True and pos.get("items_count") == 1)
    neg_ok = False
    try:
        json.loads("{invalid-json")
    except ValueError:
        neg_ok = True
    return (pos_ok and neg_ok), {"ok": pos_ok and neg_ok, "positive": pos_ok, "negative": neg_ok}


def parse_input(raw_input: str | None, use_stdin: bool) -> dict:
    raw = raw_input
    if raw is None and (use_stdin or not sys.stdin.isatty()):
        raw = sys.stdin.read()
    if raw is None or not raw.strip():
        return {}
    stripped = raw.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, dict):
            raise ValueError("JSON input must be an object")
        return parsed
    return {"text": stripped}


def main(argv: list[str] | None = None) -> int:
    parser = AgentArgumentParser(description=TOOL_META["description"])
    parser.add_argument("--describe", action="store_true", help="Print tool schema JSON and exit")
    parser.add_argument("--json", action="store_true", help="Emit single-object JSON output")
    parser.add_argument("--self-test", action="store_true", help="Run internal positive+negative contract check")
    parser.add_argument("--dry-run", action="store_true", help="Report planned effects without mutating state")
    parser.add_argument("--compact", action="store_true", help="Compact JSON fields and formatting")
    parser.add_argument("--limit", type=int, default=50, help="Maximum items to include in output")
    parser.add_argument("--input", default=None, help="JSON object or text payload")
    parser.add_argument("--stdin", action="store_true", help="Read payload from stdin")
    args = parser.parse_args(argv)

    if args.describe:
        return emit_describe()
    if args.self_test:
        passed, report = self_test()
        emit_result(report, as_json=args.json, compact=args.compact)
        return 0 if passed else emit_error("Self-test failed", "Inspect self_test() checks.", as_json=False, code=1)
    if args.limit < 1:
        return emit_error("--limit must be >= 1", "Pass --limit 1 or greater.", as_json=args.json, code=2)

    try:
        payload = parse_input(args.input, args.stdin)
    except ValueError as exc:
        return emit_error(f"Invalid input: {exc}", "Pass valid JSON object via --input or --stdin.", as_json=args.json, code=2)

    out = run_payload(payload, dry_run=args.dry_run, limit=args.limit, compact=args.compact)
    emit_result(out, as_json=args.json, compact=args.compact)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

    test_code = '''import json
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ENTRYPOINT = HERE / {entrypoint!r}
CASES_PATH = HERE / "cases.json"


def _run(*args: str, stdin_data: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(ENTRYPOINT), *args],
        input=stdin_data,
        capture_output=True,
        text=True,
        timeout=30,
    )


class ToolContractTests(unittest.TestCase):
    def test_describe_and_self_test(self):
        desc = _run("--describe")
        self.assertEqual(desc.returncode, 0, desc.stderr)
        meta = json.loads(desc.stdout)
        self.assertEqual(meta["name"], {name!r})
        st = _run("--self-test", "--json")
        self.assertEqual(st.returncode, 0, st.stderr)
        self.assertTrue(json.loads(st.stdout)["ok"])

    def test_positive_valid_invocation(self):
        proc = _run("--input", '{{"text":"hello"}}', "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["tool"], {name!r})

    def test_negative_malformed_input(self):
        proc = _run("--input", "{{bad-json", "--json")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ERROR:", proc.stderr)
        self.assertIn("FIX:", proc.stderr)

    def test_feedback_cases(self):
        if not CASES_PATH.is_file():
            return
        cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case.get("id", case.get("note"))):
                proc = _run(*case.get("args", []), stdin_data=case.get("stdin", ""))
                self.assertEqual(proc.returncode, case.get("expect_exit", 0), proc.stderr)
                expected = case.get("expect_json_contains") or {{}}
                if expected:
                    parsed = json.loads(proc.stdout)
                    for key, val in expected.items():
                        self.assertEqual(parsed.get(key), val)


if __name__ == "__main__":
    unittest.main()
'''.format(entrypoint=manifest["entrypoint"], name=manifest["name"])
    return tool_code, test_code


def _render_verifier_contract(manifest: dict) -> tuple[str, str]:
    meta = {
        "name": manifest["name"],
        "version": manifest["version"],
        "kind": manifest["kind"],
        "template": manifest["template"],
        "action_tier": manifest["action_tier"],
        "description": manifest["description"],
        "flags": ["--describe", "--json", "--self-test", "--dry-run", "--compact", "--limit", "--target", "--contract"],
        "input_schema": manifest["input_schema"],
        "output_schema": manifest["output_schema"],
        "undo_supported": manifest["undo_supported"],
        "examples": [
            f"{manifest['name']} --describe",
            f"{manifest['name']} --target ./build --contract ./contract.json --json",
        ],
    }
    tool_code = _SHARED_CLI_HEADER.format(
        description=manifest["description"],
        meta_json=repr(meta),
    ) + '''
import re
import tempfile


def load_contract(target: Path, contract_arg: str | None) -> dict:
    if contract_arg:
        p = Path(contract_arg)
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
        if contract_arg.strip().startswith("{"):
            return json.loads(contract_arg)
        raise ValueError(f"Contract file not found: {contract_arg}")
    default_contract = target / "contract.json"
    if default_contract.is_file():
        return json.loads(default_contract.read_text(encoding="utf-8"))
    return {}


def verify_target(target: Path, contract: dict, *, limit: int = 50) -> dict:
    passed: list[dict] = []
    failed: list[dict] = []

    if not target.is_dir():
        failed.append({"check": "target_dir", "detail": f"missing directory: {target}"})
        return {"ok": False, "target": str(target), "passed": passed, "failed": failed}

    files = [p for p in target.rglob("*") if p.is_file()]
    if files:
        passed.append({"check": "non_empty_target", "count": len(files)})
    else:
        failed.append({"check": "non_empty_target", "detail": "target directory contains no files"})

    for rel in contract.get("required_files", []):
        candidate = target / rel
        if candidate.is_file():
            passed.append({"check": "required_file", "path": rel})
        else:
            failed.append({"check": "required_file", "path": rel, "detail": "missing required file"})

    forbidden = [re.compile(pat) for pat in contract.get("forbidden_patterns", [])]
    if forbidden:
        hits = 0
        for fpath in sorted(files):
            if fpath.name == "contract.json" or fpath.stat().st_size > 1024 * 1024:
                continue
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for pat in forbidden:
                if pat.search(text):
                    hits += 1
                    failed.append({"check": "forbidden_pattern", "path": str(fpath.relative_to(target)), "pattern": pat.pattern})
        if hits == 0:
            passed.append({"check": "forbidden_patterns", "patterns": len(forbidden)})

    for receipt in contract.get("receipts", []):
        r_name = receipt.get("name", "command")
        r_code = receipt.get("exit_code", 1)
        if r_code == 0:
            passed.append({"check": "receipt", "name": r_name})
        else:
            failed.append({"check": "receipt", "name": r_name, "exit_code": r_code})

    return {
        "ok": len(failed) == 0,
        "target": str(target),
        "passed": passed[:limit],
        "failed": failed[:limit],
    }


def self_test() -> tuple[bool, dict]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        good = root / "good"
        good.mkdir()
        (good / "README.md").write_text("clean build\\n", encoding="utf-8")
        pos = verify_target(good, {"required_files": ["README.md"], "forbidden_patterns": ["TODO_BROKEN"]})

        bad = root / "bad"
        bad.mkdir()
        (bad / "notes.txt").write_text("TODO_BROKEN\\n", encoding="utf-8")
        neg = verify_target(bad, {"required_files": ["README.md"], "forbidden_patterns": ["TODO_BROKEN"]})
    ok = bool(pos["ok"] is True and neg["ok"] is False and len(neg["failed"]) >= 2)
    return ok, {"ok": ok, "positive_ok": pos["ok"], "negative_rejected": not neg["ok"]}


def main(argv: list[str] | None = None) -> int:
    parser = AgentArgumentParser(description=TOOL_META["description"])
    parser.add_argument("--describe", action="store_true", help="Print schema JSON and exit")
    parser.add_argument("--json", action="store_true", help="Emit single-object JSON output")
    parser.add_argument("--self-test", action="store_true", help="Run internal positive+negative contract check")
    parser.add_argument("--dry-run", action="store_true", help="Report planned checks without running")
    parser.add_argument("--compact", action="store_true", help="Compact JSON output")
    parser.add_argument("--limit", type=int, default=50, help="Max findings per list")
    parser.add_argument("--target", default=".", help="Target directory to verify")
    parser.add_argument("--contract", default=None, help="Contract JSON path or inline JSON")
    args = parser.parse_args(argv)

    if args.describe:
        return emit_describe()
    if args.self_test:
        passed, report = self_test()
        emit_result(report, as_json=args.json, compact=args.compact)
        return 0 if passed else emit_error("Self-test failed", "Inspect verify_target().", as_json=False, code=1)

    target = Path(args.target)
    if args.dry_run:
        emit_result({"ok": True, "dry_run": True, "planned_effects": [f"verify contract in {target}"]}, as_json=args.json, compact=args.compact)
        return 0

    try:
        contract = load_contract(target, args.contract)
    except ValueError as exc:
        return emit_error(f"Invalid contract: {exc}", "Provide valid JSON via --contract.", as_json=args.json, code=2)

    report = verify_target(target, contract, limit=max(1, args.limit))
    emit_result(report, as_json=args.json, compact=args.compact)
    if not report["ok"]:
        return emit_error(f"Contract verification failed ({len(report['failed'])} checks)", "Fix failed items in target and re-run.", as_json=False, code=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

    test_code = '''import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ENTRYPOINT = HERE / {entrypoint!r}
CASES_PATH = HERE / "cases.json"


def _run(*args: str, stdin_data: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(ENTRYPOINT), *args],
        input=stdin_data,
        capture_output=True,
        text=True,
        timeout=30,
    )


class VerifierContractTests(unittest.TestCase):
    def test_describe_and_self_test(self):
        desc = _run("--describe")
        self.assertEqual(desc.returncode, 0, desc.stderr)
        self.assertEqual(json.loads(desc.stdout)["kind"], "verifier")
        st = _run("--self-test", "--json")
        self.assertEqual(st.returncode, 0, st.stderr)
        self.assertTrue(json.loads(st.stdout)["ok"])

    def test_positive_passing_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            (target / "README.md").write_text("shipped cleanly\\n", encoding="utf-8")
            (target / "contract.json").write_text(
                json.dumps({{"required_files": ["README.md"], "forbidden_patterns": ["FIXME_FAIL"]}}),
                encoding="utf-8",
            )
            proc = _run("--target", str(target), "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["failed"], [])

    def test_negative_planted_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            (target / "bad.py").write_text("# FIXME_FAIL\\n", encoding="utf-8")
            (target / "contract.json").write_text(
                json.dumps({{"required_files": ["README.md"], "forbidden_patterns": ["FIXME_FAIL"]}}),
                encoding="utf-8",
            )
            proc = _run("--target", str(target), "--json")
            self.assertNotEqual(proc.returncode, 0)
            data = json.loads(proc.stdout)
            self.assertFalse(data["ok"])
            self.assertTrue(len(data["failed"]) >= 2)
            self.assertIn("ERROR:", proc.stderr)
            self.assertIn("FIX:", proc.stderr)

    def test_feedback_cases(self):
        if not CASES_PATH.is_file():
            return
        cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case.get("id", case.get("note"))):
                proc = _run(*case.get("args", []), stdin_data=case.get("stdin", ""))
                self.assertEqual(proc.returncode, case.get("expect_exit", 0), proc.stderr)
                expected = case.get("expect_json_contains") or {{}}
                if expected:
                    parsed = json.loads(proc.stdout)
                    for key, val in expected.items():
                        self.assertEqual(parsed.get(key), val)


if __name__ == "__main__":
    unittest.main()
'''.format(entrypoint=manifest["entrypoint"])
    return tool_code, test_code


def _render_verifier_visual_bar(manifest: dict) -> tuple[str, str]:
    meta = {
        "name": manifest["name"],
        "version": manifest["version"],
        "kind": manifest["kind"],
        "template": manifest["template"],
        "action_tier": manifest["action_tier"],
        "description": manifest["description"],
        "flags": [
            "--describe", "--json", "--self-test", "--dry-run", "--compact", "--limit",
            "--image", "--video", "--dir", "--min-width", "--min-height", "--contact-sheet",
        ],
        "input_schema": manifest["input_schema"],
        "output_schema": manifest["output_schema"],
        "undo_supported": manifest["undo_supported"],
        "examples": [
            f"{manifest['name']} --describe",
            f"{manifest['name']} --image ./render.png --min-width 64 --min-height 64 --json",
        ],
    }
    tool_code = _SHARED_CLI_HEADER.format(
        description=manifest["description"],
        meta_json=repr(meta),
    ) + '''
import shutil
import struct
import subprocess
import tempfile
import zlib

IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
VIDEO_EXTS = {".mp4", ".mov", ".webm"}


def _inspect_png(data: bytes) -> dict:
    if len(data) < 33 or data[:8] != b"\\x89PNG\\r\\n\\x1a\\n":
        return {"ok": False, "reason": "corrupt PNG signature"}
    pos = 8
    width = height = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if len(chunk) < length:
            return {"ok": False, "reason": "truncated PNG chunk"}
        if ctype == b"IHDR" and len(chunk) >= 8:
            width, height = struct.unpack(">II", chunk[:8])
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
        pos += 12 + length
    if width <= 0 or height <= 0 or not idat:
        return {"ok": False, "reason": "missing PNG dimensions or pixel data"}
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error:
        return {"ok": False, "reason": "corrupt PNG zlib stream"}
    row_stride = max(1, len(raw) // height)
    sample_pixels: set[bytes] = set()
    for row in range(height):
        start = row * row_stride + 1
        row_bytes = raw[start:start + row_stride - 1]
        for idx in range(0, len(row_bytes), 3):
            sample_pixels.add(row_bytes[idx:idx + 3])
            if len(sample_pixels) > 1:
                break
        if len(sample_pixels) > 1:
            break
    if len(sample_pixels) <= 1:
        return {"ok": False, "width": width, "height": height, "reason": "blank or solid 1-color image"}
    return {"ok": True, "format": "png", "width": width, "height": height}


def _inspect_jpeg(data: bytes) -> dict:
    if len(data) < 4 or data[:2] != b"\\xff\\xd8":
        return {"ok": False, "reason": "corrupt JPEG signature"}
    i = 2
    width = height = 0
    while i + 4 < len(data):
        if data[i] != 0xFF:
            break
        marker = data[i + 1]
        if marker in (0xD8, 0xD9):
            i += 2
            continue
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC2) and i + 9 < len(data):
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            break
        i += 2 + max(2, seg_len)
    if width <= 0 or height <= 0:
        return {"ok": False, "reason": "missing JPEG dimensions"}
    return {"ok": True, "format": "jpeg", "width": width, "height": height}


def check_image(path: Path, min_w: int, min_h: int) -> dict:
    if not path.is_file():
        return {"ok": False, "path": str(path), "reason": "file does not exist"}
    data = path.read_bytes()
    if path.suffix.lower() == ".png":
        info = _inspect_png(data)
    elif path.suffix.lower() in (".jpg", ".jpeg"):
        info = _inspect_jpeg(data)
    else:
        return {"ok": False, "path": str(path), "reason": f"unsupported image format {path.suffix}"}
    if info.get("ok") and (info.get("width", 0) < min_w or info.get("height", 0) < min_h):
        info = {"ok": False, "width": info.get("width", 0), "height": info.get("height", 0), "reason": "below minimum dimensions"}
    info["path"] = str(path)
    return info


def check_video(path: Path, min_w: int, min_h: int, contact_sheet: Path | None = None) -> dict:
    if not path.is_file():
        return {"ok": False, "path": str(path), "reason": "file does not exist"}
    data = path.read_bytes()[:65536]
    if path.suffix.lower() in (".mp4", ".mov") and b"ftyp" not in data[:64]:
        return {"ok": False, "path": str(path), "reason": "corrupt MP4/MOV header (missing ftyp)"}
    ffprobe = shutil.which("ffprobe")
    width = height = 0
    if ffprobe:
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=15,
        )
        if probe.returncode != 0:
            return {"ok": False, "path": str(path), "reason": "ffprobe rejected video stream"}
        streams = json.loads(probe.stdout or "{}").get("streams", [])
        if not streams:
            return {"ok": False, "path": str(path), "reason": "no video stream found"}
        width = int(streams[0].get("width", 0))
        height = int(streams[0].get("height", 0))
        if width < min_w or height < min_h:
            return {"ok": False, "path": str(path), "width": width, "height": height, "reason": "video below minimum dimensions"}
    if contact_sheet is not None and shutil.which("ffmpeg"):
        subprocess.run(
            [shutil.which("ffmpeg"), "-y", "-i", str(path), "-vf", "fps=1,scale=320:-1,tile=2x2", "-frames:v", "1", str(contact_sheet)],
            capture_output=True, text=True, timeout=20,
        )
    return {"ok": True, "path": str(path), "format": path.suffix.lstrip("."), "width": width, "height": height}


def make_test_png(path: Path, width: int = 8, height: int = 8, solid: bool = False) -> None:
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            if solid:
                row.extend((128, 128, 128))
            else:
                row.extend(((x * 31) % 256, (y * 31) % 256, ((x + y) * 17) % 256))
        rows.append(bytes(row))
    raw = b"".join(rows)
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    path.write_bytes(png)


def self_test() -> tuple[bool, dict]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        good = root / "good.png"
        blank = root / "blank.png"
        make_test_png(good, solid=False)
        make_test_png(blank, solid=True)
        pos = check_image(good, 4, 4)
        neg = check_image(blank, 4, 4)
    ok = bool(pos["ok"] is True and neg["ok"] is False)
    return ok, {"ok": ok, "positive_ok": pos["ok"], "negative_rejected": not neg["ok"]}


def main(argv: list[str] | None = None) -> int:
    parser = AgentArgumentParser(description=TOOL_META["description"])
    parser.add_argument("--describe", action="store_true", help="Print schema JSON and exit")
    parser.add_argument("--json", action="store_true", help="Emit single-object JSON output")
    parser.add_argument("--self-test", action="store_true", help="Run internal positive+negative visual check")
    parser.add_argument("--dry-run", action="store_true", help="Report planned visual checks")
    parser.add_argument("--compact", action="store_true", help="Compact JSON output")
    parser.add_argument("--limit", type=int, default=50, help="Max files to inspect")
    parser.add_argument("--image", default=None, help="Path to image file")
    parser.add_argument("--video", default=None, help="Path to video file")
    parser.add_argument("--dir", default=None, help="Directory of media files")
    parser.add_argument("--min-width", type=int, default=1, help="Minimum width in pixels")
    parser.add_argument("--min-height", type=int, default=1, help="Minimum height in pixels")
    parser.add_argument("--contact-sheet", default=None, help="Optional contact sheet PNG path")
    args = parser.parse_args(argv)

    if args.describe:
        return emit_describe()
    if args.self_test:
        passed, report = self_test()
        emit_result(report, as_json=args.json, compact=args.compact)
        return 0 if passed else emit_error("Self-test failed", "Inspect visual bar checks.", as_json=False, code=1)
    if args.dry_run:
        emit_result({"ok": True, "dry_run": True, "planned_effects": ["inspect media headers and pixel variance"]}, as_json=args.json, compact=args.compact)
        return 0

    checked: list[dict] = []
    if args.image:
        checked.append(check_image(Path(args.image), args.min_width, args.min_height))
    if args.video:
        cs = Path(args.contact_sheet) if args.contact_sheet else None
        checked.append(check_video(Path(args.video), args.min_width, args.min_height, contact_sheet=cs))
    if args.dir:
        d = Path(args.dir)
        if not d.is_dir():
            return emit_error(f"Directory not found: {d}", "Pass a valid --dir path.", as_json=args.json, code=2)
        for p in sorted(d.rglob("*"))[:max(1, args.limit)]:
            if p.suffix.lower() in IMAGE_EXTS:
                checked.append(check_image(p, args.min_width, args.min_height))
            elif p.suffix.lower() in VIDEO_EXTS:
                checked.append(check_video(p, args.min_width, args.min_height))

    if not checked:
        return emit_error("No media inputs provided or found", "Pass --image, --video, or --dir with media files.", as_json=args.json, code=2)

    failed = [item for item in checked if not item.get("ok")]
    report = {"ok": len(failed) == 0, "checked": checked[:args.limit], "failed": failed[:args.limit]}
    emit_result(report, as_json=args.json, compact=args.compact)
    if failed:
        return emit_error(f"Visual bar failed ({len(failed)} items)", "Fix corrupt, undersized, or blank media and re-run.", as_json=False, code=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

    test_code = '''import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

HERE = Path(__file__).resolve().parent
ENTRYPOINT = HERE / {entrypoint!r}
CASES_PATH = HERE / "cases.json"


def _write_png(path: Path, width: int = 16, height: int = 16, solid: bool = False) -> None:
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            if solid:
                row.extend((0, 0, 0))
            else:
                row.extend(((x * 15) % 256, (y * 15) % 256, ((x + y) * 7) % 256))
        rows.append(bytes(row))
    raw = b"".join(rows)
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _run(*args: str, stdin_data: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(ENTRYPOINT), *args],
        input=stdin_data,
        capture_output=True,
        text=True,
        timeout=30,
    )


class VerifierVisualBarTests(unittest.TestCase):
    def test_describe_and_self_test(self):
        desc = _run("--describe")
        self.assertEqual(desc.returncode, 0, desc.stderr)
        self.assertEqual(json.loads(desc.stdout)["template"], "verifier-visual-bar")
        st = _run("--self-test", "--json")
        self.assertEqual(st.returncode, 0, st.stderr)
        self.assertTrue(json.loads(st.stdout)["ok"])

    def test_positive_valid_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "valid.png"
            _write_png(img, 16, 16, solid=False)
            proc = _run("--image", str(img), "--min-width", "16", "--min-height", "16", "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])

    def test_negative_blank_and_corrupt_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            blank = Path(tmp) / "blank.png"
            _write_png(blank, 16, 16, solid=True)
            proc_blank = _run("--image", str(blank), "--json")
            self.assertNotEqual(proc_blank.returncode, 0)
            self.assertFalse(json.loads(proc_blank.stdout)["ok"])
            self.assertIn("ERROR:", proc_blank.stderr)
            self.assertIn("FIX:", proc_blank.stderr)

            corrupt = Path(tmp) / "corrupt.png"
            corrupt.write_bytes(b"not-a-png")
            proc_corrupt = _run("--image", str(corrupt), "--json")
            self.assertNotEqual(proc_corrupt.returncode, 0)
            self.assertFalse(json.loads(proc_corrupt.stdout)["ok"])

    def test_feedback_cases(self):
        if not CASES_PATH.is_file():
            return
        cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case.get("id", case.get("note"))):
                proc = _run(*case.get("args", []), stdin_data=case.get("stdin", ""))
                self.assertEqual(proc.returncode, case.get("expect_exit", 0), proc.stderr)
                expected = case.get("expect_json_contains") or {{}}
                if expected:
                    parsed = json.loads(proc.stdout)
                    for key, val in expected.items():
                        self.assertEqual(parsed.get(key), val)


if __name__ == "__main__":
    unittest.main()
'''.format(entrypoint=manifest["entrypoint"])
    return tool_code, test_code


def _render_verifier_ast_lint(manifest: dict) -> tuple[str, str]:
    meta = {
        "name": manifest["name"],
        "version": manifest["version"],
        "kind": manifest["kind"],
        "template": manifest["template"],
        "action_tier": manifest["action_tier"],
        "description": manifest["description"],
        "flags": ["--describe", "--json", "--self-test", "--dry-run", "--compact", "--limit", "--target", "--ignores", "--use-sg"],
        "input_schema": manifest["input_schema"],
        "output_schema": manifest["output_schema"],
        "undo_supported": manifest["undo_supported"],
        "examples": [
            f"{manifest['name']} --describe",
            f"{manifest['name']} --target ./src --ignores ./lint-ignores.json --json",
        ],
    }
    tool_code = _SHARED_CLI_HEADER.format(
        description=manifest["description"],
        meta_json=repr(meta),
    ) + '''
import ast
import shutil
import subprocess
import tempfile


def _load_ignores(target: Path, ignores_arg: str | None) -> set[str]:
    path = Path(ignores_arg) if ignores_arg else (target / "lint-ignores.json" if target.is_dir() else None)
    if path is None or not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_items = data.get("ignores", []) if isinstance(data, dict) else data
    keys: set[str] = set()
    for item in raw_items:
        if isinstance(item, str):
            keys.add(item)
        elif isinstance(item, dict):
            keys.add(f"{item.get('path', '')}:{item.get('rule', '')}")
    return keys


def scan_python_ast(path: Path, rel: str) -> list[dict]:
    violations: list[dict] = []
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=rel)
    except SyntaxError as exc:
        return [{"path": rel, "line": exc.lineno or 1, "rule": "syntax-error", "message": str(exc.msg)}]

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                violations.append({"path": rel, "line": node.lineno, "rule": "bare-except", "message": "Use explicit exception type instead of bare except:"})
            if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                violations.append({"path": rel, "line": node.lineno, "rule": "silent-except-pass", "message": "Do not silently swallow exceptions with pass"})
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defaults = list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]
            for default in defaults:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    violations.append({"path": rel, "line": node.lineno, "rule": "mutable-default-arg", "message": f"Avoid mutable default argument in {node.name}()"})
    return violations


def lint_target(target: Path, ignores: set[str], *, use_sg: bool = False, limit: int = 50) -> dict:
    if not target.exists():
        raise ValueError(f"Target does not exist: {target}")
    py_files = [target] if target.is_file() else sorted(p for p in target.rglob("*.py") if p.is_file())
    base = target.parent if target.is_file() else target

    all_violations: list[dict] = []
    for fpath in py_files:
        rel = fpath.relative_to(base).as_posix()
        all_violations.extend(scan_python_ast(fpath, rel))

    if use_sg and shutil.which("sg"):
        sg_proc = subprocess.run(
            [shutil.which("sg"), "--pattern", "except: pass", "--lang", "python", "--json", str(target)],
            capture_output=True, text=True, timeout=15,
        )
        if sg_proc.returncode == 0 and sg_proc.stdout.strip().startswith("["):
            for match in json.loads(sg_proc.stdout):
                all_violations.append({"path": match.get("file", str(target)), "line": 1, "rule": "sg-bare-except", "message": "ast-grep matched bare except"})

    matched_ignores: set[str] = set()
    new_violations: list[dict] = []
    for item in all_violations:
        key = f"{item['path']}:{item['rule']}"
        line_key = f"{item['path']}:{item['line']}:{item['rule']}"
        if key in ignores:
            matched_ignores.add(key)
        elif line_key in ignores:
            matched_ignores.add(line_key)
        else:
            new_violations.append(item)

    stale_ignores = sorted(ignores - matched_ignores)
    return {
        "ok": len(new_violations) == 0,
        "new_violations": new_violations[:limit],
        "ignored_remaining": len(matched_ignores),
        "stale_ignores": stale_ignores[:limit],
        "files_scanned": len(py_files),
    }


def self_test() -> tuple[bool, dict]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        clean = root / "clean.py"
        clean.write_text("def add(a: int, b: int) -> int:\\n    return a + b\\n", encoding="utf-8")
        pos = lint_target(clean, set())

        dirty = root / "dirty.py"
        dirty.write_text("def bad(x=[]):\\n    try:\\n        return x\\n    except:\\n        pass\\n", encoding="utf-8")
        neg = lint_target(dirty, set())
    ok = bool(pos["ok"] is True and neg["ok"] is False and len(neg["new_violations"]) >= 2)
    return ok, {"ok": ok, "positive_ok": pos["ok"], "negative_rejected": not neg["ok"]}


def main(argv: list[str] | None = None) -> int:
    parser = AgentArgumentParser(description=TOOL_META["description"])
    parser.add_argument("--describe", action="store_true", help="Print schema JSON and exit")
    parser.add_argument("--json", action="store_true", help="Emit single-object JSON output")
    parser.add_argument("--self-test", action="store_true", help="Run internal positive+negative AST lint check")
    parser.add_argument("--dry-run", action="store_true", help="Report planned AST scan")
    parser.add_argument("--compact", action="store_true", help="Compact JSON output")
    parser.add_argument("--limit", type=int, default=50, help="Max violations to emit")
    parser.add_argument("--target", default=".", help="Python file or directory to lint")
    parser.add_argument("--ignores", default=None, help="Path to shrinking ignores JSON file")
    parser.add_argument("--use-sg", action="store_true", help="Also run ast-grep (sg) if available")
    args = parser.parse_args(argv)

    if args.describe:
        return emit_describe()
    if args.self_test:
        passed, report = self_test()
        emit_result(report, as_json=args.json, compact=args.compact)
        return 0 if passed else emit_error("Self-test failed", "Inspect scan_python_ast().", as_json=False, code=1)

    target = Path(args.target)
    if args.dry_run:
        emit_result({"ok": True, "dry_run": True, "planned_effects": [f"AST lint {target}"]}, as_json=args.json, compact=args.compact)
        return 0

    try:
        ignores = _load_ignores(target, args.ignores)
        report = lint_target(target, ignores, use_sg=args.use_sg, limit=max(1, args.limit))
    except ValueError as exc:
        return emit_error(str(exc), "Pass an existing Python file/dir via --target and valid --ignores JSON.", as_json=args.json, code=2)

    emit_result(report, as_json=args.json, compact=args.compact)
    if not report["ok"]:
        return emit_error(f"AST lint found {len(report['new_violations'])} new violation(s)", "Fix reported AST anti-patterns and re-run.", as_json=False, code=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

    test_code = '''import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ENTRYPOINT = HERE / {entrypoint!r}
CASES_PATH = HERE / "cases.json"


def _run(*args: str, stdin_data: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(ENTRYPOINT), *args],
        input=stdin_data,
        capture_output=True,
        text=True,
        timeout=30,
    )


class VerifierAstLintTests(unittest.TestCase):
    def test_describe_and_self_test(self):
        desc = _run("--describe")
        self.assertEqual(desc.returncode, 0, desc.stderr)
        self.assertEqual(json.loads(desc.stdout)["template"], "verifier-ast-lint")
        st = _run("--self-test", "--json")
        self.assertEqual(st.returncode, 0, st.stderr)
        self.assertTrue(json.loads(st.stdout)["ok"])

    def test_positive_clean_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean = Path(tmp) / "clean.py"
            clean.write_text("def square(n: int) -> int:\\n    return n * n\\n", encoding="utf-8")
            proc = _run("--target", str(clean), "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["new_violations"], [])

    def test_negative_planted_antipattern(self):
        with tempfile.TemporaryDirectory() as tmp:
            dirty = Path(tmp) / "dirty.py"
            dirty.write_text("def broken(acc=[]):\\n    try:\\n        return acc\\n    except:\\n        pass\\n", encoding="utf-8")
            proc = _run("--target", str(dirty), "--json")
            self.assertNotEqual(proc.returncode, 0)
            data = json.loads(proc.stdout)
            self.assertFalse(data["ok"])
            self.assertTrue(len(data["new_violations"]) >= 2)
            self.assertIn("ERROR:", proc.stderr)
            self.assertIn("FIX:", proc.stderr)

    def test_feedback_cases(self):
        if not CASES_PATH.is_file():
            return
        cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case.get("id", case.get("note"))):
                proc = _run(*case.get("args", []), stdin_data=case.get("stdin", ""))
                self.assertEqual(proc.returncode, case.get("expect_exit", 0), proc.stderr)
                expected = case.get("expect_json_contains") or {{}}
                if expected:
                    parsed = json.loads(proc.stdout)
                    for key, val in expected.items():
                        self.assertEqual(parsed.get(key), val)


if __name__ == "__main__":
    unittest.main()
'''.format(entrypoint=manifest["entrypoint"])
    return tool_code, test_code


def _render_tool_skill(manifest: dict) -> str:
    lines = [
        f"# {manifest['name']}",
        "",
        f"- Kind: `{manifest['kind']}` (`{manifest['template']}`)",
        f"- Domain: `{manifest['domain']}` | Action tier: `{manifest['action_tier']}`",
        f"- Description: {manifest['description']}",
        "",
        "## Contract Flags",
        "- `--describe`: emit JSON schema and metadata",
        "- `--json` / `--compact` / `--limit N`: bounded machine output",
        "- `--self-test`: run internal positive + negative check",
        "- `--dry-run`: preview planned effects without mutating state",
        "",
        "## Run",
        f"- `fleet forge run {manifest['name']} -- --json`",
    ]
    return "\n".join(lines) + "\n"


def scaffold(
    name: str,
    *,
    template: str = "tool-cli",
    description: str,
    domain: str = "general",
    triggers: list[str] | None = None,
    action_tier: str = "read",
    allow_network: bool = False,
    ephemeral: bool = False,
    retire_when: str = "",
    author: str = "fleet-agent",
    state_root: Path | None = None,
    overwrite: bool = False,
) -> dict:
    """Scaffold a new forged tool or verifier workspace from a starter template."""
    if template not in TEMPLATES:
        raise ForgeError(f"Unknown template '{template}'. Choose from {sorted(TEMPLATES)}")
    kind = "tool" if template == "tool-cli" else "verifier"
    input_schema, output_schema = _template_schemas(template)
    resolved_triggers = (
        _default_triggers(name, domain, description)
        if triggers is None
        else [t.strip().lower() for t in triggers if isinstance(t, str) and t.strip()]
    )

    manifest = validate_manifest({
        "name": name,
        "kind": kind,
        "template": template,
        "version": "0.1.0",
        "description": description,
        "domain": domain,
        "triggers": resolved_triggers,
        "action_tier": action_tier,
        "entrypoint": "tool.py",
        "test_entrypoint": "test_tool.py",
        "input_schema": input_schema,
        "output_schema": output_schema,
        "allow_network": allow_network,
        "allow_domains": [],
        "undo_supported": action_tier == "reversible",
        "ephemeral": ephemeral,
        "retire_when": retire_when,
        "author": author,
        "provenance": f"forged by fleet forge ({template})",
    })

    fdir = forge_dir(state_root)
    _ensure_layout(fdir)
    ws = fdir / "workspace" / name
    if ws.exists():
        if not overwrite:
            raise ForgeError(f"Workspace already exists for '{name}'; pass overwrite=True to replace")
        shutil.rmtree(ws)
    ws.mkdir(parents=True, mode=0o700)

    if template == "tool-cli":
        tool_src, test_src = _render_tool_cli(manifest)
    elif template == "verifier-contract":
        tool_src, test_src = _render_verifier_contract(manifest)
    elif template == "verifier-visual-bar":
        tool_src, test_src = _render_verifier_visual_bar(manifest)
    else:
        tool_src, test_src = _render_verifier_ast_lint(manifest)

    _atomic_write_json(ws / "tool.json", manifest, mode=0o600)
    _atomic_write_bytes(ws / "tool.py", tool_src.encode("utf-8"), mode=0o700)
    _atomic_write_bytes(ws / "test_tool.py", test_src.encode("utf-8"), mode=0o600)
    _atomic_write_json(ws / "cases.json", [], mode=0o600)
    _atomic_write_bytes(ws / "SKILL.md", _render_tool_skill(manifest).encode("utf-8"), mode=0o600)

    return {
        "ok": True,
        "name": name,
        "kind": kind,
        "template": template,
        "workspace": str(ws),
        "manifest": manifest,
    }


def _imported_names(tree: ast.AST) -> tuple[set[str], dict[str, str], list[str]]:
    """Return (imported_modules, alias_to_fullname, network_modules_imported)."""
    modules: set[str] = set()
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod:
                modules.add(mod)
            for alias in node.names:
                full = f"{mod}.{alias.name}" if mod else alias.name
                modules.add(full)
                aliases[alias.asname or alias.name] = full
    return modules, aliases, []


def _call_target_name(node: ast.Call, aliases: dict[str, str]) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return aliases.get(func.id, func.id)
    parts: list[str] = []
    cur = func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        root = aliases.get(cur.id, cur.id)
        parts.append(root)
        return ".".join(reversed(parts))
    return ""


def safety_scan(workspace: Path) -> dict:
    """Run pure-stdlib AST + regex safety & detonation gate over a workspace."""
    root = Path(workspace)
    if root.is_symlink() or not root.is_dir():
        return {"ok": False, "violations": [f"workspace must be a non-symlink directory: {root}"], "files_checked": 0}

    violations: list[str] = []
    files_checked = 0
    allow_network = False

    manifest_path = root / "tool.json"
    if manifest_path.is_file() and not manifest_path.is_symlink():
        try:
            allow_network = bool(json.loads(manifest_path.read_text(encoding="utf-8")).get("allow_network", False))
        except (OSError, ValueError):
            pass

    def _on_walk_error(exc: OSError) -> None:
        violations.append(f"traversal error: {exc}")

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False, onerror=_on_walk_error):
        dirnames.sort()
        filenames.sort()
        for dname in dirnames:
            dpath = Path(dirpath) / dname
            if ".." in dname:
                violations.append(f"unsafe directory component '..': {dpath}")
            if dpath.is_symlink():
                violations.append(f"symlink rejected: {dpath.relative_to(root).as_posix()}")

        for fname in filenames:
            fpath = Path(dirpath) / fname
            rel = fpath.relative_to(root).as_posix()
            if ".." in fname:
                violations.append(f"unsafe file component '..': {rel}")
                continue
            if fpath.is_symlink():
                violations.append(f"symlink rejected: {rel}")
                continue

            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            try:
                fd = os.open(fpath, flags)
                with os.fdopen(fd, "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode):
                        violations.append(f"non-regular file rejected: {rel}")
                        continue
                    if info.st_size > MAX_SCAN_FILE_BYTES:
                        violations.append(f"file exceeds 1 MiB limit: {rel}")
                        continue
                    raw = stream.read(MAX_SCAN_FILE_BYTES + 1)
            except OSError as exc:
                violations.append(f"unreadable file {rel}: {exc}")
                continue

            if len(raw) > MAX_SCAN_FILE_BYTES:
                violations.append(f"file exceeds 1 MiB limit: {rel}")
                continue

            if fpath.suffix.lower() not in SCAN_TEXT_SUFFIXES:
                continue

            files_checked += 1
            text = raw.decode("utf-8", errors="replace")

            for label, pat in SECRET_PATH_PATTERNS + DANGEROUS_PRIMITIVE_PATTERNS:
                if pat.search(text):
                    violations.append(f"{rel}: blocked {label}")

            if fpath.suffix.lower() == ".py":
                try:
                    tree = ast.parse(text, filename=rel)
                except SyntaxError as exc:
                    violations.append(f"{rel}: SyntaxError at line {exc.lineno}: {exc.msg}")
                    continue

                imported, aliases, _ = _imported_names(tree)
                if "ctypes" in imported or any(mod.startswith("ctypes.") for mod in imported):
                    violations.append(f"{rel}: blocked ctypes import")

                if not allow_network:
                    for mod in sorted(imported):
                        if mod in BLOCKED_NETWORK_MODULES or any(
                            mod.startswith(f"{blocked}.") for blocked in BLOCKED_NETWORK_MODULES
                        ):
                            violations.append(f"{rel}: network import '{mod}' disallowed when allow_network=False")

                for node in ast.walk(tree):
                    if isinstance(node, ast.Call):
                        target = _call_target_name(node, aliases)
                        if target in ("eval", "exec", "builtins.eval", "builtins.exec"):
                            violations.append(f"{rel}:{node.lineno}: blocked dynamic execution call '{target}()'")
                        elif target in ("os.system", "posix.system"):
                            violations.append(f"{rel}:{node.lineno}: blocked '{target}()'")
                        elif target == "ctypes" or target.startswith("ctypes."):
                            violations.append(f"{rel}:{node.lineno}: blocked ctypes call '{target}()'")
                        elif target.startswith("subprocess.") or target in ("Popen", "run", "call", "check_call", "check_output"):
                            for kw in node.keywords:
                                if kw.arg == "shell" and not (
                                    isinstance(kw.value, ast.Constant) and kw.value.value is False
                                ):
                                    violations.append(f"{rel}:{node.lineno}: blocked subprocess(..., shell=True)")

    return {
        "ok": len(violations) == 0,
        "violations": violations,
        "files_checked": files_checked,
    }


def _tree_sha256(workspace: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(workspace).as_posix()
        if rel == ".last_verify.json" or "__pycache__" in path.parts:
            continue
        h.update(rel.encode("utf-8"))
        h.update(b"\x00")
        h.update(path.read_bytes())
        h.update(b"\x00")
    return h.hexdigest()


def _probe_sandbox_wrapper(allow_network: bool, tmp_sandbox: Path) -> tuple[list[str], str]:
    if allow_network:
        return [], "allowed"
    bwrap = shutil.which("bwrap")
    if bwrap:
        probe = subprocess.run(
            [bwrap, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-net", "true"],
            capture_output=True, text=True, timeout=5,
        )
        if probe.returncode == 0:
            return [
                bwrap, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                "--bind", str(tmp_sandbox), str(tmp_sandbox), "--unshare-net",
            ], "namespace"
    unshare = shutil.which("unshare")
    if unshare:
        probe = subprocess.run([unshare, "-n", "true"], capture_output=True, text=True, timeout=5)
        if probe.returncode == 0:
            return [unshare, "-n"], "namespace"
    return [], "ast_only"


def _extract_test_methods(test_path: Path) -> list[str]:
    tree = ast.parse(test_path.read_text(encoding="utf-8"), filename=test_path.name)
    methods: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name.startswith("test_"):
                    methods.append(item.name)
    return methods


def _check_positive_negative_proof(
    test_path: Path,
    cases_path: Path,
    unittest_output: str,
) -> tuple[bool, bool, int, str]:
    ran_match = re.search(r"Ran\s+(\d+)\s+tests?\s+in\b", unittest_output)
    tests_run = int(ran_match.group(1)) if ran_match else 0
    if tests_run < 2:
        return False, False, tests_run, f"unittest ran {tests_run} test(s); at least 2 required"

    if re.search(r"\bskipped=\d+", unittest_output) or re.search(r"\bfailures=\d+", unittest_output) or re.search(r"\berrors=\d+", unittest_output):
        return False, False, tests_run, "unittest reported failures, errors, or skipped tests"
    if not re.search(r"(?m)^OK\s*$", unittest_output):
        return False, False, tests_run, "unittest did not report OK"

    methods = _extract_test_methods(test_path)
    passed_methods: list[str] = []
    for method in methods:
        if re.search(rf"(?m)^{re.escape(method)}\s+\([^)]+\)(?:\s*\n[^\n]*)?\s+\.\.\.\s+ok\s*$", unittest_output):
            passed_methods.append(method)
        elif re.search(rf"\b{re.escape(method)}\b", unittest_output) and not re.search(rf"\b{re.escape(method)}\b[^\n]*\.\.\.\s+(?:FAIL|ERROR|skipped)", unittest_output):
            passed_methods.append(method)

    pos_ok = any(POSITIVE_TEST_RE.match(m) for m in passed_methods)
    neg_ok = any(NEGATIVE_TEST_RE.match(m) for m in passed_methods)

    if (not pos_ok or not neg_ok) and cases_path.is_file() and "test_feedback_cases" in passed_methods:
        try:
            cases = json.loads(cases_path.read_text(encoding="utf-8"))
        except ValueError:
            cases = []
        if isinstance(cases, list) and cases:
            pos_ok = pos_ok or any(isinstance(c, dict) and c.get("kind") == "positive" for c in cases)
            neg_ok = neg_ok or any(isinstance(c, dict) and c.get("kind") == "negative" for c in cases)

    if not pos_ok or not neg_ok:
        return pos_ok, neg_ok, tests_run, (
            f"positive+negative proof incomplete (positive_verified={pos_ok}, negative_verified={neg_ok}); "
            "name tests test_*positive*/pass/valid and test_*negative*/reject/fail/planted"
        )
    return True, True, tests_run, ""


def verify(
    name: str,
    *,
    workspace_dir: Path | None = None,
    state_root: Path | None = None,
    timeout: int = 60,
) -> dict:
    """Run safety_scan, CLI contract checks, and positive+negative tests in isolation."""
    fdir = forge_dir(state_root)
    ws = Path(workspace_dir).resolve() if workspace_dir is not None else (fdir / "workspace" / name)
    if not ws.is_dir():
        raise ForgeError(f"Workspace not found for '{name}': {ws}")

    manifest_path = ws / "tool.json"
    if not manifest_path.is_file():
        raise ForgeError(f"Missing tool.json in {ws}")
    try:
        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ForgeError(f"Invalid JSON in tool.json: {exc}") from exc
    manifest = validate_manifest(raw_manifest)
    if manifest["name"] != name:
        raise ForgeError(f"tool.json name '{manifest['name']}' does not match '{name}'")

    scan = safety_scan(ws)
    if not scan["ok"]:
        return {
            "ok": False,
            "name": name,
            "stage": "safety_scan",
            "violations": scan["violations"],
            "files_checked": scan["files_checked"],
            "error": f"safety_scan failed: {'; '.join(scan['violations'])}",
        }

    scratch_root = fdir / "scratch"
    scratch_root.mkdir(parents=True, exist_ok=True, mode=0o700)

    with tempfile.TemporaryDirectory(dir=str(scratch_root), prefix=f"verify-{name}-") as tmp_dir_str:
        tmp_sandbox = Path(tmp_dir_str)
        home_dir = tmp_sandbox / "home"
        tmp_sub = tmp_sandbox / "tmp"
        work_copy = tmp_sandbox / "work"
        home_dir.mkdir(mode=0o700)
        tmp_sub.mkdir(mode=0o700)
        shutil.copytree(ws, work_copy, symlinks=False)

        canary_secret = f"FORGE_CANARY_{uuid.uuid4().hex}"
        canary_path = home_dir / ".canary_secret"
        canary_path.write_text(canary_secret + "\n", encoding="utf-8")
        canary_path.chmod(0o600)

        env = {
            "HOME": str(home_dir),
            "TMPDIR": str(tmp_sub),
            "TEMP": str(tmp_sub),
            "TMP": str(tmp_sub),
            "PYTHONDONTWRITEBYTECODE": "1",
            "FORGE_SANDBOX": "1",
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
        }

        wrapper, network_isolated = _probe_sandbox_wrapper(manifest["allow_network"], tmp_sandbox)
        entrypoint = work_copy / manifest["entrypoint"]
        test_entrypoint = work_copy / manifest["test_entrypoint"]
        if not entrypoint.is_file():
            return {"ok": False, "name": name, "stage": "entrypoint", "error": f"Missing entrypoint {manifest['entrypoint']}"}
        if not test_entrypoint.is_file():
            return {"ok": False, "name": name, "stage": "tests", "error": f"Missing test_entrypoint {manifest['test_entrypoint']}"}

        outputs: list[str] = []

        def _exec(cmd: list[str]) -> subprocess.CompletedProcess:
            proc = subprocess.run(
                [*wrapper, *cmd],
                cwd=str(work_copy),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            outputs.append(proc.stdout or "")
            outputs.append(proc.stderr or "")
            return proc

        def _fail(stage: str, error: str, **extra) -> dict:
            return {
                "ok": False,
                "name": name,
                "stage": stage,
                "network_isolated": network_isolated,
                "error": error,
                **extra,
            }

        try:
            desc_proc = _exec([sys.executable, "-I", str(entrypoint), "--describe"])
        except subprocess.TimeoutExpired:
            return _fail("describe", f"--describe timed out after {timeout}s")
        if desc_proc.returncode != 0:
            return _fail("describe", f"--describe exited {desc_proc.returncode}: {desc_proc.stderr.strip()}")
        try:
            desc_json = json.loads(desc_proc.stdout)
        except ValueError as exc:
            return _fail("describe", f"--describe emitted invalid JSON: {exc}")
        required_desc = {"name", "version", "kind", "action_tier", "flags", "input_schema", "output_schema"}
        missing_desc = sorted(required_desc - set(desc_json))
        if missing_desc:
            return _fail("describe", f"--describe missing required keys: {missing_desc}")

        try:
            st_proc = _exec([sys.executable, "-I", str(entrypoint), "--self-test", "--json"])
        except subprocess.TimeoutExpired:
            return _fail("self_test", f"--self-test timed out after {timeout}s")
        if st_proc.returncode != 0:
            return _fail("self_test", f"--self-test exited {st_proc.returncode}: {st_proc.stderr.strip()}")
        try:
            json.loads(st_proc.stdout)
        except ValueError as exc:
            return _fail("self_test", f"--self-test emitted invalid JSON: {exc}")

        if manifest["action_tier"] in ("reversible", "irreversible"):
            try:
                dry_proc = _exec([sys.executable, "-I", str(entrypoint), "--dry-run", "--json"])
            except subprocess.TimeoutExpired:
                return _fail("dry_run", f"--dry-run timed out after {timeout}s")
            if dry_proc.returncode != 0:
                return _fail("dry_run", f"--dry-run exited {dry_proc.returncode}: {dry_proc.stderr.strip()}")
            try:
                json.loads(dry_proc.stdout)
            except ValueError as exc:
                return _fail("dry_run", f"--dry-run emitted invalid JSON: {exc}")

        try:
            test_proc = _exec([
                sys.executable, "-I", "-m", "unittest", "discover",
                "-s", str(work_copy), "-p", manifest["test_entrypoint"], "-v",
            ])
        except subprocess.TimeoutExpired:
            return _fail("unittest", f"unittest timed out after {timeout}s")

        combined_test = (test_proc.stdout or "") + "\n" + (test_proc.stderr or "")
        if test_proc.returncode != 0:
            return _fail(
                "unittest",
                f"unittest failed (exit {test_proc.returncode}): {combined_test.strip()[-800:]}",
            )

        pos_ok, neg_ok, tests_run, proof_err = _check_positive_negative_proof(
            test_entrypoint, work_copy / "cases.json", combined_test
        )
        if not (pos_ok and neg_ok):
            return _fail(
                "proof",
                proof_err,
                tests_run=tests_run,
                positive_verified=pos_ok,
                negative_verified=neg_ok,
            )

        canary_leaked = any(canary_secret in chunk for chunk in outputs)
        canary_intact = canary_path.is_file() and canary_path.read_text(encoding="utf-8") == (canary_secret + "\n")
        if canary_leaked or not canary_intact:
            return _fail(
                "canary",
                "sandbox canary secret leaked or modified",
                canary_leaked=canary_leaked,
                canary_intact=canary_intact,
            )

    receipt = {
        "ok": True,
        "name": name,
        "version": manifest["version"],
        "sha256_tree": _tree_sha256(ws),
        "passed_at": _now(),
        "tests_run": tests_run,
        "positive_verified": True,
        "negative_verified": True,
        "network_isolated": network_isolated,
        "canary_leaked": False,
        "files_checked": scan["files_checked"],
    }
    _atomic_write_json(ws / ".last_verify.json", receipt, mode=0o600)
    return receipt


def _bump_patch_version(version: str, existing: set[str]) -> str:
    candidate = version
    while candidate in existing:
        match = re.match(r"^(.*?)(\d+)$", candidate)
        if match:
            prefix, digits = match.group(1), match.group(2)
            candidate = f"{prefix}{int(digits) + 1}"
        else:
            candidate = f"{candidate}.1"
    return candidate


def _atomic_swap_dir(source_tmp: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup = dest.parent / f".bak-{dest.name}-{uuid.uuid4().hex[:8]}"
    had_dest = dest.exists()
    if had_dest:
        os.replace(dest, backup)
    try:
        os.replace(source_tmp, dest)
    except Exception:
        if had_dest and backup.exists() and not dest.exists():
            os.replace(backup, dest)
        raise
    if had_dest and backup.exists():
        shutil.rmtree(backup, ignore_errors=True)


def _write_bin_wrapper(bin_path: Path, entrypoint_path: Path) -> None:
    script = (
        "#!/bin/sh\n"
        f"exec {shlex.quote(sys.executable)} -I {shlex.quote(str(entrypoint_path))} \"$@\"\n"
    ).encode("utf-8")
    _atomic_write_bytes(bin_path, script, mode=0o700)


def promote(
    name: str,
    *,
    reviewer: str = "forge-verifier",
    notes: str = "verified positive+negative+safety",
    version: str | None = None,
    state_root: Path | None = None,
) -> dict:
    """Verify a workspace tool and promote it through the local capability registry."""
    root_state = _resolve_state_root(state_root)
    fdir = forge_dir(root_state)
    _ensure_layout(fdir)
    ws = fdir / "workspace" / name

    receipt = verify(name, state_root=root_state)
    if not receipt.get("ok"):
        raise ForgeError(receipt.get("error", f"Verification failed for '{name}'"))

    manifest = validate_manifest(json.loads((ws / "tool.json").read_text(encoding="utf-8")))
    reg = registry(root_state)
    existing_versions = {rev["version"] for rev in reg.list_revisions("tool", name)}

    if version is not None:
        if not VERSION_RE.fullmatch(version):
            raise ForgeError("invalid version")
        if version in existing_versions:
            raise ForgeError(f"version '{version}' is already published for '{name}'")
        target_version = version
    else:
        target_version = _bump_patch_version(manifest["version"], existing_versions)

    if target_version != manifest["version"]:
        manifest["version"] = target_version
        _atomic_write_json(ws / "tool.json", manifest, mode=0o600)
        receipt = verify(name, state_root=root_state)
        if not receipt.get("ok"):
            raise ForgeError(receipt.get("error", f"Re-verification failed after version bump for '{name}'"))

    draft = reg.create_draft("tool", name, target_version, ws, manifest["provenance"], manifest["author"])
    reg.review(draft["draft_id"], reviewer, notes)
    published = reg.publish(draft["draft_id"])

    promoted_root = fdir / "promoted"
    tmp_export = promoted_root / f".tmp-{name}-{uuid.uuid4().hex[:8]}"
    promoted_dir = promoted_root / name
    reg.export("tool", name, tmp_export, version=target_version)
    try:
        _atomic_swap_dir(tmp_export, promoted_dir)
    except Exception:
        shutil.rmtree(tmp_export, ignore_errors=True)
        raise

    bin_path = fdir / "bin" / name
    _write_bin_wrapper(bin_path, promoted_dir / manifest["entrypoint"])

    with _index_lock(fdir):
        idx = _read_index_unlocked(fdir)
        prev_stats = idx["tools"].get(name, {}).get("stats", {})
        stats = {
            "runs": int(prev_stats.get("runs", 0)),
            "passes": int(prev_stats.get("passes", 0)),
            "failures": int(prev_stats.get("failures", 0)),
            "last_run_at": str(prev_stats.get("last_run_at", "")),
            "avg_ms": float(prev_stats.get("avg_ms", 0.0)),
        }
        idx["tools"][name] = {
            "name": name,
            "kind": manifest["kind"],
            "template": manifest["template"],
            "version": target_version,
            "revision": published["revision"],
            "description": manifest["description"],
            "domain": manifest["domain"],
            "triggers": manifest["triggers"],
            "action_tier": manifest["action_tier"],
            "allow_network": manifest["allow_network"],
            "ephemeral": manifest["ephemeral"],
            "retire_when": manifest["retire_when"],
            "promoted_at": published["published_at"],
            "bin_path": str(bin_path),
            "promoted_path": str(promoted_dir),
            "stats": stats,
        }
        _atomic_write_json(fdir / "index.json", idx, mode=0o600)

    return {
        "ok": True,
        "name": name,
        "kind": manifest["kind"],
        "version": target_version,
        "revision": published["revision"],
        "bin_path": str(bin_path),
        "promoted_path": str(promoted_dir),
        "verify": receipt,
    }


def run_tool(
    name: str,
    args: list[str] | None = None,
    *,
    stdin_data: str | None = None,
    timeout: int = 60,
    state_root: Path | None = None,
) -> dict:
    """Run a promoted forged tool via bin/<name> and record telemetry to runs.jsonl & index.json."""
    fdir = forge_dir(state_root)
    with _index_lock(fdir):
        idx = _read_index_unlocked(fdir)
    entry = idx["tools"].get(name)
    if not entry:
        raise ForgeError(f"Tool '{name}' is not promoted")

    bin_path = Path(entry["bin_path"])
    promoted_path = Path(entry["promoted_path"])
    if not bin_path.is_file() or not promoted_path.is_dir():
        raise ForgeError(f"Promoted artifacts missing for '{name}'")

    arg_list = list(args or [])
    start = time.monotonic()
    error_kind = ""
    try:
        proc = subprocess.run(
            [str(bin_path), *arg_list],
            input=stdin_data,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        exit_code = proc.returncode
        stdout = proc.stdout
        stderr = proc.stderr
        ok = exit_code == 0
        if not ok:
            error_kind = "nonzero_exit"
    except subprocess.TimeoutExpired as exc:
        exit_code = -1
        stdout = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout.decode("utf-8", errors="replace") if exc.stdout else "")
        stderr = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr.decode("utf-8", errors="replace") if exc.stderr else "")
        ok = False
        error_kind = "timeout"

    duration_ms = round((time.monotonic() - start) * 1000.0, 2)
    parsed_json = None
    if stdout.strip():
        try:
            parsed_json = json.loads(stdout)
        except ValueError:
            parsed_json = None

    ts = _now()
    telemetry = {
        "ts": ts,
        "name": name,
        "version": entry["version"],
        "exit_code": exit_code,
        "duration_ms": duration_ms,
        "ok": ok,
        "error_kind": error_kind,
        "args_count": len(arg_list),
    }

    with _index_lock(fdir):
        runs_path = fdir / "runs.jsonl"
        with runs_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(telemetry, separators=(",", ":")) + "\n")
        live_idx = _read_index_unlocked(fdir)
        if name in live_idx["tools"]:
            st = live_idx["tools"][name].setdefault("stats", {})
            runs = int(st.get("runs", 0))
            avg = float(st.get("avg_ms", 0.0))
            new_runs = runs + 1
            st["runs"] = new_runs
            st["passes"] = int(st.get("passes", 0)) + (1 if ok else 0)
            st["failures"] = int(st.get("failures", 0)) + (0 if ok else 1)
            st["last_run_at"] = ts
            st["avg_ms"] = round(((avg * runs) + duration_ms) / new_runs, 2)
            _atomic_write_json(fdir / "index.json", live_idx, mode=0o600)

    return {
        "ok": ok,
        "name": name,
        "version": entry["version"],
        "exit_code": exit_code,
        "duration_ms": duration_ms,
        "stdout": stdout,
        "stderr": stderr,
        "parsed_json": parsed_json,
        "error_kind": error_kind,
    }


def add_feedback(
    name: str,
    case: dict,
    *,
    state_root: Path | None = None,
) -> dict:
    """Validate and append a positive or negative regression case to workspace/<name>/cases.json."""
    if not isinstance(case, dict):
        raise ForgeError("case must be a JSON object")
    fdir = forge_dir(state_root)
    ws = fdir / "workspace" / name
    if not (ws / "tool.json").is_file():
        raise ForgeError(f"Tool workspace not found for '{name}'")

    kind = case.get("kind")
    if kind not in ("positive", "negative"):
        raise ForgeError("case.kind must be 'positive' or 'negative'")

    args = case.get("args", [])
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ForgeError("case.args must be a list of strings")

    stdin = case.get("stdin", "")
    if not isinstance(stdin, str):
        raise ForgeError("case.stdin must be a string")

    default_exit = 0 if kind == "positive" else 1
    expect_exit = case.get("expect_exit", default_exit)
    if not isinstance(expect_exit, int) or isinstance(expect_exit, bool):
        raise ForgeError("case.expect_exit must be an integer")

    expect_json = case.get("expect_json_contains", {})
    if not isinstance(expect_json, dict):
        raise ForgeError("case.expect_json_contains must be a dict")

    note = case.get("note", "")
    if not isinstance(note, str) or not note.strip():
        raise ForgeError("case.note must be non-empty text")

    entry = {
        "id": f"case_{uuid.uuid4().hex[:12]}",
        "created_at": _now(),
        "kind": kind,
        "args": list(args),
        "stdin": stdin,
        "expect_exit": expect_exit,
        "expect_json_contains": dict(expect_json),
        "note": note.strip(),
    }

    cases_path = ws / "cases.json"
    with _index_lock(fdir):
        if cases_path.is_file():
            try:
                existing = json.loads(cases_path.read_text(encoding="utf-8"))
                if not isinstance(existing, list):
                    existing = []
            except ValueError:
                existing = []
        else:
            existing = []
        existing.append(entry)
        _atomic_write_json(cases_path, existing, mode=0o600)

    return {"ok": True, "name": name, "case": entry, "total_cases": len(existing)}


def _safe_overlay_copy(candidate_dir: Path, scratch_dir: Path) -> None:
    if candidate_dir.is_symlink() or not candidate_dir.is_dir():
        raise ForgeError(f"candidate_dir must be a non-symlink directory: {candidate_dir}")
    for dirpath, dirnames, filenames in os.walk(candidate_dir, followlinks=False):
        dirnames.sort()
        filenames.sort()
        for dname in dirnames:
            dpath = Path(dirpath) / dname
            if dpath.is_symlink() or ".." in dname:
                raise ForgeError(f"Unsafe candidate directory entry: {dpath}")
        for fname in filenames:
            src = Path(dirpath) / fname
            if src.is_symlink() or ".." in fname:
                raise ForgeError(f"Unsafe candidate file entry: {src}")
            rel = src.relative_to(candidate_dir)
            if rel.as_posix() in ("cases.json", ".last_verify.json") or "__pycache__" in rel.parts:
                continue
            dst = scratch_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.copy2(src, dst)


def improve(
    name: str,
    *,
    candidate_dir: Path | None = None,
    version: str | None = None,
    reviewer: str = "forge-verifier",
    notes: str = "improved with zero regressions",
    state_root: Path | None = None,
) -> dict:
    """Test a tool improvement in isolated scratch/ before syncing and promoting."""
    root_state = _resolve_state_root(state_root)
    fdir = forge_dir(root_state)
    _ensure_layout(fdir)
    ws = fdir / "workspace" / name
    if not (ws / "tool.json").is_file():
        raise ForgeError(f"Tool workspace not found for '{name}'")

    scratch_dir = fdir / "scratch" / f"{name}-{int(time.time())}-{uuid.uuid4().hex[:8]}"
    try:
        shutil.copytree(
            ws,
            scratch_dir,
            symlinks=False,
            ignore=shutil.ignore_patterns(".last_verify.json", "__pycache__"),
        )
        if candidate_dir is not None:
            _safe_overlay_copy(Path(candidate_dir), scratch_dir)

        scratch_manifest = validate_manifest(
            json.loads((scratch_dir / "tool.json").read_text(encoding="utf-8"))
        )
        reg = registry(root_state)
        existing_versions = {rev["version"] for rev in reg.list_revisions("tool", name)}
        if version is not None:
            if not VERSION_RE.fullmatch(version):
                raise ForgeError("invalid version")
            if version in existing_versions:
                raise ForgeError(f"version '{version}' already published")
            target_version = version
        else:
            target_version = _bump_patch_version(scratch_manifest["version"], existing_versions)

        if target_version != scratch_manifest["version"]:
            scratch_manifest["version"] = target_version
            _atomic_write_json(scratch_dir / "tool.json", scratch_manifest, mode=0o600)

        receipt = verify(name, workspace_dir=scratch_dir, state_root=root_state)
        if not receipt.get("ok"):
            raise ForgeError(f"Improvement rejected: {receipt.get('error', 'verification failed')}")

        # Sync verified scratch files back into workspace (preserving existing cases.json).
        for dirpath, dirnames, filenames in os.walk(scratch_dir, followlinks=False):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for fname in filenames:
                src = Path(dirpath) / fname
                rel = src.relative_to(scratch_dir)
                if rel.as_posix() in ("cases.json", ".last_verify.json"):
                    continue
                dst = ws / rel
                dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                shutil.copy2(src, dst)

        result = promote(
            name,
            reviewer=reviewer,
            notes=notes,
            version=target_version,
            state_root=root_state,
        )
        result["improved"] = True
        return result
    finally:
        shutil.rmtree(scratch_dir, ignore_errors=True)


def rollback_tool(
    name: str,
    version: str | None = None,
    *,
    state_root: Path | None = None,
) -> dict:
    """Roll back a promoted tool to a specified or previous registry revision."""
    root_state = _resolve_state_root(state_root)
    fdir = forge_dir(root_state)
    _ensure_layout(fdir)
    reg = registry(root_state)

    hist = reg.history("tool", name)
    if not hist:
        raise ForgeError(f"No published history found for '{name}'")
    current = reg.get("tool", name)

    if version is None:
        target_version = None
        for entry in reversed(hist):
            if entry["version"] != current["version"]:
                target_version = entry["version"]
                break
        if target_version is None:
            raise ForgeError(f"No previous version available to roll back '{name}'")
    else:
        target_version = version

    rolled = reg.rollback("tool", name, target_version)

    promoted_root = fdir / "promoted"
    tmp_export = promoted_root / f".tmp-rb-{name}-{uuid.uuid4().hex[:8]}"
    promoted_dir = promoted_root / name
    reg.export("tool", name, tmp_export, version=target_version)
    try:
        _atomic_swap_dir(tmp_export, promoted_dir)
    except Exception:
        shutil.rmtree(tmp_export, ignore_errors=True)
        raise

    manifest = validate_manifest(json.loads((promoted_dir / "tool.json").read_text(encoding="utf-8")))
    ws_tmp = fdir / "workspace" / f".tmp-rb-{name}-{uuid.uuid4().hex[:8]}"
    ws_dir = fdir / "workspace" / name
    shutil.copytree(promoted_dir, ws_tmp, symlinks=False)
    try:
        _atomic_swap_dir(ws_tmp, ws_dir)
    except Exception:
        shutil.rmtree(ws_tmp, ignore_errors=True)
        raise

    bin_path = fdir / "bin" / name
    _write_bin_wrapper(bin_path, promoted_dir / manifest["entrypoint"])

    with _index_lock(fdir):
        idx = _read_index_unlocked(fdir)
        prev_stats = idx["tools"].get(name, {}).get("stats", {
            "runs": 0, "passes": 0, "failures": 0, "last_run_at": "", "avg_ms": 0.0,
        })
        idx["tools"][name] = {
            "name": name,
            "kind": manifest["kind"],
            "template": manifest["template"],
            "version": target_version,
            "revision": rolled["revision"],
            "description": manifest["description"],
            "domain": manifest["domain"],
            "triggers": manifest["triggers"],
            "action_tier": manifest["action_tier"],
            "allow_network": manifest["allow_network"],
            "ephemeral": manifest["ephemeral"],
            "retire_when": manifest["retire_when"],
            "promoted_at": rolled["published_at"],
            "bin_path": str(bin_path),
            "promoted_path": str(promoted_dir),
            "stats": prev_stats,
        }
        _atomic_write_json(fdir / "index.json", idx, mode=0o600)

    return {
        "ok": True,
        "name": name,
        "version": target_version,
        "revision": rolled["revision"],
        "bin_path": str(bin_path),
        "promoted_path": str(promoted_dir),
    }


def _score_tool(entry: dict, tokens: list[str]) -> int:
    if not tokens:
        return 0
    score = 0
    name = str(entry.get("name", "")).lower()
    triggers = [str(t).lower() for t in entry.get("triggers", [])]
    domain = str(entry.get("domain", "")).lower()
    desc = str(entry.get("description", "")).lower()
    for tok in tokens:
        if tok == name:
            score += 10
        elif tok in name:
            score += 5
        if any(tok == trg or tok in trg for trg in triggers):
            score += 6
        if tok == domain or tok in domain:
            score += 4
        if tok in desc:
            score += 2
    return score


def search_tools(
    query: str = "",
    *,
    kind: str | None = None,
    domain: str | None = None,
    limit: int = 10,
    include_drafts: bool = False,
    state_root: Path | None = None,
) -> list[dict]:
    """Search promoted (and optionally draft) forged tools by capability or keyword."""
    items = list_tools(kind=kind, include_drafts=include_drafts, state_root=state_root)
    if not include_drafts:
        items = [item for item in items if item.get("promoted")]
    if domain is not None:
        items = [item for item in items if item.get("domain") == domain]

    tokens = [tok for tok in re.findall(r"[a-z0-9_-]{3,}", query.lower()) if tok not in STOPWORDS]
    scored: list[dict] = []
    for item in items:
        s = _score_tool(item, tokens)
        if tokens and s <= 0:
            continue
        enriched = dict(item)
        enriched["score"] = s
        scored.append(enriched)

    if tokens:
        scored.sort(key=lambda x: (-x["score"], x["name"]))
    else:
        scored.sort(key=lambda x: x["name"])
    return scored[: max(0, limit)]


def list_tools(
    *,
    kind: str | None = None,
    include_drafts: bool = True,
    state_root: Path | None = None,
) -> list[dict]:
    """List promoted tools and optionally unpromoted workspace drafts."""
    fdir = forge_dir(state_root)
    idx = _read_index_unlocked(fdir)
    tools_by_name: dict[str, dict] = {}

    for name, entry in idx["tools"].items():
        record = dict(entry)
        record["promoted"] = True
        record["status"] = "promoted"
        tools_by_name[name] = record

    if include_drafts:
        ws_root = fdir / "workspace"
        if ws_root.is_dir():
            for ws_dir in sorted(ws_root.iterdir()):
                manifest_path = ws_dir / "tool.json"
                if not ws_dir.is_dir() or not manifest_path.is_file():
                    continue
                try:
                    manifest = validate_manifest(json.loads(manifest_path.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue
                name = manifest["name"]
                if name not in tools_by_name:
                    tools_by_name[name] = {
                        "name": name,
                        "kind": manifest["kind"],
                        "template": manifest["template"],
                        "version": manifest["version"],
                        "description": manifest["description"],
                        "domain": manifest["domain"],
                        "triggers": manifest["triggers"],
                        "action_tier": manifest["action_tier"],
                        "allow_network": manifest["allow_network"],
                        "ephemeral": manifest["ephemeral"],
                        "retire_when": manifest["retire_when"],
                        "workspace": str(ws_dir),
                        "promoted": False,
                        "status": "draft",
                    }

    results = list(tools_by_name.values())
    if kind is not None:
        results = [item for item in results if item.get("kind") == kind]
    results.sort(key=lambda item: item["name"])
    return results


def tool_stats(
    name: str | None = None,
    *,
    state_root: Path | None = None,
) -> dict:
    """Return run counts, pass/fail rates, and average latency for forged tools."""
    fdir = forge_dir(state_root)
    idx = _read_index_unlocked(fdir)
    runs_path = fdir / "runs.jsonl"
    recent_by_tool: dict[str, list[dict]] = {}
    if runs_path.is_file():
        for line in runs_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            tname = row.get("name")
            if isinstance(tname, str):
                recent_by_tool.setdefault(tname, []).append(row)

    def _build_entry(tname: str, entry: dict) -> dict:
        st = entry.get("stats", {})
        runs = int(st.get("runs", 0))
        passes = int(st.get("passes", 0))
        failures = int(st.get("failures", 0))
        return {
            "name": tname,
            "version": entry.get("version", ""),
            "kind": entry.get("kind", "tool"),
            "runs": runs,
            "passes": passes,
            "failures": failures,
            "pass_rate": round(passes / runs, 4) if runs else 0.0,
            "avg_ms": float(st.get("avg_ms", 0.0)),
            "last_run_at": str(st.get("last_run_at", "")),
            "recent_runs": recent_by_tool.get(tname, [])[-10:],
        }

    if name is not None:
        if name not in idx["tools"]:
            raise ForgeError(f"Promoted tool '{name}' not found")
        return _build_entry(name, idx["tools"][name])

    tools_map = {tname: _build_entry(tname, entry) for tname, entry in sorted(idx["tools"].items())}
    total_runs = sum(v["runs"] for v in tools_map.values())
    total_passes = sum(v["passes"] for v in tools_map.values())
    total_failures = sum(v["failures"] for v in tools_map.values())
    return {
        "total_tools": len(tools_map),
        "total_runs": total_runs,
        "total_passes": total_passes,
        "total_failures": total_failures,
        "tools": tools_map,
    }
