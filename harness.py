#!/usr/bin/env python3
"""Command-line entry point for Fleet, the unified portable agent harness and swarm workbench."""
import argparse
import json
import os
import sqlite3
import subprocess
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves this folder off the path
from harness_runtime.core import dispatch_research, memory_call, registry, review_callback, state_dir
from harness_runtime.hindsight import HindsightError
from harness_runtime.research import ResearchBusy


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state', type=Path, help='Use a specified local state directory')
    commands = p.add_subparsers(dest='command', required=True)
    commands.add_parser('mcp', help='Run the local MCP server over standard input/output')
    status = commands.add_parser('status', help='Show whether Fleet is live in each app')
    status.add_argument('--json', action='store_true', help='Only the runtime and state location, as JSON')
    commands.add_parser('setup', help='Install or repair Fleet in every app on this machine (backed up, reversible)')
    sdiff = commands.add_parser('swarm-diff', help='Check Antigravity built-in Swarm sidecar for upstream drift')
    sdiff.add_argument('--json', action='store_true', help='Output JSON drift report')
    sdiff.add_argument('--update-baseline', action='store_true', help='Record current built-in Swarm as the new baseline')
    audit = commands.add_parser('audit', help='Read-only Trust Pyramid environment audit for a repository')
    audit.add_argument('path', nargs='?', default=None, help='Repository directory to audit (default: . or fleet root for --skills)')
    audit.add_argument('--skills', action='store_true', help='Audit Fleet skills for bloat, collisions, and anti-slop')
    audit.add_argument('--hotspots', action='store_true', help='Scan repo git churn and oversized modules for deepening candidates')
    audit.add_argument('--days', type=int, default=30, help='Commit history lookback days for --hotspots (default: 30)')
    audit.add_argument('--json', action='store_true', help='Emit JSON report')
    forge_p = commands.add_parser('forge', help='Search, scaffold, verify, run, and improve forged local tools and verifiers')
    forge_p.add_argument('forge_args', nargs=argparse.REMAINDER, help='search | list | scaffold | verify | promote | run | feedback | improve | rollback | stats | describe')
    make_p = commands.add_parser('make', add_help=False, help='Make pictures, video, music, sound, voice, 3D models or LLM answers on Google Colab GPUs')
    make_p.add_argument('make_args', nargs=argparse.REMAINDER, help='picture | video | music | sound | voice | 3d | text | wait | numbers | stop | local | signin')
    fb_p = commands.add_parser('feedback', help='Record, route, and summarize corrections, friction, and tool failures')
    fb_p.add_argument('feedback_args', nargs=argparse.REMAINDER, help='record | summary | list | resolve | mine-sessions')
    sig_p = commands.add_parser('signals', help='Harvest, deduplicate, rank, resolve, and check follow-up signals')
    sig_p.add_argument('signals_args', nargs=argparse.REMAINDER, help='scan | inbox | ingest | ack | dismiss | resolve | check-due | scout-run | retro')
    id_p = commands.add_parser('ideate', help='Challenge ideas with blind-spot critique, 3 mutations, and StrongDM-style NLSpecs')
    id_p.add_argument('ideate_args', nargs=argparse.REMAINDER, help='challenge | propose')
    rb_p = commands.add_parser('review-bench', add_help=False, help='Run the frozen SHA-256 review incident-replay benchmark')
    rb_p.add_argument('review_bench_args', nargs=argparse.REMAINDER, help='Arguments forwarded to scripts/review_bench.py')
    oc_p = commands.add_parser('opencode-agent', add_help=False, help='List or run OpenCode Fleet agents (architect, verifier, mahoraga, grader, general, explore)')
    oc_p.add_argument('opencode_agent_args', nargs=argparse.REMAINDER, help='list | run ... forwarded to scripts/opencode_agent.py')
    eff = commands.add_parser('efficiency', add_help=False, help='Where time and usage went in your sessions, what was lost, and what fixes it')
    eff.add_argument('efficiency_args', nargs=argparse.REMAINDER, help='[--hours N] [--session ID] [--start] [--errors] [--json]')
    lessons = commands.add_parser('lessons', help='The short ranked list of lessons every session and worker reads')
    lessons.add_argument('lesson_args', nargs=argparse.REMAINDER, help='add TEXT | again N | promote N CHECK [--level LEVEL] | drop N')
    skills = commands.add_parser('skills', help='Which skills a request needs (never named by the owner), and their updates')
    skills.add_argument('request', nargs='*', help='The request to route, in quotes')
    skills.add_argument('--check', action='store_true', help='Report catalog entries whose skill file is missing')
    skills.add_argument('--refresh', nargs='+', metavar='SOURCE', help='Update these skill sources now')
    skills.add_argument('--apply', nargs='+', metavar='SOURCE', help='Apply a held update after reading it')
    skills.add_argument('--add', metavar='REPO', help='Put a skill or pack on the shelf (git address or folder) and say its price')
    skills.add_argument('--path', default='', help='With --add: the folder in REPO that holds the skills')
    skills.add_argument('--id', default='', help='With --add: the pack name (default: the repo name)')
    skills.add_argument('--when', nargs='+', action='extend', default=[], metavar='SKILL=REGEX', help='With --add: the words that call a skill')
    skills.add_argument('--approve', default='', metavar='COMMIT', help='With --add: install what was held at this commit, after reading it')
    ref = commands.add_parser('ref', help='Save a video or link the owner sent, with his words, in the vault references/ folder')
    ref.add_argument('ref_args', nargs=argparse.REMAINDER, help='add URL --words TEXT [--meaning TEXT] | list')
    ratchet = commands.add_parser('ratchet', help='Measure the always-on budget, run the golden tasks, keep a harness change only if it scores better')
    ratchet.add_argument('ratchet_args', nargs=argparse.REMAINDER, help='measure | run | compare | try')
    evo = commands.add_parser('evolve', help='Inspect or run the recursive self-improvement loop')
    evo.add_argument('evolve_args', nargs=argparse.REMAINDER, help='status | run | rollback')
    guard = commands.add_parser('guard', help='Prove every app still starts on the same rules, memory and skills; repair drift')
    guard.add_argument('guard_args', nargs=argparse.REMAINDER, help='run [--no-live] | status')
    ui = commands.add_parser('ui', help='Launch the standalone Fleet Swarm Command Center')
    ui.add_argument('ui_args', nargs=argparse.REMAINDER, help='Arguments forwarded to fleet_pane/main.mjs')
    research = commands.add_parser('research', help='Check upstream sources or run the maintenance worker')
    research.add_argument('action', choices=['check', 'watch', 'acknowledge', 'review', 'reviews'])
    research.add_argument('--retry-failed', action='store_true', help='Explicitly retry failed review jobs')
    research.add_argument('--retry-uncertain', action='store_true', help='Explicitly retry interrupted review jobs')
    research.add_argument('--source-id', help='Reviewed source identifier')
    research.add_argument('--sha256', help='Reviewed finding hash')
    research.add_argument('--force', action='store_true', help='Check even when not yet due')
    lib = commands.add_parser('library', help='Manage the versioned local capability library')
    sub = lib.add_subparsers(dest='action', required=True)
    sub.add_parser('drafts')
    server = sub.add_parser('serve', help='Run the authenticated shared library service')
    server.add_argument('--bind', default='127.0.0.1'); server.add_argument('--port', type=int, default=8734)
    server.add_argument('--tls-cert'); server.add_argument('--tls-key')
    lst = sub.add_parser('list'); lst.add_argument('--kind'); lst.add_argument('--name')
    draft = sub.add_parser('draft')
    for field in ('kind', 'name', 'version', 'source', 'provenance'):
        draft.add_argument('--' + field, required=True)
    draft.add_argument('--author', help='Required for local registry; remote identity comes from the credential')
    review = sub.add_parser('review'); review.add_argument('draft_id'); review.add_argument('--reviewer', help='Required for local registry; remote identity comes from the credential'); review.add_argument('--notes', required=True)
    publish = sub.add_parser('publish'); publish.add_argument('draft_id')
    examine = sub.add_parser('inspect-draft'); examine.add_argument('draft_id')
    draft_export = sub.add_parser('export-draft'); draft_export.add_argument('draft_id'); draft_export.add_argument('destination')
    hist = sub.add_parser('history'); hist.add_argument('kind'); hist.add_argument('name')
    for name in ('get', 'rollback', 'export'):
        op = sub.add_parser(name); op.add_argument('kind'); op.add_argument('name')
        if name == 'rollback': op.add_argument('version')
        else: op.add_argument('--version')
        if name == 'export': op.add_argument('destination')
    mem = commands.add_parser('memory', help='Call the configured Hindsight server; read text from standard input')
    mem.add_argument('action', choices=['recall', 'retain', 'reflect'])
    mem.add_argument('--scope', choices=['default', 'personal', 'shared'], default='default')
    return p


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    p = parser()
    args, unknown = p.parse_known_args(raw_argv)
    if unknown and args.command not in ('signals', 'ideate', 'review-bench', 'opencode-agent', 'make', 'efficiency'):
        args = p.parse_args(raw_argv)
    here = Path(__file__).resolve().parent
    root = (args.state or state_dir()).expanduser().resolve()
    try:
        if args.command == 'mcp':
            from harness_runtime.mcp_server import serve
            sys.path.insert(0, str(here / 'scripts'))
            import hindsight_setup
            hindsight_setup.ensure_background()
            serve(root)
            return 0
        if args.command == 'status' and args.json:
            print(json.dumps({'state': str(root), 'library': 'configured remote service' if os.environ.get('HARNESS_REGISTRY_URL') else str(root / 'library.sqlite3'), 'memory': 'Hindsight (configured)' if os.environ.get('HINDSIGHT_API_URL') and os.environ.get('HINDSIGHT_BANK_ID') else 'Hindsight (local default or not configured)', 'research_interval_hours': 72}, indent=2))
            return 0
        if args.command == 'audit':
            cmd = [sys.executable, str(here / 'scripts' / 'env_audit.py')]
            if args.skills:
                cmd.append('--skills')
            if args.hotspots:
                cmd.extend(['--hotspots', '--days', str(args.days)])
            if args.json:
                cmd.append('--json')
            if args.path is not None:
                cmd.extend(['--', args.path])
            return subprocess.run(cmd).returncode
        if args.command == 'forge':
            return subprocess.run([sys.executable, str(here / 'scripts' / 'forge.py'), '--state', str(root), *(args.forge_args or ['list'])]).returncode
        if args.command == 'make':
            from harness_runtime.make.cli import main as make_main
            return make_main(root, raw_argv[raw_argv.index('make') + 1:])
        if args.command == 'feedback':
            return subprocess.run([sys.executable, str(here / 'scripts' / 'feedback.py'), '--state', str(root), *(args.feedback_args or ['summary'])]).returncode
        if args.command == 'signals':
            tail = raw_argv[raw_argv.index('signals') + 1:]
            return subprocess.run([sys.executable, str(here / 'scripts' / 'signals.py'), '--state', str(root), *(tail or ['inbox'])]).returncode
        if args.command == 'ideate':
            tail = raw_argv[raw_argv.index('ideate') + 1:]
            return subprocess.run([sys.executable, str(here / 'scripts' / 'ideate.py'), '--state', str(root), *(tail or ['propose'])]).returncode
        if args.command == 'review-bench':
            tail = raw_argv[raw_argv.index('review-bench') + 1:]
            return subprocess.run([sys.executable, str(here / 'scripts' / 'review_bench.py'), *tail]).returncode
        if args.command == 'opencode-agent':
            tail = raw_argv[raw_argv.index('opencode-agent') + 1:]
            return subprocess.run([sys.executable, str(here / 'scripts' / 'opencode_agent.py'), *(tail or ['list'])]).returncode
        if args.command == 'efficiency':
            sys.path.insert(0, str(here / 'scripts'))
            from efficiency import main as efficiency_main
            return efficiency_main(raw_argv[raw_argv.index('efficiency') + 1:])
        if args.command == 'lessons':
            return subprocess.run([sys.executable, str(here / 'scripts' / 'lessons.py'), *args.lesson_args]).returncode
        if args.command == 'skills' and args.add:
            extra = ['--add', args.add, '--path', args.path, '--id', args.id, *(['--when', *args.when] if args.when else [])]
            return subprocess.run([sys.executable, '-I', str(here / 'scripts' / 'skill_add.py'), *extra, *(['--approve', args.approve] if args.approve else [])]).returncode
        if args.command == 'skills':
            extra = ['--check'] if args.check else ['--refresh', *args.refresh] if args.refresh else ['--apply', *args.apply] if args.apply else ['--route', ' '.join(args.request)]
            return subprocess.run([sys.executable, '-I', str(here / 'scripts' / 'skill_router.py'), *extra]).returncode
        if args.command == 'ref':
            return subprocess.run([sys.executable, str(here / 'scripts' / 'refs.py'), *(args.ref_args or ['list'])]).returncode
        if args.command == 'ratchet':
            return subprocess.run([sys.executable, str(here / 'scripts' / 'ratchet.py'), *(args.ratchet_args or ['measure'])]).returncode
        if args.command == 'evolve':
            return subprocess.run([sys.executable, str(here / 'scripts' / 'evolve.py'), *args.evolve_args]).returncode
        if args.command == 'guard':
            return subprocess.run([sys.executable, str(here / 'scripts' / 'guard.py'), *(args.guard_args or ['status'])]).returncode
        if args.command in ('status', 'setup'):
            script = 'status.py' if args.command == 'status' else 'install.py'
            return subprocess.run([sys.executable, str(here / 'scripts' / script)]).returncode
        if args.command == 'swarm-diff':
            cmd = [sys.executable, str(here / 'scripts' / 'swarm_upstream.py'), 'update-baseline' if args.update_baseline else 'check']
            if args.json:
                cmd.append('--json')
            return subprocess.run(cmd).returncode
        if args.command == 'ui':
            main_mjs = here / 'sidecars' / 'fleet_pane' / 'main.mjs'
            if not main_mjs.is_file():
                raise ValueError('Fleet sidecar UI entrypoint not found')
            return subprocess.run(['node', str(main_mjs), '--standalone', *args.ui_args]).returncode
        if args.command == 'research':
            from harness_runtime.research import acknowledge, run_cycle, run_worker
            if args.action == 'watch':
                callback = review_callback(root)
                run_worker(root / 'research', on_report=callback, max_sleep=300 if callback else 3600)
                return 0
            if args.action == 'review':
                out = dispatch_research(root, retry_failed=args.retry_failed, retry_uncertain=args.retry_uncertain, max_jobs=3)
            elif args.action == 'reviews':
                from harness_runtime.maintenance import list_reviews
                out = list_reviews(root / 'research')
            elif args.action == 'acknowledge':
                if not args.source_id or not args.sha256:
                    raise ValueError('acknowledge requires --source-id and --sha256')
                out = {'acknowledged': acknowledge(root / 'research', source_id=args.source_id, sha256=args.sha256)}
            else:
                out = run_cycle(root / 'research', force=args.force)
                if review_callback(root): out['review_dispatch'] = dispatch_research(root, max_jobs=1)
        elif args.command == 'memory':
            text = sys.stdin.read(128 * 1024 + 1)
            if len(text.encode('utf-8')) > 128 * 1024:
                raise ValueError('input exceeds 128 KiB')
            out = memory_call(args.action, text, args.scope)
        else:
            if args.action == 'serve':
                from harness_runtime.registry_http import RegistryHTTPServer
                credentials = json.loads(os.environ.get('HARNESS_REGISTRY_CREDENTIALS', '{}'))
                root.mkdir(parents=True, exist_ok=True, mode=0o700)
                server = RegistryHTTPServer(root / 'library.sqlite3', credentials, host=args.bind, port=args.port, tls_cert=args.tls_cert, tls_key=args.tls_key)
                print(f'Registry serving on {server.server_address}', file=sys.stderr, flush=True)
                try: server.serve_forever()
                finally: server.server_close()
                return 0
            store = registry(root)
            if args.action == 'drafts': out = store.list_drafts()
            elif args.action == 'list': out = store.list_revisions(args.kind, args.name)
            elif args.action == 'draft': out = store.create_draft(args.kind, args.name, args.version, args.source, args.provenance, args.author)
            elif args.action == 'review': out = store.review(args.draft_id, args.reviewer, args.notes)
            elif args.action == 'publish': out = store.publish(args.draft_id)
            elif args.action == 'inspect-draft': out = store.get_draft(args.draft_id)
            elif args.action == 'export-draft': out = store.export_draft(args.draft_id, args.destination)
            elif args.action == 'get': out = store.get(args.kind, args.name, args.version)
            elif args.action == 'history': out = store.history(args.kind, args.name)
            elif args.action == 'rollback': out = store.rollback(args.kind, args.name, args.version)
            elif args.action == 'export': out = store.export(args.kind, args.name, args.destination, args.version)
            else: raise ValueError('unknown action')
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError, HindsightError, ResearchBusy) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1
    except sqlite3.Error:
        print('Error: the local registry database could not be accessed', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
