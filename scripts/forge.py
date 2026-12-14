#!/usr/bin/env python3
"""CLI for Fleet's Universal Tool & Verifier Forge."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness_runtime import forge  # noqa: E402


def _print_json(data: object) -> None:
    print(json.dumps(data, indent=2))


def _parse_args_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    stripped = raw.strip()
    if stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
            raise ValueError("--args JSON must be an array of strings")
        return parsed
    return [part.strip() for part in raw.split(",") if part.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fleet forge",
        description="Search, scaffold, verify, promote, run, and improve local tools and verifiers.",
    )
    parser.add_argument("--state", type=Path, default=None, help="Override harness state directory")
    sub = parser.add_subparsers(dest="command", required=True)

    p_search = sub.add_parser("search", help="Search forged tools and verifiers")
    p_search.add_argument("query", nargs="?", default="", help="Capability or keyword query")
    p_search.add_argument("--kind", choices=("tool", "verifier"), default=None)
    p_search.add_argument("--domain", default=None)
    p_search.add_argument("--limit", type=int, default=10)
    p_search.add_argument("--include-drafts", action="store_true")
    p_search.add_argument("--json", action="store_true")

    p_list = sub.add_parser("list", help="List forged tools and drafts")
    p_list.add_argument("--kind", choices=("tool", "verifier"), default=None)
    p_list.add_argument("--promoted-only", action="store_true")
    p_list.add_argument("--json", action="store_true")

    p_scaf = sub.add_parser("scaffold", help="Scaffold a new tool or verifier workspace")
    p_scaf.add_argument("name", help="Lowercase hyphenated identifier")
    p_scaf.add_argument("--description", required=True, help="Single-line description (1..240 chars)")
    p_scaf.add_argument("--template", choices=sorted(forge.TEMPLATES), default="tool-cli")
    p_scaf.add_argument("--domain", default="general")
    p_scaf.add_argument("--triggers", default=None, help="Comma-separated lowercase triggers")
    p_scaf.add_argument("--action-tier", choices=sorted(forge.ACTION_TIERS), default="read")
    p_scaf.add_argument("--allow-network", action="store_true")
    p_scaf.add_argument("--ephemeral", action="store_true")
    p_scaf.add_argument("--retire-when", default="")
    p_scaf.add_argument("--author", default="fleet-agent")
    p_scaf.add_argument("--overwrite", action="store_true")
    p_scaf.add_argument("--json", action="store_true")

    p_ver = sub.add_parser("verify", help="Run safety scan and isolated positive+negative tests")
    p_ver.add_argument("name")
    p_ver.add_argument("--timeout", type=int, default=60)
    p_ver.add_argument("--json", action="store_true")

    p_prom = sub.add_parser("promote", help="Verify and promote a tool to the registry and bin/")
    p_prom.add_argument("name")
    p_prom.add_argument("--version", default=None)
    p_prom.add_argument("--reviewer", default="forge-verifier")
    p_prom.add_argument("--notes", default="verified positive+negative+safety")
    p_prom.add_argument("--json", action="store_true")

    p_run = sub.add_parser("run", help="Run a promoted forged tool and record telemetry")
    p_run.add_argument("name")
    p_run.add_argument("--stdin", default=None, help="Optional stdin text to pass to the tool")
    p_run.add_argument("--timeout", type=int, default=60)
    p_run.add_argument("--json", action="store_true", help="Emit run_tool envelope JSON")

    p_fb = sub.add_parser("feedback", help="Append a regression case to workspace/<name>/cases.json")
    p_fb.add_argument("name")
    p_fb.add_argument("--note", required=True)
    p_fb.add_argument("--kind", choices=("positive", "negative"), default="negative")
    p_fb.add_argument("--expect-exit", type=int, default=None)
    p_fb.add_argument("--args", default="", help="Comma-separated CLI args or JSON array")
    p_fb.add_argument("--stdin", default="")
    p_fb.add_argument("--expect-json", default="{}")
    p_fb.add_argument("--json", action="store_true")

    p_imp = sub.add_parser("improve", help="Verify candidate update in scratch/ and promote on pass")
    p_imp.add_argument("name")
    p_imp.add_argument("--candidate-dir", type=Path, default=None)
    p_imp.add_argument("--version", default=None)
    p_imp.add_argument("--reviewer", default="forge-verifier")
    p_imp.add_argument("--notes", default="improved with zero regressions")
    p_imp.add_argument("--json", action="store_true")

    p_rb = sub.add_parser("rollback", help="Roll back a promoted tool to a previous version")
    p_rb.add_argument("name")
    p_rb.add_argument("--version", default=None)
    p_rb.add_argument("--json", action="store_true")

    p_stats = sub.add_parser("stats", help="Show invocation telemetry for forged tools")
    p_stats.add_argument("name", nargs="?", default=None)
    p_stats.add_argument("--json", action="store_true")

    p_desc = sub.add_parser("describe", help="Show tool.json and --describe contract for a tool")
    p_desc.add_argument("name")
    p_desc.add_argument("--json", action="store_true")

    return parser


def _is_run_subcommand(raw_argv: list[str]) -> bool:
    i = 0
    while i < len(raw_argv):
        tok = raw_argv[i]
        if tok == "--":
            return False
        if tok == "--state":
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        return tok == "run"
    return False


def _parse_cli_args(parser: argparse.ArgumentParser, argv: list[str] | None) -> argparse.Namespace:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if _is_run_subcommand(raw_argv):
        if "--" in raw_argv:
            dash_idx = raw_argv.index("--")
            args = parser.parse_args(raw_argv[:dash_idx])
            tool_args = raw_argv[dash_idx + 1:]
        else:
            args, tool_args = parser.parse_known_args(raw_argv)
        if tool_args and tool_args[0] == "--":
            tool_args = tool_args[1:]
        args.tool_args = tool_args
        return args
    return parser.parse_args(raw_argv)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = _parse_cli_args(parser, argv)
    state_root = args.state

    try:
        if args.command == "search":
            rows = forge.search_tools(
                args.query,
                kind=args.kind,
                domain=args.domain,
                limit=args.limit,
                include_drafts=args.include_drafts,
                state_root=state_root,
            )
            if args.json:
                _print_json({"tools": rows})
            elif not rows:
                print("No matching forged tools found.")
            else:
                for row in rows:
                    print(f"{row['name']} ({row['kind']}, {row['action_tier']}, v{row['version']}): {row['description']}")
            return 0

        if args.command == "list":
            rows = forge.list_tools(
                kind=args.kind,
                include_drafts=not args.promoted_only,
                state_root=state_root,
            )
            if args.json:
                _print_json({"tools": rows})
            elif not rows:
                print("No forged tools registered.")
            else:
                for row in rows:
                    print(f"{row['name']} [{row['status']}] ({row['kind']}, {row['action_tier']}, v{row['version']}): {row['description']}")
            return 0

        if args.command == "scaffold":
            triggers = [t.strip().lower() for t in args.triggers.split(",") if t.strip()] if args.triggers else None
            res = forge.scaffold(
                args.name,
                template=args.template,
                description=args.description,
                domain=args.domain,
                triggers=triggers,
                action_tier=args.action_tier,
                allow_network=args.allow_network,
                ephemeral=args.ephemeral,
                retire_when=args.retire_when,
                author=args.author,
                state_root=state_root,
                overwrite=args.overwrite,
            )
            if args.json:
                _print_json(res)
            else:
                print(f"Scaffolded {res['name']} ({res['template']}) at {res['workspace']}")
            return 0

        if args.command == "verify":
            res = forge.verify(args.name, state_root=state_root, timeout=args.timeout)
            if args.json:
                _print_json(res)
            else:
                if res.get("ok"):
                    print(f"VERIFIED {args.name} v{res['version']} ({res['tests_run']} tests, network={res['network_isolated']})")
                else:
                    print(f"ERROR: {res.get('error', 'verification failed')} | FIX: Fix {res.get('stage', 'tool')} and re-run.", file=sys.stderr)
            return 0 if res.get("ok") else 1

        if args.command == "promote":
            res = forge.promote(
                args.name,
                reviewer=args.reviewer,
                notes=args.notes,
                version=args.version,
                state_root=state_root,
            )
            if args.json:
                _print_json(res)
            else:
                print(f"Promoted {res['name']} v{res['version']} -> {res['bin_path']}")
            return 0

        if args.command == "run":
            tool_args = list(args.tool_args)
            if tool_args and tool_args[0] == "--":
                tool_args = tool_args[1:]
            res = forge.run_tool(
                args.name,
                tool_args,
                stdin_data=args.stdin,
                timeout=args.timeout,
                state_root=state_root,
            )
            if args.json:
                _print_json(res)
            else:
                if res["stdout"]:
                    sys.stdout.write(res["stdout"])
                if res["stderr"]:
                    sys.stderr.write(res["stderr"])
            return 0 if res["ok"] else (res["exit_code"] if res["exit_code"] > 0 else 1)

        if args.command == "feedback":
            expect_exit = args.expect_exit if args.expect_exit is not None else (0 if args.kind == "positive" else 1)
            expect_json = json.loads(args.expect_json) if args.expect_json else {}
            case = {
                "kind": args.kind,
                "args": _parse_args_list(args.args),
                "stdin": args.stdin,
                "expect_exit": expect_exit,
                "expect_json_contains": expect_json,
                "note": args.note,
            }
            res = forge.add_feedback(args.name, case, state_root=state_root)
            if args.json:
                _print_json(res)
            else:
                print(f"Added {args.kind} case {res['case']['id']} to {args.name} ({res['total_cases']} total)")
            return 0

        if args.command == "improve":
            res = forge.improve(
                args.name,
                candidate_dir=args.candidate_dir,
                version=args.version,
                reviewer=args.reviewer,
                notes=args.notes,
                state_root=state_root,
            )
            if args.json:
                _print_json(res)
            else:
                print(f"Improved {res['name']} -> v{res['version']}")
            return 0

        if args.command == "rollback":
            res = forge.rollback_tool(args.name, args.version, state_root=state_root)
            if args.json:
                _print_json(res)
            else:
                print(f"Rolled back {res['name']} -> v{res['version']}")
            return 0

        if args.command == "stats":
            res = forge.tool_stats(args.name, state_root=state_root)
            if args.json:
                _print_json(res)
            else:
                if args.name:
                    print(f"{res['name']} v{res['version']}: runs={res['runs']} pass_rate={res['pass_rate']} avg_ms={res['avg_ms']}")
                else:
                    print(f"tools={res['total_tools']} runs={res['total_runs']} passes={res['total_passes']} failures={res['total_failures']}")
            return 0

        if args.command == "describe":
            fdir = forge.forge_dir(state_root)
            manifest_path = fdir / "promoted" / args.name / "tool.json"
            if not manifest_path.is_file():
                manifest_path = fdir / "workspace" / args.name / "tool.json"
            if not manifest_path.is_file():
                raise forge.ForgeError(f"Tool '{args.name}' not found")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            entry = manifest_path.parent / manifest.get("entrypoint", "tool.py")
            describe_data = None
            if entry.is_file():
                proc = subprocess.run([sys.executable, "-I", str(entry), "--describe"], capture_output=True, text=True, timeout=15)
                if proc.returncode == 0 and proc.stdout.strip():
                    try:
                        describe_data = json.loads(proc.stdout)
                    except ValueError:
                        describe_data = proc.stdout.strip()
            out = {"manifest": manifest, "describe": describe_data}
            if args.json:
                _print_json(out)
            else:
                _print_json(out)
            return 0

    except (forge.ForgeError, ValueError, OSError) as exc:
        print(f"ERROR: {exc} | FIX: Check tool name, arguments, and run `fleet forge list`.", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
