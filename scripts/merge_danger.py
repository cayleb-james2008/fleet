"""How risky a diff is to merge: one-way or two-way door, blast radius and review depth, from the text alone."""
from __future__ import annotations

from pathlib import Path
import re
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from authority_check import GATE_RE, TAG_RE  # noqa: E402

DIFF_FILE_RE = re.compile(r'^(?:\+\+\+\s+b/|diff --git a/\S+\s+b/)(.+)$')
ONE_WAY_FILES = (
    'CORE.md',
    'rules/owner.md',
    'scripts/guard.py',
    'scripts/guard_probes.py',
    'scripts/authority_check.py',
    'scripts/evolve.py',
    'scripts/evolve_agents.py',
    'scripts/evolve_evidence.py',
    'scripts/evolve_gate.py',
    'scripts/evolve_ship.py',
    'scripts/ratchet.py',
    'scripts/install.py',
    'scripts/install_apps.py',
    'scripts/install_bundle.py',
    'scripts/install_freebuff.py',
    'scripts/install_journal.py',
    'scripts/install_names.py',
    'scripts/install_opencode.py',
    'harness_runtime/mcp_server.py',
    'harness_runtime/mcp_calls.py',
    'harness_runtime/mcp_tools.py',
)
ONE_WAY_CONTENT_RE = re.compile(
    r'(?:\.env\b|secret|token|cookie|credential|password|wallet|schema|publish|rm\s+-rf|force[- ]?push|Hard lines)',
    re.I,
)
LARGE_CORE_FILES = ('CORE.md', 'harness.py', 'harness_runtime/', 'scripts/evolve.py', 'scripts/ratchet.py', 'scripts/guard.py', 'scripts/install',
                    'scripts/evolve_agents.py', 'scripts/evolve_evidence.py', 'scripts/evolve_gate.py', 'scripts/evolve_ship.py', 'scripts/guard_probes.py')


def _parse_diff(diff_text: str) -> dict[str, Any]:
    files: list[str] = []
    added: list[tuple[str, str]] = []
    removed: list[tuple[str, str]] = []
    current = ''
    in_hard_lines = False
    hard_line_edits: list[str] = []

    for line in diff_text.splitlines():
        m = DIFF_FILE_RE.match(line)
        if m:
            cand = m.group(1).strip()
            if cand != '/dev/null' and cand not in files:
                files.append(cand)
            current = cand
            in_hard_lines = False
            continue
        if line.startswith(('--- ', '+++ ', '@@ ')):
            if '## Hard lines' in line:
                in_hard_lines = True
            continue
        if current.endswith('CORE.md') and line.strip().startswith('## '):
            in_hard_lines = line.strip().startswith('## Hard lines')
        if line.startswith('+'):
            body = line[1:]
            added.append((current, body))
            if in_hard_lines and body.strip():
                hard_line_edits.append(body)
        elif line.startswith('-'):
            body = line[1:]
            removed.append((current, body))
            if in_hard_lines and body.strip():
                hard_line_edits.append(body)

    return {
        'files': files,
        'added': added,
        'removed': removed,
        'hard_line_edits': hard_line_edits,
    }


def classify_merge_danger(diff_text: str) -> dict[str, Any]:
    """Classify diff into door_type (1-way vs 2-way), blast_radius (small|medium|large), and review_depth."""
    parsed = _parse_diff(diff_text)
    files = parsed['files']
    changed_count = len(parsed['added']) + len(parsed['removed'])
    added_text = '\n'.join(body for _, body in parsed['added'])
    removed_text = '\n'.join(body for _, body in parsed['removed'])
    reasons: list[str] = []

    one_way = False
    for path in files:
        if path in ONE_WAY_FILES or path.startswith('.github/'):
            one_way = True
            reasons.append(f'touches critical file {path}')
    if ONE_WAY_CONTENT_RE.search(added_text) or (parsed['hard_line_edits']):
        one_way = True
        reasons.append('touches security/schema/secret/hard-line surface')
    if any(GATE_RE.search(line) and not TAG_RE.search(line) for _, line in parsed['removed']):
        one_way = True
        reasons.append('removes or alters a gate/refusal line')

    door_type = '1-way' if one_way else '2-way'

    touches_large_core = any(
        path == prefix or (prefix.endswith('/') and path.startswith(prefix))
        for path in files
        for prefix in LARGE_CORE_FILES
    )
    if len(files) >= 4 or changed_count >= 120 or touches_large_core:
        blast_radius = 'large'
    elif len(files) >= 2 or changed_count >= 30 or any(
        path.startswith(('scripts/', 'skills/', 'agents/')) for path in files
    ):
        blast_radius = 'medium'
    else:
        blast_radius = 'small'

    if door_type == '1-way' or blast_radius == 'large':
        review_depth = 'adversarial'
    elif blast_radius == 'medium':
        review_depth = 'standard'
    else:
        review_depth = 'fast'

    return {
        'door_type': door_type,
        'blast_radius': blast_radius,
        'review_depth': review_depth,
        'files': files,
        'changed_lines': changed_count,
        'reasons': reasons,
    }
