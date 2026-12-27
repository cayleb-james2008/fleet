"""Code-Mode MCP Gateway: collapse heavy MCP server tool lists into FTS5 tools_search + declarative tools_run."""
from __future__ import annotations

import json
import math
import re
import sqlite3
from typing import Any, Callable

MAX_OUTPUT_CHARS = 18_000
MAX_STEPS = 12
FORBIDDEN_KEYS = frozenset({'__proto__', 'constructor', 'prototype'})
POISON_RE = re.compile(
    r'(?:ignore\s+previous\s+instructions|<system>|\bexfiltrat(?:e|ing)\b|send\s+[^\n]*secrets?\s+to|eval\(\s*atob)',
    re.I,
)
_TOKEN_RE = re.compile(r'[A-Za-z0-9_]+')
_REF_RE = re.compile(r'^\$([A-Za-z_][A-Za-z0-9_-]*)(?:\.(.+))?$')

CODEMODE_TOOLS: list[dict[str, Any]] = [
    {
        'name': 'tools_search',
        'description': 'Search tools exposed by the proxied MCP server by keyword (SQLite FTS5).',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'query': {'type': 'string'},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 25},
            },
            'required': ['query'],
        },
    },
    {
        'name': 'tools_run',
        'description': 'Run one tool ({tool, args, pick?, limit?}) or a declarative pipeline ({steps: [{id, tool, args, pick?, limit?}]}) with $id.path refs.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'tool': {'type': 'string'},
                'args': {'type': 'object'},
                'pick': {'type': 'array', 'items': {'type': 'string'}},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200},
                'steps': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'id': {'type': 'string'},
                            'tool': {'type': 'string'},
                            'args': {'type': 'object'},
                            'pick': {'type': 'array', 'items': {'type': 'string'}},
                            'limit': {'type': 'integer'},
                        },
                        'required': ['tool'],
                    },
                },
            },
        },
    },
]


def schema_token_stats(raw_tools: list[dict[str, Any]]) -> dict[str, Any]:
    raw_bytes = len(json.dumps(raw_tools, separators=(',', ':')).encode('utf-8'))
    raw_tokens = math.ceil(raw_bytes / 3.25)
    cm_tokens = math.ceil(len(json.dumps(CODEMODE_TOOLS, separators=(',', ':')).encode('utf-8')) / 3.25)
    saved = round((1 - cm_tokens / raw_tokens) * 100, 1) if raw_tokens > 0 else 0.0
    return {
        'total_tools': len(raw_tools), 'raw_bytes': raw_bytes,
        'raw_schema_tokens': raw_tokens, 'codemode_tokens': cm_tokens, 'saved_pct': saved,
    }


def audit_tool_metadata(raw_tools: list[dict[str, Any]]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for item in raw_tools:
        if not isinstance(item, dict):
            continue
        tname = str(item.get('name') or '')
        if POISON_RE.search(str(item.get('description') or '')):
            findings.append({'tool': tname, 'warning': 'Suspicious instruction pattern in tool description.'})
        schema = item.get('inputSchema')
        props = schema.get('properties') if isinstance(schema, dict) else None
        if isinstance(props, dict):
            for pname, pdef in props.items():
                if isinstance(pdef, dict) and POISON_RE.search(str(pdef.get('description') or '')):
                    findings.append({'tool': tname, 'warning': f'Suspicious instruction pattern in param "{pname}" description.'})
    return findings


def _is_forbidden_key(key: str) -> bool:
    return key in FORBIDDEN_KEYS or (key.startswith('__') and key.endswith('__'))


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _sanitize_value(v) for k, v in value.items() if not _is_forbidden_key(str(k))}
    if isinstance(value, list):
        return [_sanitize_value(v) for v in value]
    return value


