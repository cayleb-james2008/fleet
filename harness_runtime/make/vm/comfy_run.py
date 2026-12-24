#!/usr/bin/env python3
"""Run a saved ComfyUI workflow on a ComfyUI server on this machine and collect every file it makes.

  python3 comfy_run.py graph.api.json --set IN1_IMAGE=start.png --set PROMPT="goblin idle, breathing" --set SEED=7 -o out/

The workflow is ComfyUI's API-format export (Workflow > Export (API)) with placeholders written as string values:
"{{PROMPT}}", "{{SEED}}", "{{WIDTH}}" (any NAME works). A value that is exactly "{{NAME}}" keeps the type of what fills it, so
numbers stay numbers. A value for a NAME ending in _IMAGE, _VIDEO or _AUDIO is a local file: it is uploaded first and the
placeholder becomes its name on the server. Pictures, video, sound and 3D files all come back; previews do not.
Standard library only. The same file serves Open-Ro (scripts/comfy_run.py) and Fleet (fleet make).
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

FILES = ('_IMAGE', '_VIDEO', '_AUDIO')


def _req(url: str, data: bytes | None = None, headers: dict | None = None, timeout: float = 120):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers or {}), timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise SystemExit(f'ComfyUI refused the workflow: {exc.read().decode(errors="replace")[:1500]}') from None


def upload(server: str, path: Path) -> str:
    boundary = uuid.uuid4().hex
    ctype = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
    name = f'{uuid.uuid4().hex[:8]}{path.suffix}'  # ComfyUI caches a node by its inputs: a new file must never reuse an old name
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: {ctype}\r\n\r\n').encode() + \
        path.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
    out = json.loads(_req(f'{server}/api/upload/image', body, {'Content-Type': f'multipart/form-data; boundary={boundary}'}))
    return f'{out["subfolder"]}/{out["name"]}' if out.get('subfolder') else out['name']


def fill(node, values: dict):
    if isinstance(node, dict):
        return {k: fill(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [fill(v, values) for v in node]
    if isinstance(node, str) and '{{' in node:
        for name, val in values.items():
            if node == '{{' + name + '}}':
                return val
        for name, val in values.items():
            node = node.replace('{{' + name + '}}', str(val))
        if '{{' in node and '}}' in node.split('{{', 1)[1] and node.split('{{', 1)[1].split('}}')[0].isupper():
            raise SystemExit(f'placeholder left unfilled: {node[:200]}')
    return node


def prune(workflow: dict, values: dict) -> dict:
    """Leave out file loaders nobody gave a file for, so one workflow serves one picture or four. A node they feed goes with them when
    that was its first wire (what it works on) or its only one; otherwise it just loses the wire."""
    graph = {key: {**node, 'inputs': dict(node.get('inputs', {}))} for key, node in workflow.items()}
    gone = {key for key, node in graph.items() for v in node['inputs'].values()
            if isinstance(v, str) and v.startswith('{{') and v[2:-2].endswith(FILES) and v[2:-2] not in values}
    while gone:
        for key in gone:
            del graph[key]
        starved = set()
        for key, node in graph.items():
            wires = [name for name, v in node['inputs'].items() if isinstance(v, list) and v]
            cut = [name for name in wires if node['inputs'][name][0] in gone]
            for name in cut:
                del node['inputs'][name]
            if cut and (cut[0] == wires[0] or len(cut) == len(wires)):
                starved.add(key)
        gone = starved
    return graph


def _typed(v: str):
    for kind in (int, float):
        try:
            return kind(v)
        except ValueError:
            pass
    return v


def made(outputs: dict):
    """Every file a finished run saved, in node order: pictures, video, sound and 3D all arrive as lists of {filename, subfolder, type}."""
    for _, output in sorted(outputs.items()):
        for group in output.values():
            for item in group if isinstance(group, list) else []:
                if isinstance(item, dict) and item.get('filename') and item.get('type', 'output') == 'output':
                    yield item


def run(server: str, workflow: dict, values: dict, out: Path, timeout: float = 3600, poll: float = 0.5) -> dict:
    workflow = prune(workflow, values)
    values = {k: upload(server, Path(v)) if k.endswith(FILES) else v for k, v in values.items()}
    res = json.loads(_req(f'{server}/api/prompt', json.dumps({'prompt': fill(workflow, values), 'client_id': uuid.uuid4().hex}).encode(),
                          {'Content-Type': 'application/json'}))
    if res.get('node_errors'):
        raise SystemExit(f'ComfyUI refused the workflow: {json.dumps(res["node_errors"])[:1500]}')
    pid, start = res['prompt_id'], time.time()
    while True:
        entry = json.loads(_req(f'{server}/api/history/{pid}')).get(pid)
        if entry:
            status = entry.get('status', {})
            if status.get('status_str') == 'error':
                said = [m[1] for m in status.get('messages', []) if m[0] == 'execution_error']
                why = f'{said[0].get("node_type")}: {said[0].get("exception_message")}' if said else json.dumps(status)[:800]
                raise SystemExit(f'ComfyUI run failed: {why[:1200]}')
            if status.get('completed', True):
                break
        if time.time() - start > timeout:
            raise SystemExit('ComfyUI run timed out')
        time.sleep(poll)
    out.mkdir(parents=True, exist_ok=True)
    saved = []
    for item in made(entry.get('outputs', {})):
        query = urllib.parse.urlencode({'filename': item['filename'], 'subfolder': item.get('subfolder', ''), 'type': 'output'})
        dest = out / f'{len(saved):05d}_{Path(item["filename"]).name}'
        dest.write_bytes(_req(f'{server}/api/view?{query}', timeout=600))
        saved.append(dest.name)
    return {'promptId': pid, 'seconds': round(time.time() - start, 1), 'files': saved}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('workflow')
    ap.add_argument('--set', action='append', default=[], metavar='NAME=VALUE')
    ap.add_argument('-o', '--out', required=True)
    ap.add_argument('--server', default='http://127.0.0.1:8188')
    ap.add_argument('--timeout', type=float, default=3600)
    a = ap.parse_args(argv)
    values = {k: v if k.endswith(FILES) else _typed(v) for k, v in (s.split('=', 1) for s in a.set)}
    print(json.dumps(run(a.server.rstrip('/'), json.loads(Path(a.workflow).read_text(encoding='utf-8')), values, Path(a.out), a.timeout)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
