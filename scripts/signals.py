#!/usr/bin/env python3
"""Fleet Signal Factory CLI: scan, inbox, dismiss, resolve, check-due, scout-run.

Usage:
  fleet signals scan [--window-minutes 15] [--json]
  fleet signals inbox [--top 5] [--area AREA] [--all] [--json]
  fleet signals ingest --kind KIND --area AREA --title TEXT [--brief TEXT] [--severity 2] [--feasibility 0.7] [--json]
  fleet signals ack REPORT_ID [--json]
  fleet signals dismiss REPORT_ID --note TEXT [--json]
  fleet signals resolve REPORT_ID [--note TEXT] [--check-cmd JSON] [--due-hours 24] [--expect-exit 0] [--expect-stdout TEXT] [--json]
  fleet signals check-due [--json]
  fleet signals scout-run [--name agent-feedback-scout] [--json]
  fleet signals retro [--days 7] [--json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

PLUGIN = Path(__file__).resolve().parent.parent
if str(PLUGIN) not in sys.path:
    sys.path.insert(0, str(PLUGIN))

from harness_runtime import signals as sig_rt  # noqa: E402


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _format_inbox(items: list[dict[str, Any]]) -> str:
    if not items:
        return "Signal inbox is empty."
    lines = []
    for item in items:
        lines.append(
            f"[{item['attention_score']:.2f} | sev={item['severity']} x{item['evidence_count']} {item['status']}] "
            f"{item['id']} ({item['area']}/{item['kind']}): {item['title']}"
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--state", type=Path, default=None, help="Override state directory")
    common.add_argument("--json", action="store_true", help="Emit JSON output")

    sub_common = argparse.ArgumentParser(add_help=False)
    sub_common.add_argument("--state", type=Path, default=argparse.SUPPRESS, help="Override state directory")
    sub_common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Emit JSON output")

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0], parents=[common])
    sub = p.add_subparsers(dest="cmd", required=True)

    scan_p = sub.add_parser("scan", parents=[sub_common], help="Harvest signals from local sources and cluster them")
    scan_p.add_argument("--window-minutes", type=int, default=15, help="Clustering window in minutes (0 for full backlog sweep)")
    scan_p.add_argument("--vault", type=Path, default=None, help="Optional vault root override")

    inbox_p = sub.add_parser("inbox", parents=[sub_common], help="Show ranked attention inbox")
    inbox_p.add_argument("--top", type=int, default=5, help="Max items to return (default: 5)")
    inbox_p.add_argument("--area", default=None, help="Filter by signal area")
    inbox_p.add_argument("--all", action="store_true", help="Include resolved and dismissed reports")

    ing_p = sub.add_parser("ingest", parents=[sub_common], help="Ingest a single signal")
    ing_p.add_argument("--kind", required=True)
    ing_p.add_argument("--area", required=True)
    ing_p.add_argument("--title", required=True)
    ing_p.add_argument("--brief", default="")
    ing_p.add_argument("--severity", type=int, default=2)
    ing_p.add_argument("--feasibility", type=float, default=0.7)
    ing_p.add_argument("--source", default="cli")
    ing_p.add_argument("--signature", default="")
    ing_p.add_argument("--tool-name", default="")

    ack_p = sub.add_parser("ack", parents=[sub_common], help="Acknowledge a signal report")
    ack_p.add_argument("report_id")

    dis_p = sub.add_parser("dismiss", parents=[sub_common], help="Dismiss a signal report with a note")
    dis_p.add_argument("report_id")
    dis_p.add_argument("--note", required=True, help="Reason for dismissal")

    res_p = sub.add_parser("resolve", parents=[sub_common], help="Resolve a signal report and optionally attach a check")
    res_p.add_argument("report_id")
    res_p.add_argument("--note", default="", help="Resolution note")
    res_p.add_argument("--check-cmd", default=None, help="JSON argv array for a post-ship follow-up command check")
    res_p.add_argument("--due-hours", type=float, default=24.0, help="Hours until follow-up check is due")
    res_p.add_argument("--expect-exit", type=int, default=0, help="Expected exit code for follow-up check")
    res_p.add_argument("--expect-stdout", default="", help="Substring expected in follow-up stdout")

    sub.add_parser("check-due", parents=[sub_common], help="Run pending follow-up checks whose due_at has passed")

    scout_p = sub.add_parser("scout-run", parents=[sub_common], help="Run a persistent-memory meta-scout")
    scout_p.add_argument("--name", default="agent-feedback-scout", help="Scout name")

    retro_p = sub.add_parser("retro", parents=[sub_common], help="Run automated Retro loop over recent outcomes and repeats")
    retro_p.add_argument("--days", type=int, default=7, help="Lookback window in days (default: 7)")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    state_root = args.state.expanduser().resolve() if args.state else None

    try:
        if args.cmd == "scan":
            out = sig_rt.scan_sources(
                state_root=state_root,
                vault_path=args.vault,
                window_minutes=args.window_minutes,
            )
            if args.json:
                _print_json(out)
            else:
                print(
                    f"signals scan: scanned={out['scanned']} added={out['added']} "
                    f"open={out['open_reports']}/{out['reports_total']}"
                )
            return 0

        if args.cmd == "inbox":
            statuses = sig_rt.REPORT_STATUSES if args.all else ("open", "acked", "regressed")
            items = sig_rt.rank_inbox(
                top_k=args.top,
                area=args.area,
                statuses=statuses,
                state_root=state_root,
            )
            if args.json:
                _print_json(items)
            else:
                print(_format_inbox(items))
            return 0

        if args.cmd == "ingest":
            out = sig_rt.ingest_signal(
                kind=args.kind,
                area=args.area,
                title=args.title,
                brief=args.brief,
                severity=args.severity,
                feasibility=args.feasibility,
                source=args.source,
                signature=args.signature,
                tool_name=args.tool_name,
                state_root=state_root,
            )
            if args.json:
                _print_json(out)
            else:
                print(f"ingested {out['raw']['id']} ({out['raw']['area']}/{out['raw']['kind']}): {out['raw']['title']}")
            return 0

        if args.cmd == "ack":
            out = sig_rt.ack_report(args.report_id, state_root=state_root)
            if args.json:
                _print_json(out)
            else:
                print(f"{out['id']} -> {out['status']}")
            return 0

        if args.cmd == "dismiss":
            out = sig_rt.dismiss_report(args.report_id, args.note, state_root=state_root)
            if args.json:
                _print_json(out)
            else:
                print(f"{out['id']} -> {out['status']} ({out['dismissal_note']})")
            return 0

        if args.cmd == "resolve":
            check_argv = None
            if args.check_cmd is not None:
                try:
                    parsed = json.loads(args.check_cmd)
                except ValueError as exc:
                    raise ValueError(f"--check-cmd must be valid JSON array: {exc}") from None
                if not isinstance(parsed, list):
                    raise ValueError("--check-cmd must be a JSON array of argv strings")
                check_argv = parsed
            out = sig_rt.resolve_report(
                args.report_id,
                note=args.note,
                check_argv=check_argv,
                due_hours=args.due_hours,
                expect_exit=args.expect_exit,
                expect_stdout_contains=args.expect_stdout,
                state_root=state_root,
            )
            if args.json:
                _print_json(out)
            else:
                chk_msg = f" + check {out['check']['id']}" if out.get("check") else ""
                print(f"{out['report']['id']} -> {out['report']['status']}{chk_msg}")
            return 0

        if args.cmd == "check-due":
            out = sig_rt.run_due_checks(state_root=state_root)
            if args.json:
                _print_json(out)
            else:
                print(
                    f"checks: checked={out['checked']} passed={out['passed']} "
                    f"failed={out['failed']} regressed={len(out['regressed_reports'])}"
                )
            return 0

        if args.cmd == "scout-run":
            out = sig_rt.run_meta_scout(name=args.name, state_root=state_root)
            if args.json:
                _print_json(out)
            else:
                print(
                    f"scout {out['scout']}: observations={out['observations']} "
                    f"new_signals={len(out['new_signals'])} mem={out['memory_bytes']}B"
                )
            return 0

        if args.cmd == "retro":
            out = sig_rt.retro_loop(days=args.days, state_root=state_root)
            if args.json:
                _print_json(out)
            else:
                print(out["summary"])
                for upg in out["upgrades"]:
                    print(f"  - [{upg['layer']}] ({upg['area']}) {upg['title']}: {upg['action']}")
            return 0

    except (ValueError, KeyError, OSError) as exc:
        print(f"ERROR: {exc} | FIX: check arguments or signal report ID", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
