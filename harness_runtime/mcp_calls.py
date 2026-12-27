"""What each agent-facing tool does."""
from __future__ import annotations
import os
from pathlib import Path
import sys
from .core import memory_call
from .make import tool as make_tool
from .mcp_tools import check


def call_tool(root, name, args):
    check(name, args)
    if name == 'make':
        return make_tool.run(Path(root), args)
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
        resolved_project = str(args.get('project') or '').strip()
        if vault is not None:
            try:
                decisions_text = hook_mod._now_section(hook_mod._frontmatter((vault / 'decisions.md').read_text(encoding='utf-8', errors='replace'))[1])[:6000]
            except OSError:
                pass
            if resolved_project:
                from .voice import resolve_project_note
                matched = resolve_project_note(vault, resolved_project)
                if matched is not None:
                    resolved_project = matched['slug']
                    try:
                        _, body = hook_mod._frontmatter(matched['path'].read_text(encoding='utf-8', errors='replace'))
                        project_note = hook_mod._above_log(body)[:6000]
                    except OSError:
                        pass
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
        project = resolved_project or args.get('project')
        if project and os.environ.get('HARNESS_NO_HINDSIGHT') != '1':
            try:
                res = memory_call('recall', project, 'default')
                raw_recalled = []
                for item in (res.get('results') or [])[:6]:
                    if isinstance(item, dict):
                        txt = item.get('text') or item.get('content') or item.get('fact') or ''
                        if isinstance(txt, str) and txt.strip():
                            raw_recalled.append(' '.join(txt.split())[:180])
                recalled = hook_mod.dedup_bullets(raw_recalled, project_note + '\n' + decisions_text)[:3]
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
    if name == 'vault_search':
        from .core import state_dir, vault_root
        from .vault_search import search as fts_search
        explicit_store = Path(root).resolve() != state_dir().resolve() and not os.environ.get('FLEET_VAULT')
        v_dir = (Path(root) / 'vault') if explicit_store else vault_root()
        extra_roots = [] if explicit_store else None
        return fts_search(args['query'], vault=v_dir, state_root=Path(root), kind=args.get('kind'),
                          limit=args.get('limit', 8), extra_skill_roots=extra_roots)
    if name == 'oss_vet':
        from .oss_vet import vet_directory
        return vet_directory(args['path'], workspace_root=args.get('workspace_root'), max_preview_chars=args.get('max_preview_chars', 6000))
    raise ValueError('unknown tool')
