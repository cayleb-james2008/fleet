"""What each agent-facing tool does."""
from __future__ import annotations
import os
from pathlib import Path
import sys
from .core import memory_call, registry
from .make import tool as make_tool
from .mcp_tools import check


def call_tool(root, name, args):
    check(name, args)
    if name == 'make':
        return make_tool.run(Path(root), args)
    if name.startswith('library_'):
        store = registry(root)
        if name == 'library_list': return store.list_revisions(args.get('kind'), args.get('name'))
        if name == 'library_get': return store.get(args['kind'], args['name'], args.get('version'))
        if name == 'library_drafts': return store.list_drafts()
        if name == 'library_propose': return store.create_draft(args['kind'], args['name'], args['version'], args['source'], args['provenance'], args.get('author'))
        if name == 'library_export': return store.export(args['kind'], args['name'], args['destination'], args.get('version'))
    if name == 'research_check':
        from .research import run_cycle
        report = run_cycle(Path(root) / 'research', force=args.get('force', False))
        pending = report.get('pending_changes', [])
        compact = []
        for finding in pending[-10:]:
            item = {k: v for k, v in finding.items() if k not in ('release', 'previous', 'feed_changes')}
            item['release'] = {k: v for k, v in (finding.get('release') or {}).items() if k != 'notes'}
            if finding.get('previous'):
                item['previous'] = {k: v for k, v in finding['previous'].items() if k in ('version', 'sha256', 'url')}
            compact.append(item)
        report['pending_changes'] = compact
        report['pending_total'] = len(pending)
        return report
    if name in ('research_reviews', 'research_review_get'):
        from .maintenance import list_reviews
        jobs = list_reviews(Path(root) / 'research')['jobs']
        if name == 'research_review_get':
            if args['job_id'] not in jobs: raise ValueError('review job not found')
            return jobs[args['job_id']]
        recent = list(jobs.items())[-20:]
        return {'total': len(jobs), 'jobs': [{'job_id': key, 'source_id': value.get('source_id'), 'status': value.get('status'), 'summary': value.get('review', {}).get('summary')} for key, value in recent]}
    if name == 'research_acknowledge':
        from .research import acknowledge
        return {'acknowledged': acknowledge(Path(root) / 'research', source_id=args['source_id'], sha256=args['sha256'])}
    if name.startswith('memory_'):
        return memory_call(name.removeprefix('memory_'), args['text'], args.get('scope', 'default'))
    if name in ('harness_context', 'lessons_list', 'lessons_record'):
        scripts_dir = Path(__file__).resolve().parent.parent / 'scripts'
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        import lessons as lessons_mod  # noqa: E402
        base = Path(root)
        lessons_path = Path(os.environ.get('HARNESS_LESSONS') or (base / 'top-lessons.md'))
        if name == 'lessons_list':
            return {'lessons': lessons_mod.list_rows(lessons_path)}
        if name == 'lessons_record':
            try:
                return lessons_mod.record_lesson(args['text'], lessons_path=lessons_path)
            except SystemExit as exc:
                raise ValueError(str(exc)) from None
        decisions_path = Path(os.environ.get('HARNESS_DECISIONS') or (base / 'decisions.md'))
        decisions_text = decisions_path.read_text(encoding='utf-8')[:6000] if decisions_path.is_file() else ''
        import decisions_hook as hook_mod  # noqa: E402
        from .core import state_dir, vault_root
        explicit_store = Path(root).resolve() != state_dir().resolve() and not os.environ.get('FLEET_VAULT')
        vault = (Path(root) / 'vault') if explicit_store else vault_root()
        vault = vault if (vault / 'Home.md').is_file() else None
        project_note = ''
        if vault is not None:
            try:
                decisions_text = hook_mod._now_section(hook_mod._frontmatter((vault / 'decisions.md').read_text(encoding='utf-8'))[1])[:6000]
            except OSError:
                pass
            wanted = str(args.get('project') or '').strip().lower()
            for note in sorted((vault / 'projects').glob('*.md')) if wanted else []:
                meta, body = hook_mod._frontmatter(note.read_text(encoding='utf-8'))
                if wanted in (note.stem.lower(), str(meta.get('name') or '').lower()):
                    project_note = hook_mod._above_log(body)[:6000]
                    break
        top_text = lessons_path.read_text(encoding='utf-8')[:4000] if lessons_path.is_file() else ''
        rows = lessons_mod.list_rows(lessons_path)
        evolve_log = base / 'evolve' / 'log.md'
        recent_evolve = ''
        if evolve_log.is_file():
            for line in reversed(evolve_log.read_text(encoding='utf-8', errors='replace').splitlines()[-30:]):
                if ' SHIPPED:' in line:
                    recent_evolve = line.strip()[:260]
                    break
        recalled = []
        project = args.get('project')
        if project and os.environ.get('HARNESS_NO_HINDSIGHT') != '1':
            try:
                res = memory_call('recall', project, 'default')
                for item in (res.get('results') or [])[:3]:
                    if isinstance(item, dict):
                        txt = item.get('text') or item.get('content') or item.get('fact') or ''
                        if isinstance(txt, str) and txt.strip():
                            recalled.append(' '.join(txt.split())[:180])
            except Exception:
                pass
        rules_path = Path(os.environ.get('HARNESS_RULES') or Path.home() / '.agents' / 'AGENTS.md')
        if not rules_path.is_file():
            rules_path = Path(__file__).resolve().parent.parent / 'CORE.md'
        # whole, always: the end is where the strictest rules stand, and a cut at 9,000 had silently dropped them
        rules_text = rules_path.read_text(encoding='utf-8', errors='replace') if rules_path.is_file() else ''
        return {
            'rules': rules_text,
            'decisions': decisions_text,
            'top_lessons': top_text,
            'promoted_ready': [r for r in rows if r['promote_ready']],
            'recent_evolve': recent_evolve,
            'recalled': recalled,
            'vault': str(vault) if vault is not None else '',
            'project_note': project_note,
        }
    if name.startswith('forge_'):
        from . import forge
        base = Path(root)
        if name == 'forge_search':
            return forge.search_tools(args['query'], kind=args.get('kind'), domain=args.get('domain'), limit=args.get('limit', 10), state_root=base)
        if name == 'forge_list':
            return forge.list_tools(kind=args.get('kind'), include_drafts=args.get('include_drafts', True), state_root=base)
        if name == 'forge_scaffold':
            return forge.scaffold(args['name'], template=args.get('template', 'tool-cli'), description=args['description'], domain=args.get('domain', 'general'), action_tier=args.get('action_tier', 'read'), allow_network=args.get('allow_network', False), state_root=base)
        if name == 'forge_verify':
            return forge.verify(args['name'], state_root=base)
        if name == 'forge_run':
            return forge.run_tool(args['name'], args.get('args'), stdin_data=args.get('stdin_data'), state_root=base)
        if name == 'forge_feedback':
            return forge.add_feedback(args['name'], {'kind': args.get('kind', 'negative'), 'note': args['note'], 'args': args.get('args', []), 'expect_exit': args.get('expect_exit', 0)}, state_root=base)
        if name == 'forge_stats':
            return forge.tool_stats(args.get('name'), state_root=base)
    if name in ('feedback_record', 'feedback_summary'):
        scripts_dir = Path(__file__).resolve().parent.parent / 'scripts'
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        import feedback as feedback_mod  # noqa: E402
        base = Path(root)
        if name == 'feedback_record':
            return feedback_mod.record_feedback(args['kind'], args['area'], args['summary'], evidence=args.get('evidence', ''), tool_name=args.get('tool_name', ''), state_root=base)
        return feedback_mod.feedback_summary(days=args.get('days', 30), feedback_path=base / 'feedback' / 'feedback.jsonl')
    if name in ('signals_inbox', 'signals_ingest', 'signals_check_due'):
        from . import signals as signals_rt
        base = Path(root)
        if name == 'signals_inbox':
            return signals_rt.rank_inbox(top_k=args.get('top_k', 5), area=args.get('area'), state_root=base)
        if name == 'signals_ingest':
            return signals_rt.ingest_signal(
                kind=args['kind'],
                area=args['area'],
                title=args['title'],
                brief=args.get('brief', ''),
                severity=args.get('severity', 2),
                feasibility=args.get('feasibility', 0.7),
                source=args.get('source', 'mcp'),
                state_root=base,
            )
        return signals_rt.run_due_checks(state_root=base)
    if name == 'signals_ideate':
        scripts_dir = Path(__file__).resolve().parent.parent / 'scripts'
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        import ideate as ideate_mod  # noqa: E402
        base = Path(root)
        if args['action'] == 'challenge':
            if not args.get('idea'):
                raise ValueError('idea is required when action is challenge')
            return ideate_mod.challenge_idea(args['idea'], domain=args.get('domain', 'fleet'), live=False, state_root=base)
        return ideate_mod.propose_specs(project=args.get('project', 'fleet'), top=args.get('top', 3), to_inbox=args.get('to_inbox', False), live=False, state_root=base)
    if name in ('opencode_agent_list', 'opencode_agent_run'):
        import subprocess as _subproc
        scripts_dir = Path(__file__).resolve().parent.parent / 'scripts'
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        import opencode_agent as oc_agent  # noqa: E402
        if name == 'opencode_agent_list':
            return oc_agent.list_agents()
        try:
            return oc_agent.run_agent(
                args['agent'],
                args['prompt'],
                cwd=args.get('cwd'),
                model=args.get('model'),
                worktree=args.get('worktree'),
                session_id=args.get('session_id'),
                title=args.get('title'),
                parent_conversation_id=args.get('parent_conversation_id'),
                auto=args.get('auto', False),
                archived=args.get('archived', False),
                standalone=args.get('standalone', False),
                timeout=args.get('timeout', 600),
            )
        except (RuntimeError, _subproc.TimeoutExpired) as exc:
            raise OSError(str(exc)) from exc
    raise ValueError('unknown tool')
