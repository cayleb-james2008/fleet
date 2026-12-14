#!/usr/bin/env python3
"""Read-only Trust Pyramid environment audit for a repository.

Measures four automatable layers from top (cheapest, most deterministic) to
bottom (most fragile), plus an advisory harness-structure scan:
  1. Codebase hygiene  - comment density, workaround comments, timer quick-fixes
  2. Static analysis   - detected lint/type/test/CI checks and lint/type suppressions
  3. Verification      - tests, runtime feature maps / verify skills, formal/property specs
  4. Agent prose       - always-on root files and skill/rule Markdown byte budgets
  5. Harness structure - agent-placed anti-patterns in instruction prose (advisory, not a gate)

Usage:
  fleet audit [PATH] [--json]
  fleet audit --skills [PATH] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

SKIP_DIRS = {
    '.git', 'node_modules', 'target', 'dist', 'dist-live-web', 'build',
    '__pycache__', '.venv', 'venv', '.next', '.nuxt', '.out', '.pytest_cache',
    '.mypy_cache', '.ruff_cache', 'vendor', '_archive', 'scratch', 'coverage',
    '.turbo', '.parcel-cache',
}

ALLOWED_DOT_DIRS = {'.agents', '.cursor', '.claude', '.codex', '.github', '.harness', '.loop'}
ALLOWED_DOT_FILES = {'.eslintrc.json', '.luaurc', '.editorconfig', '.gitignore'}

CODE_EXTS = {
    '.py', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.rs', '.go',
    '.lua', '.luau', '.java', '.kt', '.rb', '.c', '.cc', '.cpp', '.h', '.hpp',
    '.sh', '.bash', '.zsh', '.svelte', '.vue',
}

FORMAL_EXTS = {'.tla', '.lean'}
MAX_FILE_BYTES = 512 * 1024
OVERSIZED_ROOT_BYTES = 6000
OVERSIZED_FILE_LINES = 1000
MAX_SAMPLES = 8

SENSITIVE_NAME_RE = re.compile(
    r'^(?:.*(?:secret|credential|wallet).*|id_(?:rsa|ed25519).*)$',
    re.I,
)
SENSITIVE_EXTS = {'.pem', '.key', '.p12', '.pfx', '.jks', '.kdbx'}

SUPPRESSION_RE = re.compile(
    r'(?:(?://|/\*)\s*(?:eslint-disable|@ts-ignore|@ts-expect-error|@ts-nocheck|nolint\b)'
    r'|(?<!\\)#\s*(?:noqa\b|type:\s*ignore\b|pylint:\s*disable\b|pragma:\s*no\s+cover\b)'
    r'|^\s*#\[allow\(|^\s*--!nocheck\b|--\s*luacheck:\s*ignore\b)',
    re.I,
)

COMMENT_LINE_RE = re.compile(r'^\s*(?://|#(?!\[)|/\*|\*)')
LUA_COMMENT_LINE_RE = re.compile(r'^\s*--')
WORKAROUND_RE = re.compile(
    r'\b(?:workaround|quick[- ]fix|hack\s*:|temporary\s+fix|temp\s+fix|do\s+not\s+remove|don\x27t\s+remove|fixme)\b',
    re.I,
)
TIMER_HACK_RE = re.compile(
    r'\bsetTimeout\s*\([^\n]{0,120},\s*0\s*\)|\brequest(?:AnimationFrame|IdleCallback)\s*\(',
)
ANY_CAST_RE = re.compile(r'(?:\bas\s+any\b|:\s*any\b)')
PROPERTY_TOOL_RE = re.compile(r'\b(?:fast-check|hypothesis|proptest|bombadil)\b', re.I)

HARNESS_ORIGIN_RE = re.compile(r'\b(?:owner|proposed)\([^)]*\)')
HARNESS_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    'verification_rituals': [
        re.compile(r'(?:double[- ]check|re[- ]check)\s+(?:your|the|its)\s+(?:work|output|answer|result)', re.I),
        re.compile(r'after\s+every\s+(?:change|edit|step|round)\s+(?:run|rerun|re-run)\s+(?:all\s+)?(?:the\s+)?checks?', re.I),
        re.compile(r'\bcheck\s+every\s+tool\s+call\b', re.I),
        re.compile(r'\b(?:verify|review)\s+(?:every|all)\s+intermediate\b', re.I),
    ],
    'reasoning_scaffolds': [
        re.compile(r'<\s*brainstorm\s*>', re.I),
        re.compile(r'\bthink\s+out\s+loud\b', re.I),
        re.compile(r'\bthink\s+step\s+by\s+step\b', re.I),
        re.compile(r'\bdedicated\s+think\s+tool\b', re.I),
    ],
    # A mid-sentence "must" is ordinary obligation in prose, not an effort booster.
    'boosters': [
        re.compile(r'\b(?:important|must|critical)\s*[:!]', re.I),
        re.compile(r'^\s*(?:IMPORTANT|MUST|CRITICAL)\s+(?!not\b|never\b)[A-Za-z]', re.I),
    ],
    'mandatory_delegation': [
        re.compile(r'\b(?:always|must)\s+delegate\b', re.I),
        re.compile(r'\b(?:mandatory|required)\s+(?:delegation|sub-agent)\b', re.I),
        re.compile(r'\bdelegate\s+every\b', re.I),
        re.compile(r'\bfixed\s+sub-agent\s+roles?\b', re.I),
    ],
    'hidden_limits': [
        re.compile(r'\b(?:hide|hidden|do\s+not\s+show|don\x27t\s+show)\s+(?:the\s+)?(?:time|clock|budget|limit|deadline)\b', re.I),
        re.compile(r'\btoken\s+budget\s+of\s+\d+\b', re.I),
    ],
}

ROOT_PROSE_NAMES = {'AGENTS.md', 'CLAUDE.md', 'CORE.md', 'GEMINI.md'}
DEFAULT_SIZE_CAP = 545000
SKILL_BODY_LIMIT = 24000
OVERSIZED_SKILL_FILE_BYTES = 20000
EDITABLE_RE = re.compile(
    r'^(CORE\.md|agents/[a-z0-9-]+\.md|skills/[a-z0-9-]+/(SKILL\.md|references/[A-Za-z0-9_./-]+\.md))$'
)
MD_LINK_RE = re.compile(r'\[[^\]]+\]\(([^)]+)\)')


def is_sensitive_name(name: str) -> bool:
    """Deny-by-default for hidden dotfiles (except explicit safe configs) and key/secret names."""
    if name.startswith('.') and name not in ALLOWED_DOT_FILES and name not in ALLOWED_DOT_DIRS:
        return True
    low = name.lower()
    if any(low.endswith(ext) for ext in SENSITIVE_EXTS):
        return True
    return bool(SENSITIVE_NAME_RE.match(name))


def _scrub_home(text: str) -> str:
    home = str(Path.home())
    out = text.replace(home, '~') if home else text
    return re.sub(r'/(?:home|Users)/[A-Za-z0-9_.-]+', '~', out)


def _iter_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        kept = []
        for d in sorted(dirnames):
            if d in SKIP_DIRS or is_sensitive_name(d):
                continue
            if d.startswith('.') and d not in ALLOWED_DOT_DIRS:
                continue
            kept.append(d)
        dirnames[:] = kept
        base = Path(dirpath)
        for fname in sorted(filenames):
            if is_sensitive_name(fname):
                continue
            p = base / fname
            if p.is_symlink():
                continue
            yield p


def _no_symlink_components(path: Path, root: Path) -> bool:
    try:
        rel = path.relative_to(root)
    except ValueError:
        return False
    cur = root
    for part in rel.parts:
        cur = cur / part
        try:
            if cur.is_symlink():
                return False
        except OSError:
            return False
    try:
        return path.resolve().is_relative_to(root)
    except OSError:
        return False


def _is_local_file(path: Path, root: Path) -> bool:
    if not _no_symlink_components(path, root):
        return False
    try:
        return path.is_file()
    except OSError:
        return False


def _read_local_text(path: Path, root: Path) -> str | None:
    if not _is_local_file(path, root):
        return None
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None


def _detect_static_checks(root: Path) -> tuple[list[str], bool]:
    checks: set[str] = set()
    has_property_dep = False

    subdirs = ('frontend', 'web', 'app', 'client', 'opencode-plugin')
    pkg_candidates = [root / 'package.json', *(root / sub / 'package.json' for sub in subdirs)]
    for pkg in pkg_candidates:
        raw = _read_local_text(pkg, root)
        if raw is None:
            continue
        try:
            doc = json.loads(raw)
        except ValueError:
            continue
        scripts = doc.get('scripts') if isinstance(doc, dict) else None
        if isinstance(scripts, dict):
            for k, v in scripts.items():
                kl = k.lower()
                vl = str(v).lower()
                if 'lint' in kl or any(t in vl for t in ('eslint', 'biome', 'oxlint', 'lints.sh')):
                    checks.add('lint')
                if 'type' in kl or kl == 'check' or 'tsc ' in vl or vl.endswith('tsc'):
                    checks.add('typecheck')
                if 'test' in kl or 'e2e' in kl or any(t in vl for t in ('vitest', 'jest', 'playwright', 'pytest')):
                    checks.add('test')
        deps = {}
        if isinstance(doc, dict):
            for section in ('dependencies', 'devDependencies'):
                sec = doc.get(section)
                if isinstance(sec, dict):
                    deps.update(sec)
        if any(PROPERTY_TOOL_RE.search(dep) for dep in deps):
            has_property_dep = True

    pp_text = _read_local_text(root / 'pyproject.toml', root)
    if pp_text is not None:
        if 'pytest' in pp_text:
            checks.add('test')
        if any(tok in pp_text for tok in ('ruff', 'flake8', 'pylint')):
            checks.add('lint')
        if any(tok in pp_text for tok in ('mypy', 'pyright')):
            checks.add('typecheck')
        if PROPERTY_TOOL_RE.search(pp_text):
            has_property_dep = True

    cargo_text = _read_local_text(root / 'Cargo.toml', root)
    if cargo_text is not None:
        checks.update({'typecheck', 'test'})
        if PROPERTY_TOOL_RE.search(cargo_text):
            has_property_dep = True

    lint_files = ('selene.toml', '.eslintrc.json', 'eslint.config.js', 'eslint.config.mjs', 'biome.json', 'frontend/e2e/lints.sh')
    if any(_is_local_file(root / f, root) for f in lint_files):
        checks.add('lint')
    ts_files = ('tsconfig.json', '.luaurc', *(f'{sub}/tsconfig.json' for sub in subdirs))
    if any(_is_local_file(root / f, root) for f in ts_files):
        checks.add('typecheck')
    workflows = root / '.github' / 'workflows'
    if _no_symlink_components(workflows, root) and workflows.is_dir() and any(_is_local_file(w, root) for w in workflows.glob('*.y*ml')):
        checks.add('ci')

    return sorted(checks), has_property_dep


def _is_agent_prose(rel_posix: str, path: Path) -> tuple[bool, bool]:
    parts = path.parts
    if path.suffix.lower() != '.md':
        return False, False
    if len(parts) == 1 and parts[0] in ROOT_PROSE_NAMES:
        return True, True
    if parts[0] in {'.agents', '.cursor', '.claude', '.codex', 'skills', 'agents', 'rules'}:
        return True, False
    if len(parts) >= 2 and parts[-1] == 'SKILL.md':
        return True, False
    return False, False


def _scan_harness_prose(root: Path) -> dict[str, Any]:
    """Flag agent-placed harness anti-patterns; owner/proposed origin lines are not agent-placed."""
    found: dict[str, list[str]] = {name: [] for name in HARNESS_PATTERNS}
    for path in _iter_files(root):
        rel = path.relative_to(root)
        if not _is_agent_prose(rel.as_posix(), rel)[0]:
            continue
        text = _read_local_text(path, root)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if HARNESS_ORIGIN_RE.search(line):
                continue
            stripped = line.strip()
            if not stripped:
                continue
            for name, patterns in HARNESS_PATTERNS.items():
                if any(pattern.search(stripped) for pattern in patterns):
                    found[name].append(f'{rel.as_posix()}:{lineno}: {stripped[:120]}')
    report: dict[str, Any] = {
        name: {'count': len(items), 'samples': items[:MAX_SAMPLES]}
        for name, items in found.items()
    }
    report['finding_count'] = sum(len(items) for items in found.values())
    return report


def audit_repo(target: Path) -> dict[str, Any]:
    root = target.expanduser().resolve()
    if not root.exists():
        raise ValueError(f'path does not exist: {_scrub_home(str(target))}')
    if not root.is_dir():
        raise ValueError(f'path is not a directory: {_scrub_home(str(target))}')

    detected_checks, has_property_dep = _detect_static_checks(root)

    files_scanned = 0
    code_lines = 0
    comment_lines = 0
    suppressions: list[str] = []
    workarounds: list[str] = []
    timer_hacks: list[str] = []
    any_casts: list[str] = []
    oversized_files: list[str] = []

    has_feature_map = False
    feature_maps: list[str] = []
    has_contract = _is_local_file(root / '.harness' / 'contract.json', root) or _is_local_file(root / '.loop' / 'verify', root)
    has_tests = False
    formal_specs: list[str] = []

    prose_files: list[dict[str, Any]] = []
    root_bytes = 0
    oversized_roots: list[dict[str, Any]] = []

    for p in _iter_files(root):
        rel = p.relative_to(root)
        rel_posix = rel.as_posix()
        parts = rel.parts

        if parts and (parts[0] in {'tests', 'test', 'e2e'} or 'test_' in p.name or '.test.' in p.name or '.spec.' in p.name):
            has_tests = True

        if rel_posix.endswith('/features/README.md') or rel_posix == 'features/README.md':
            has_feature_map = True
            feature_maps.append(rel_posix)

        if p.suffix.lower() in FORMAL_EXTS:
            formal_specs.append(rel_posix)

        is_prose, is_root_prose = _is_agent_prose(rel_posix, rel)
        if is_prose:
            try:
                size = p.stat().st_size
            except OSError:
                continue
            entry = {'path': rel_posix, 'bytes': size}
            prose_files.append(entry)
            if is_root_prose:
                root_bytes += size
                if size > OVERSIZED_ROOT_BYTES:
                    oversized_roots.append(entry)
            continue

        if p.suffix.lower() not in CODE_EXTS:
            continue
        try:
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
            text = p.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue

        files_scanned += 1
        is_test_file = bool(
            (parts and parts[0] in {'tests', 'test', 'e2e'})
            or p.name.startswith('test_')
            or '.test.' in p.name
            or '.spec.' in p.name
        )
        ext = p.suffix.lower()
        is_js_ts = ext in {'.js', '.jsx', '.ts', '.tsx', '.mjs', '.cjs', '.svelte', '.vue'}
        is_ts = ext in {'.ts', '.tsx'} and not p.name.endswith('.d.ts')
        is_lua = ext in {'.lua', '.luau'}
        all_lines = text.splitlines()
        if not is_test_file and len(all_lines) > OVERSIZED_FILE_LINES:
            oversized_files.append(f'{rel_posix} ({len(all_lines)} lines)')

        for lineno, line in enumerate(all_lines, 1):
            stripped = line.strip()
            if not stripped:
                continue
            is_comment = bool(LUA_COMMENT_LINE_RE.match(line) if is_lua else COMMENT_LINE_RE.match(line))
            if is_comment:
                comment_lines += 1
                if not is_test_file and WORKAROUND_RE.search(line):
                    workarounds.append(f'{rel_posix}:{lineno}')
            else:
                code_lines += 1
                if is_js_ts and not is_test_file and TIMER_HACK_RE.search(line):
                    timer_hacks.append(f'{rel_posix}:{lineno}')
                if is_ts and not is_test_file and ANY_CAST_RE.search(line):
                    any_casts.append(f'{rel_posix}:{lineno}')
            if not is_test_file and SUPPRESSION_RE.search(line):
                suppressions.append(f'{rel_posix}:{lineno}')

    if has_tests and 'test' not in detected_checks:
        detected_checks = sorted(set(detected_checks) | {'test'})

    comment_ratio = round(comment_lines / max(1, code_lines + comment_lines), 3)
    harness = _scan_harness_prose(root)
    prose_total = sum(item['bytes'] for item in prose_files)
    prose_files.sort(key=lambda item: item['bytes'], reverse=True)

    recommendations: list[dict[str, str]] = []
    if workarounds or timer_hacks:
        parts = []
        if workarounds:
            parts.append(f'{len(workarounds)} workaround comments')
        if timer_hacks:
            parts.append(f'{len(timer_hacks)} timer quick-fixes')
        recommendations.append({
            'layer': '1-codebase',
            'action': (
                f'Eliminate {" and ".join(parts)} at the root cause before agents copy them as patterns.'
            ),
        })
    if oversized_files:
        recommendations.append({
            'layer': '1-codebase',
            'action': (
                f'Decompose {len(oversized_files)} source files over {OVERSIZED_FILE_LINES} lines into deeper focused modules.'
            ),
        })
    if suppressions or any_casts:
        sparts = []
        if suppressions:
            sparts.append(f'{len(suppressions)} lint/type suppressions')
        if any_casts:
            sparts.append(f'{len(any_casts)} explicit any casts')
        recommendations.append({
            'layer': '2-static',
            'action': (
                f'Audit {" and ".join(sparts)}; replace recurring escapes with explicit types or lint diagnostics that name the fix.'
            ),
        })
    if 'lint' not in detected_checks or 'typecheck' not in detected_checks:
        missing = [c for c in ('lint', 'typecheck', 'test') if c not in detected_checks]
        recommendations.append({
            'layer': '2-static',
            'action': f'Add deterministic static checks ({", ".join(missing)}) so mistakes fail locally before review.',
        })
    if not has_feature_map:
        recommendations.append({
            'layer': '3-verification',
            'action': (
                'Add a project-local verification kit with a user-POV feature map (features/README.md) '
                'and reusable launch/doctor/drive CLI so agents verify real behavior.'
            ),
        })
    if oversized_roots:
        names = ', '.join(f"{r['path']} ({r['bytes']}B)" for r in oversized_roots)
        recommendations.append({
            'layer': '4-prose',
            'action': (
                f'Shrink oversized always-on prose ({names}): move enforceable rules into types/lints/tests '
                'and delete replaced text.'
            ),
        })
    if harness['finding_count']:
        parts = [
            f"{entry['count']} {name.replace('_', ' ')}"
            for name, entry in harness.items()
            if name != 'finding_count' and entry['count']
        ]
        recommendations.append({
            'layer': '5-harness',
            'action': (
                f"Remove agent-placed harness anti-patterns ({', '.join(parts)}): verify finished work once "
                'against clear criteria, state goals instead of fixed steps, avoid boosters and mandatory delegation, '
                'and show real time/token limits.'
            ),
        })
    if code_lines >= 100 and comment_ratio > 0.25:
        recommendations.append({
            'layer': '1-codebase',
            'action': (
                f'High comment density ({comment_ratio:.1%}); strip narration comments and encode real constraints in checks.'
            ),
        })

    recommendations.sort(key=lambda item: item['layer'])

    return {
        'ok': True,
        'target': root.name,
        'codebase': {
            'files_scanned': files_scanned,
            'code_lines': code_lines,
            'comment_lines': comment_lines,
            'comment_ratio': comment_ratio,
            'suppressions': {'count': len(suppressions), 'samples': suppressions[:MAX_SAMPLES]},
            'any_casts': {'count': len(any_casts), 'samples': any_casts[:MAX_SAMPLES]},
            'oversized_files': {'count': len(oversized_files), 'samples': oversized_files[:MAX_SAMPLES]},
            'workaround_comments': {'count': len(workarounds), 'samples': workarounds[:MAX_SAMPLES]},
            'timer_hacks': {'count': len(timer_hacks), 'samples': timer_hacks[:MAX_SAMPLES]},
        },
        'static': {
            'detected_checks': detected_checks,
        },
        'verification': {
            'has_tests': has_tests,
            'has_contract': has_contract,
            'has_feature_map': has_feature_map,
            'feature_maps': feature_maps[:MAX_SAMPLES],
            'has_formal_specs': bool(formal_specs),
            'formal_specs': formal_specs[:MAX_SAMPLES],
            'has_property_testing': has_property_dep,
        },
        'prose': {
            'file_count': len(prose_files),
            'total_bytes': prose_total,
            'root_bytes': root_bytes,
            'est_root_tokens': round(root_bytes / 4),
            'oversized_roots': oversized_roots,
            'largest': prose_files[:MAX_SAMPLES],
        },
        'harness': harness,
        'recommendations': recommendations,
    }


def format_human(report: dict[str, Any]) -> str:
    cb = report['codebase']
    st = report['static']
    vr = report['verification']
    pr = report['prose']
    hr = report['harness']
    lines = [
        f"Trust Pyramid Audit — {report['target']}",
        f"  1. Codebase      {cb['files_scanned']} code files ({cb['oversized_files']['count']} >{OVERSIZED_FILE_LINES}L), {cb['comment_ratio']:.1%} comments, "
        f"{cb['workaround_comments']['count']} workaround comments, {cb['timer_hacks']['count']} timer quick-fixes",
        f"  2. Static        checks={', '.join(st['detected_checks']) or 'none'}, "
        f"suppressions={cb['suppressions']['count']}, any_casts={cb['any_casts']['count']}",
        f"  3. Verification  tests={'yes' if vr['has_tests'] else 'no'}, "
        f"feature-map={'yes' if vr['has_feature_map'] else 'no'}, "
        f"contract={'yes' if vr['has_contract'] else 'no'}, "
        f"formal={'yes' if vr['has_formal_specs'] else 'no'}, "
        f"property={'yes' if vr['has_property_testing'] else 'no'}",
        f"  4. Prose         {pr['file_count']} agent docs, {pr['total_bytes']} bytes "
        f"(Turn-0 roots: {pr['root_bytes']}B / ~{pr['est_root_tokens']} tok), "
        f"oversized roots={len(pr['oversized_roots'])}",
        f"  5. Harness       {hr['finding_count']} advisory lines "
        f"(verification={hr['verification_rituals']['count']}, boosters={hr['boosters']['count']}, "
        f"delegation={hr['mandatory_delegation']['count']}, scaffolds={hr['reasoning_scaffolds']['count']}, "
        f"limits={hr['hidden_limits']['count']})",
    ]
    if report['recommendations']:
        lines.append('  Next moves (highest pyramid layer first):')
        for rec in report['recommendations']:
            lines.append(f"    [{rec['layer']}] {rec['action']}")
    else:
        lines.append('  Next moves: clean baseline across all five layers.')
    return '\n'.join(lines)


def _strip_frontmatter(text: str) -> str:
    return re.sub(r'\A---\n.*?\n---\n', '', text, flags=re.S)


def _strip_code_spans(text: str) -> str:
    cleaned = re.sub(r'(?ms)^[ \t]*(```|~~~).*?(?:^[ \t]*\1[ \t]*$|\Z)', '', text)
    return re.sub(r'`[^`]*`', '', cleaned)


def _read_size_cap(config_path: Path | None) -> int:
    if config_path is None or not config_path.is_file():
        return DEFAULT_SIZE_CAP
    try:
        doc = json.loads(config_path.read_text(encoding='utf-8'))
        raw = doc.get('size_cap') if isinstance(doc, dict) else None
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and int(raw) > 0:
            return int(raw)
    except (OSError, ValueError, TypeError):
        pass
    return DEFAULT_SIZE_CAP


def _resolve_catalog_path(catalog_path: Path | None) -> Path | None:
    if catalog_path is not None:
        return Path(catalog_path).expanduser().resolve()
    try:
        plugin_root = Path(__file__).resolve().parent.parent
        if str(plugin_root) not in sys.path:
            sys.path.insert(0, str(plugin_root))
        from harness_runtime.core import vault_root
        cand = vault_root() / 'skills.json'
        return cand if cand.is_file() else None
    except Exception:
        return None


def _simple_regex_literals(pattern: str) -> list[str]:
    stripped = re.sub(r'\\b|\^|\$', '', pattern).strip()
    if re.fullmatch(r'[A-Za-z0-9 _-]+', stripped) and len(stripped) >= 3:
        return [stripped.lower()]
    return []


def _audit_catalog(catalog_path: Path | None, resolved_skills: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if catalog_path is None or not catalog_path.is_file():
        return [], []
    try:
        catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return [{'type': 'invalid_catalog', 'detail': f'unreadable JSON: {_scrub_home(str(catalog_path))}'}], []
    if not isinstance(catalog, dict):
        return [{'type': 'invalid_catalog', 'detail': 'catalog root must be an object'}], []

    roots = catalog.get('roots') if isinstance(catalog.get('roots'), dict) else {}
    categories = catalog.get('categories') if isinstance(catalog.get('categories'), list) else []

    collisions: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    read_owners: dict[str, list[str]] = {}
    pattern_owners: dict[str, list[str]] = {}

    for cat in categories:
        if not isinstance(cat, dict):
            continue
        cid = str(cat.get('id') or '')
        if cid in seen_ids:
            collisions.append({'type': 'duplicate_category_id', 'category': cid, 'detail': f'duplicate category id {cid}'})
        seen_ids.add(cid)

        reads = cat.get('read') if isinstance(cat.get('read'), list) else []
        seen_in_cat: set[str] = set()
        for ref in reads:
            if ref in seen_in_cat:
                collisions.append({'type': 'duplicate_read', 'category': cid, 'ref': ref, 'detail': f'{cid} lists {ref} twice'})
            seen_in_cat.add(ref)
            read_owners.setdefault(ref, []).append(cid)

            rname, _, rest = str(ref).partition(':')
            if rname == 'fleet':
                target = resolved_skills / rest / 'SKILL.md'
            elif rname in roots:
                target = Path(str(roots[rname])).expanduser() / rest / 'SKILL.md'
            else:
                collisions.append({'type': 'missing_target', 'category': cid, 'ref': ref, 'detail': f'unknown root {rname!r}'})
                continue
            if not target.is_file():
                collisions.append({
                    'type': 'missing_target',
                    'category': cid,
                    'ref': ref,
                    'detail': f'missing {_scrub_home(str(target))}',
                })

        for pat in cat.get('when', []):
            if not isinstance(pat, str):
                continue
            norm = ' '.join(pat.strip().lower().split())
            pattern_owners.setdefault(norm, []).append(cid)

    for norm, owners in sorted(pattern_owners.items()):
        if len(owners) > 1:
            collisions.append({
                'type': 'duplicate_pattern',
                'pattern': norm,
                'categories': owners,
                'detail': f'identical when pattern {norm!r} in {", ".join(owners)}',
            })

    # Detect subsumed / overlapping literal patterns across different categories
    seen_overlaps: set[tuple[str, str, str]] = set()
    for c1 in categories:
        if not isinstance(c1, dict):
            continue
        c1_id = str(c1.get('id') or '')
        for pat1 in c1.get('when', []):
            if not isinstance(pat1, str):
                continue
            for tok in _simple_regex_literals(pat1):
                for c2 in categories:
                    if not isinstance(c2, dict):
                        continue
                    c2_id = str(c2.get('id') or '')
                    if c1_id == c2_id:
                        continue
                    nots = [p for p in c2.get('not', []) if isinstance(p, str)]
                    if any(re.search(np, tok, re.I) for np in nots):
                        continue
                    for pat2 in c2.get('when', []):
                        if not isinstance(pat2, str) or pat1.strip().lower() == pat2.strip().lower():
                            continue
                        try:
                            if re.search(pat2, tok, re.I):
                                key = (min(c1_id, c2_id), max(c1_id, c2_id), tok)
                                if key not in seen_overlaps:
                                    seen_overlaps.add(key)
                                    collisions.append({
                                        'type': 'overlapping_pattern',
                                        'categories': [c1_id, c2_id],
                                        'token': tok,
                                        'detail': f'{c1_id} ({pat1!r}) overlaps {c2_id} ({pat2!r}) on {tok!r}',
                                    })
                        except re.error:
                            continue

    shared_read_targets = [
        {'target': target, 'categories': owners}
        for target, owners in sorted(read_owners.items())
        if len(owners) > 1
    ]
    return collisions, shared_read_targets


def audit_skills(
    skills_root: Path,
    catalog_path: Path | None = None,
    config_path: Path | None = None,
) -> dict[str, Any]:
    target = Path(skills_root).expanduser().resolve()
    if not target.exists():
        raise ValueError(f'path does not exist: {_scrub_home(str(skills_root))}')
    if not target.is_dir():
        raise ValueError(f'path is not a directory: {_scrub_home(str(skills_root))}')

    if (target / 'skills').is_dir():
        resolved_skills = target / 'skills'
        repo_root = target
    else:
        resolved_skills = target
        repo_root = target.parent if target.name == 'skills' else target

    if config_path is None:
        cand_cfg = repo_root / 'evolve' / 'config.json'
        if not cand_cfg.is_file():
            cand_cfg = Path(__file__).resolve().parent.parent / 'evolve' / 'config.json'
        resolved_cfg = cand_cfg if cand_cfg.is_file() else None
    else:
        resolved_cfg = Path(config_path).expanduser().resolve()

    size_cap = _read_size_cap(resolved_cfg)
    resolved_cat = _resolve_catalog_path(catalog_path)

    # Total EDITABLE bytes matching evolve.py / doctor.py
    total_editable_bytes = 0
    is_repo_layout = (repo_root / 'CORE.md').is_file() or (repo_root / 'agents').is_dir() or (repo_root / 'skills').is_dir()
    if is_repo_layout:
        for p in repo_root.rglob('*.md'):
            if p.is_symlink() or not p.is_file():
                continue
            rel_posix = p.relative_to(repo_root).as_posix()
            if EDITABLE_RE.match(rel_posix):
                try:
                    total_editable_bytes += p.stat().st_size
                except OSError:
                    continue

    skills_report: list[dict[str, Any]] = []
    unreferenced_references: list[dict[str, Any]] = []
    slop_findings: list[dict[str, Any]] = []
    broken_links: list[dict[str, Any]] = []
    skills_only_bytes = 0

    for sdir in sorted(resolved_skills.iterdir()):
        if not sdir.is_dir() or sdir.is_symlink() or sdir.name.startswith('.'):
            continue
        skill_name = sdir.name
        skill_md = sdir / 'SKILL.md'
        md_texts: dict[Path, str] = {}

        skill_md_bytes = 0
        skill_md_lines = 0
        body_bytes = 0
        over_body_limit = False

        if _is_local_file(skill_md, sdir):
            text = _read_local_text(skill_md, sdir)
            if text is not None:
                md_texts[skill_md] = text
                skill_md_bytes = skill_md.stat().st_size
                skill_md_lines = len(text.splitlines())
                body_bytes = len(_strip_frontmatter(text).encode('utf-8'))
                over_body_limit = body_bytes > SKILL_BODY_LIMIT

        ref_files: list[Path] = []
        refs_dir = sdir / 'references'
        if _no_symlink_components(refs_dir, sdir) and refs_dir.is_dir():
            for rp in sorted(refs_dir.rglob('*.md')):
                if _is_local_file(rp, sdir):
                    rtext = _read_local_text(rp, sdir)
                    if rtext is not None:
                        md_texts[rp] = rtext
                        ref_files.append(rp)

        ref_bytes = sum(rp.stat().st_size for rp in ref_files)
        skill_total_bytes = skill_md_bytes + ref_bytes
        skills_only_bytes += skill_total_bytes

        # Unreferenced references check
        for rp in ref_files:
            rel_from_skill = rp.relative_to(sdir).as_posix()
            basename = rp.name
            mentioned = any(
                (basename in txt or rel_from_skill in txt)
                for other_p, txt in md_texts.items()
                if other_p != rp
            )
            if not mentioned:
                unreferenced_references.append({
                    'skill': skill_name,
                    'path': f'{skill_name}/{rel_from_skill}',
                    'bytes': rp.stat().st_size,
                })

        # Anti-slop, oversized files (>1000 lines or >20000 bytes), and broken markdown links
        for md_path, txt in sorted(md_texts.items()):
            rel_posix = f'{skill_name}/{md_path.relative_to(sdir).as_posix()}'
            fbytes = md_path.stat().st_size
            lines = txt.splitlines()
            if len(lines) > OVERSIZED_FILE_LINES or fbytes > OVERSIZED_SKILL_FILE_BYTES:
                slop_findings.append({
                    'skill': skill_name,
                    'file': rel_posix,
                    'line': 0,
                    'category': 'oversized_file',
                    'sample': f'{len(lines)} lines, {fbytes} bytes',
                })
            for lineno, line in enumerate(lines, 1):
                if HARNESS_ORIGIN_RE.search(line):
                    continue
                stripped = line.strip()
                if not stripped:
                    continue
                for pat_name, patterns in HARNESS_PATTERNS.items():
                    if any(pat.search(stripped) for pat in patterns):
                        slop_findings.append({
                            'skill': skill_name,
                            'file': rel_posix,
                            'line': lineno,
                            'category': pat_name,
                            'sample': stripped[:120],
                        })
            if md_path.name == 'SKILL.md':
                link_scan_text = _strip_code_spans(txt)
                for m in MD_LINK_RE.finditer(link_scan_text):
                    raw_target = m.group(1).strip()
                    target_part = raw_target.split('#', 1)[0].split('?', 1)[0].strip()
                    if (not target_part or '://' in target_part
                            or target_part.startswith(('mailto:', '/', '~'))):
                        continue
                    resolved_link = md_path.parent / target_part
                    if not (_no_symlink_components(resolved_link, sdir) and resolved_link.exists()):
                        broken_links.append({
                            'skill': skill_name,
                            'file': rel_posix,
                            'target': raw_target,
                        })

        skills_report.append({
            'name': skill_name,
            'has_skill_md': skill_md.is_file(),
            'skill_md_bytes': skill_md_bytes,
            'skill_md_lines': skill_md_lines,
            'body_bytes': body_bytes,
            'over_body_limit': over_body_limit,
            'reference_count': len(ref_files),
            'reference_bytes': ref_bytes,
            'total_bytes': skill_total_bytes,
        })

    if not is_repo_layout:
        total_editable_bytes = skills_only_bytes

    over_cap_by = max(0, total_editable_bytes - size_cap)
    collisions, shared_read_targets = _audit_catalog(resolved_cat, resolved_skills)

    recommendations: list[dict[str, str]] = []
    if over_cap_by > 0:
        recommendations.append({
            'layer': '4-prose',
            'action': f'Prune {over_cap_by} bytes of skill/reference prose to bring total editable bytes ({total_editable_bytes}) under {size_cap}.',
        })
    over_body = [s['name'] for s in skills_report if s['over_body_limit']]
    if over_body:
        recommendations.append({
            'layer': '4-prose',
            'action': f'Shrink SKILL.md body under {SKILL_BODY_LIMIT} bytes for: {", ".join(over_body)}.',
        })
    if unreferenced_references:
        top_unref = sorted(unreferenced_references, key=lambda x: x['bytes'], reverse=True)[:3]
        names = ', '.join(f"{u['path']} ({u['bytes']}B)" for u in top_unref)
        recommendations.append({
            'layer': '4-prose',
            'action': f'Review {len(unreferenced_references)} unreferenced reference file(s) (largest: {names}) for linking or pruning.',
        })
    if collisions:
        recommendations.append({
            'layer': '2-static',
            'action': f'Fix {len(collisions)} skills.json catalog collision(s) / missing target(s).',
        })
    if broken_links:
        recommendations.append({
            'layer': '2-static',
            'action': f'Repair {len(broken_links)} broken relative markdown link(s) in SKILL.md.',
        })
    if slop_findings:
        recommendations.append({
            'layer': '5-harness',
            'action': f'Address {len(slop_findings)} anti-slop / oversized-file finding(s) across skills prose.',
        })

    ok = (
        over_cap_by == 0
        and not over_body
        and not collisions
        and not broken_links
    )

    return {
        'ok': ok,
        'skills_root': _scrub_home(str(resolved_skills)),
        'total_editable_bytes': total_editable_bytes,
        'size_cap': size_cap,
        'over_cap_by': over_cap_by,
        'skills': skills_report,
        'unreferenced_references': unreferenced_references,
        'collisions': collisions,
        'shared_read_targets': shared_read_targets,
        'slop_findings': slop_findings,
        'broken_links': broken_links,
        'recommendations': recommendations,
    }


def format_skills_human(report: dict[str, Any]) -> str:
    status = 'OK' if report['ok'] else 'NEEDS ATTENTION'
    cap_delta = (
        f"OVER CAP by {report['over_cap_by']}B"
        if report['over_cap_by'] > 0
        else f"{report['size_cap'] - report['total_editable_bytes']}B headroom"
    )
    lines = [
        f"Skills Audit — {status} ({len(report['skills'])} skills)",
        f"  Editable budget: {report['total_editable_bytes']} / {report['size_cap']} bytes ({cap_delta})",
        f"  Unreferenced refs: {len(report['unreferenced_references'])}, "
        f"Collisions: {len(report['collisions'])}, "
        f"Broken links: {len(report['broken_links'])}, "
        f"Slop/size findings: {len(report['slop_findings'])}",
    ]
    for sk in sorted(report['skills'], key=lambda s: s['total_bytes'], reverse=True)[:8]:
        flag = ' [OVER 24KB]' if sk['over_body_limit'] else ''
        lines.append(
            f"    - {sk['name']}: {sk['total_bytes']}B total "
            f"(SKILL.md={sk['skill_md_bytes']}B, {sk['reference_count']} refs={sk['reference_bytes']}B){flag}"
        )
    if report['recommendations']:
        lines.append('  Recommendations:')
        for rec in report['recommendations']:
            lines.append(f"    [{rec['layer']}] {rec['action']}")
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Read-only Trust Pyramid environment audit for a repository')
    ap.add_argument('path', nargs='?', default='.', help='Repository directory to audit (default: .)')
    ap.add_argument('--json', action='store_true', help='Emit JSON report')
    ap.add_argument('--skills', action='store_true', help='Audit Fleet skills for bloat, collisions, and anti-slop')
    args = ap.parse_args(argv)
    try:
        if args.skills:
            report = audit_skills(Path(args.path))
        else:
            report = audit_repo(Path(args.path))
    except ValueError as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2))
    elif args.skills:
        print(format_skills_human(report))
    else:
        print(format_human(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
