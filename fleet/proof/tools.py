"""The hands of a Claude run: an MCP server that works inside the room, while Claude itself stays outside with its sign-in."""
import base64, json, os, subprocess, sys
from pathlib import Path

PICTURES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif'}
text = {'type': 'string'}
TOOLS = [
    {'name': 'bash', 'description': 'Run a shell command on this computer and get its output. Start what should keep running with & and send its output to a file.', 'inputSchema': {'type': 'object', 'properties': {'command': text, 'seconds': {'type': 'integer', 'description': 'time limit, 120 when left out, 600 at most'}}, 'required': ['command']}},
    {'name': 'read', 'description': 'Read a text file (2000 lines a time) or look at a picture.', 'inputSchema': {'type': 'object', 'properties': {'path': text, 'from_line': {'type': 'integer'}}, 'required': ['path']}},
    {'name': 'write', 'description': 'Write a whole file.', 'inputSchema': {'type': 'object', 'properties': {'path': text, 'content': text}, 'required': ['path', 'content']}},
    {'name': 'edit', 'description': 'Replace a piece of text that stands in the file exactly once.', 'inputSchema': {'type': 'object', 'properties': {'path': text, 'old': text, 'new': text}, 'required': ['path', 'old', 'new']}}]


def bash(command, seconds=120):
    p = subprocess.Popen(['bash', '-c', command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try: out, _ = p.communicate(timeout=min(int(seconds), 600)); end = f'\n[exit {p.returncode}]' if p.returncode else ''
    except subprocess.TimeoutExpired: os.killpg(p.pid, 9); out, _ = p.communicate(); end = f'\n[stopped after {seconds} s]'
    out = out.decode(errors='replace'); return (out if len(out) < 30000 else out[:15000] + f'\n[… {len(out) - 30000} characters left out …]\n' + out[-15000:]) + end


def read(path, from_line=1):
    f = Path(path).expanduser()
    if f.suffix.lower() in PICTURES: return [{'type': 'image', 'data': base64.b64encode(f.read_bytes()).decode(), 'mimeType': PICTURES[f.suffix.lower()]}]
    if f.is_dir(): return '\n'.join(sorted(p.name + '/' * p.is_dir() for p in f.iterdir()))
    lines = f.read_text(errors='replace').splitlines(); at = max(from_line, 1) - 1; more = len(lines) - at - 2000
    return '\n'.join(f'{at + i + 1}\t{x[:2000]}' for i, x in enumerate(lines[at:at + 2000])) + (f'\n[{more} more lines]' if more > 0 else '')


def write(path, content): f = Path(path).expanduser(); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(content); return 'written'


def edit(path, old, new):
    f = Path(path).expanduser(); t = f.read_text(); n = t.count(old)
    if n != 1: raise ValueError(f'that text stands there {n} times, not once')
    f.write_text(t.replace(old, new)); return 'changed'


def answer(m):
    if m['method'] == 'initialize': return {'protocolVersion': m['params'].get('protocolVersion', '2025-06-18'), 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'room', 'version': '1'}}
    if m['method'] == 'tools/list': return {'tools': TOOLS}
    if m['method'] != 'tools/call': return {}
    try: got = {'bash': bash, 'read': read, 'write': write, 'edit': edit}[m['params']['name']](**m['params'].get('arguments', {}))
    except Exception as e: return {'content': [{'type': 'text', 'text': f'{type(e).__name__}: {e}'}], 'isError': True}
    return {'content': got if isinstance(got, list) else [{'type': 'text', 'text': got or '(no output)'}]}


if __name__ == '__main__':
    for line in sys.stdin:
        m = json.loads(line)
        if 'id' in m: print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': answer(m)}), flush=True)