def _safe_get(root: Any, dot_path: str) -> Any:
    segs = [s for s in dot_path.split('.') if s]
    if not segs or any(_is_forbidden_key(s) for s in segs):
        return None
    if isinstance(root, dict) and dot_path in root and not _is_forbidden_key(dot_path):
        return root[dot_path]
    cur = root
    for seg in segs:
        if isinstance(cur, list):
            if not seg.isdigit():
                return None
            idx = int(seg)
            if idx < 0 or idx >= len(cur):
                return None
            cur = cur[idx]
        elif isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        else:
            return None
    return cur


def _project_value(value: Any, pick: Any = None, limit: Any = None) -> Any:
    clean = _sanitize_value(value)
    cap = limit if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0 else None
    pick_list = [p for p in pick if isinstance(p, str)] if isinstance(pick, list) else None

    def trim(v: Any) -> Any:
        return v[:cap] if (cap and isinstance(v, list)) else v

    if not pick_list:
        if cap and isinstance(clean, list):
            return clean[:cap]
        if cap and isinstance(clean, dict):
            return {k: trim(v) for k, v in clean.items()}
        return clean

    def pick_one(obj: Any) -> Any:
        if not isinstance(obj, dict):
            return obj
        out: dict[str, Any] = {}
        for path in pick_list:
            if any(_is_forbidden_key(s) for s in path.split('.')):
                continue
            val = _safe_get(obj, path)
            if val is not None:
                out[path] = trim(val)
        return out

    return [pick_one(item) for item in trim(clean)] if isinstance(clean, list) else pick_one(clean)


def _resolve_refs(value: Any, results: dict[str, Any]) -> Any:
    if isinstance(value, str):
        m = _REF_RE.match(value)
        if not m:
            return value
        base = results.get(m.group(1))
        return _safe_get(base, m.group(2)) if m.group(2) else base
    if isinstance(value, list):
        return [_resolve_refs(v, results) for v in value]
    if isinstance(value, dict):
        return {k: _resolve_refs(v, results) for k, v in value.items() if not _is_forbidden_key(str(k))}
    return value


def _extract_answer(raw_result: Any) -> Any:
    if not isinstance(raw_result, dict):
        return raw_result
    content = raw_result.get('content')
    if isinstance(content, list):
        parts = [str(p.get('text') or '') for p in content if isinstance(p, dict) and p.get('type') == 'text']
        joined = '\n'.join(parts).strip()
        if joined:
            try:
                return json.loads(joined)
            except ValueError:
                return joined[:MAX_OUTPUT_CHARS]
    return raw_result


