"""The skill catalog, `<vault>/skills.json`: reading it and checking it. See skill_router.py."""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness_runtime.core import vault_root  # noqa: E402


def load_catalog() -> dict:
    return json.loads((vault_root() / 'skills.json').read_text(encoding='utf-8'))


def skill_path(catalog: dict, ref: str) -> Path:
    root, _, rest = ref.partition(':')
    override = os.environ.get('FLEET_SKILLS_DIR')
    if root == 'fleet' and override:
        return Path(override).expanduser() / rest / 'SKILL.md'
    return Path(catalog['roots'][root]).expanduser() / rest / 'SKILL.md'


def check(catalog: dict) -> list[str]:
    """Catalog problems: a missing skill file or source target, a bad pattern, or the same thing entered twice."""
    problems = []
    for kind in ('categories', 'sources'):
        ids = Counter(str(x.get('id')) for x in catalog.get(kind) or [] if isinstance(x, dict))
        problems += [f'two {kind} with the id {name}' for name, count in ids.items() if count > 1]
    folders: dict[str, list[str]] = {}
    for source in catalog.get('sources') or []:
        if isinstance(source, dict) and str(source.get('to') or '').strip():
            folder = os.path.realpath(os.path.expanduser(source['to'].strip()))
            folders.setdefault(folder, []).append(str(source.get('id') or '?'))
    problems += [f"sources {', '.join(ids)} write to the same folder {folder}"
                 for folder, ids in folders.items() if len(ids) > 1]
    for category in catalog['categories']:
        for ref in category['read']:
            if ref.partition(':')[0] not in catalog['roots']:
                problems.append(f"{category['id']}: unknown root in {ref}")
                continue
            path = skill_path(catalog, ref)
            if not path.is_file():
                problems.append(f"{category['id']}: no {path}")
        for pattern in category.get('when', []) + category.get('not', []) + category.get('scope_when', []):
            try:
                re.compile(pattern)
            except re.error as exc:
                problems.append(f"{category['id']}: bad pattern {pattern!r}: {exc}")
    for source in catalog.get('sources') or []:
        if not isinstance(source, dict):
            continue
        sid = str(source.get('id') or '?')
        raw_to = str(source.get('to') or '').strip()
        if not raw_to:
            problems.append(f"source {sid}: missing 'to' path")
            continue
        target = Path(raw_to).expanduser()
        if not target.is_dir():
            problems.append(f"source {sid}: no {target}")
    return problems