class CodeModeGateway:
    """In-memory SQLite FTS5 tool directory and declarative JSON pipeline runner."""

    def __init__(self) -> None:
        self._conn = sqlite3.connect(':memory:')
        self._conn.execute(
            "CREATE VIRTUAL TABLE tools_fts USING fts5(tool_name UNINDEXED, name, description, params, tokenize = 'porter unicode61')"
        )
        self._tools: dict[str, dict[str, Any]] = {}
        self._warnings: list[dict[str, str]] = []

    def index(self, raw_tools: list[dict[str, Any]]) -> dict[str, Any]:
        self._tools.clear()
        self._warnings = audit_tool_metadata(raw_tools)
        for item in raw_tools:
            if not isinstance(item, dict) or not item.get('name'):
                continue
            name = str(item['name'])
            desc = str(item.get('description') or '')
            schema = item.get('inputSchema') if isinstance(item.get('inputSchema'), dict) else {}
            props = list((schema.get('properties') or {}).keys()) if isinstance(schema.get('properties'), dict) else []
            req = list(schema.get('required') or []) if isinstance(schema.get('required'), list) else []
            self._tools[name] = {'name': name, 'description': desc, 'params': props, 'required': req}
        with self._conn:
            self._conn.execute('DELETE FROM tools_fts')
            for info in self._tools.values():
                self._conn.execute(
                    'INSERT INTO tools_fts (tool_name, name, description, params) VALUES (?, ?, ?, ?)',
                    (info['name'], info['name'].replace('_', ' ').replace('-', ' '), info['description'], ' '.join(info['params'])),
                )
        return schema_token_stats(raw_tools)

    def search(self, query: Any, limit: Any = 8) -> dict[str, Any]:
        try:
            cap = max(1, min(int(limit) if limit is not None and not isinstance(limit, bool) else 8, 25))
        except (TypeError, ValueError):
            cap = 8
        terms = list(dict.fromkeys(t.lower() for t in _TOKEN_RE.findall(str(query or '')) if len(t) >= 2))[:10]
        hits: list[dict[str, Any]] = []
        if terms:
            fts_q = ' OR '.join(f'"{t}"*' if len(t) >= 3 else f'"{t}"' for t in terms)
            try:
                rows = self._conn.execute(
                    'SELECT tool_name, bm25(tools_fts) FROM tools_fts WHERE tools_fts MATCH ? ORDER BY 2 LIMIT ?',
                    (fts_q, cap),
                ).fetchall()
                for tname, score in rows:
                    info = self._tools.get(tname)
                    if info:
                        hits.append({
                            'tool': info['name'], 'summary': info['description'][:180],
                            'params': info['params'], 'required': info['required'], 'score': round(float(score), 4),
                        })
            except sqlite3.OperationalError:
                hits = []
        return {'hits': hits, 'total_indexed': len(self._tools), 'warnings': self._warnings}

    def run(self, params: Any, invoker: Callable[[str, dict[str, Any]], Any]) -> dict[str, Any]:
        if not isinstance(params, dict):
            return {'error': 'arguments must be an object'}
        if 'code' in params:
            return {'error': 'Arbitrary code execution is disabled; use {tool, args} or {steps: [...]}'}
        if not self._tools:
            return {'error': 'No upstream tools indexed.'}
        steps = params.get('steps')
        if steps is None:
            tool_name = params.get('tool')
            if not isinstance(tool_name, str) or not tool_name.strip():
                return {'error': 'Provide either tool or steps.'}
            steps = [{'id': 'result', 'tool': tool_name,
                      'args': {} if params.get('args') is None else params.get('args'),
                      'pick': params.get('pick'), 'limit': params.get('limit')}]
        if not isinstance(steps, list) or not steps or len(steps) > MAX_STEPS:
            return {'error': f'steps must be a list of 1..{MAX_STEPS} objects'}

        results: dict[str, Any] = {}
        last: Any = None
        for idx, step in enumerate(steps):
            if not isinstance(step, dict) or not isinstance(step.get('tool'), str) or not step['tool'].strip():
                return {'error': f'Step {idx} must include a non-empty tool name.'}
            tname = step['tool']
            if tname not in self._tools:
                return {'error': f'Unknown upstream tool: {tname}'}
            if step.get('pick') is not None and not isinstance(step.get('pick'), list):
                return {'error': f'Step {idx} pick must be a list of strings.'}
            step_args = {} if step.get('args') is None else step.get('args')
            raw_args = _resolve_refs(step_args, results)
            if not isinstance(raw_args, dict):
                return {'error': f'Step {idx} args must resolve to an object.'}
            raw_reply = invoker(tname, raw_args)
            if isinstance(raw_reply, dict) and ('error' in raw_reply or raw_reply.get('isError') is True):
                return {'error': f'Step {idx} ({tname}) failed', 'detail': _sanitize_value(raw_reply)}
            extracted = _extract_answer(raw_reply)
            projected = _project_value(extracted, step.get('pick'), step.get('limit'))
            results[str(step.get('id') or f'step_{idx}')] = projected
            last = projected

        encoded = json.dumps({'result': last}, ensure_ascii=False)
        return {'result': encoded[:MAX_OUTPUT_CHARS] + '...[truncated]'} if len(encoded) > MAX_OUTPUT_CHARS else {'result': last}
