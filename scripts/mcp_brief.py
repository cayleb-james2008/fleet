#!/usr/bin/env python3
"""Run an MCP server, shortening its instructions and optionally collapsing tools/list via Code-Mode.

A server's instructions are read by every session and every helper, used or not (Blender's: 1,700 tokens each time).
With --codemode, heavy MCP servers (30-80+ tools) also collapse behind `tools_search` (SQLite FTS5) and `tools_run`
(declarative JSON pipeline with pick/limit projection), cutting tool-schema tokens by ~90%+.

  mcp_brief.py [--limit 400] [--codemode] -- blender-mcp
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

DATA = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'unified-agent-harness' / 'mcp'
_CM_LIST_ID = '__mcp_brief_codemode_list__'


def shorten(text: str, name: str, limit: int, folder: Path = DATA) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    folder.mkdir(parents=True, exist_ok=True)
    full = folder / f'{re.sub(r"[^A-Za-z0-9._-]+", "-", name)}.md'
    full.write_text(text + '\n', encoding='utf-8')
    head = text[:limit]
    end = max(head.rfind('. '), head.rfind('.\n'), head.rfind('\n\n'))
    return f'{head[:end + 1].strip() if end > 0 else head}\nRead {full} before you use this server: these are only its first lines.'


def rewrite(line: bytes, name: str, limit: int) -> tuple[bytes, bool]:
    """The line to send on, and whether it was the server's introduction."""
    try:
        message = json.loads(line)
        text = message['result']['instructions']
    except (ValueError, KeyError, TypeError):
        return line, False
    if isinstance(text, str):
        message['result']['instructions'] = shorten(text, name, limit)
    return json.dumps(message, separators=(',', ':')).encode() + b'\n', True


def feed(source, target) -> None:
    try:
        for line in source:
            target.write(line)
            target.flush()
    except (BrokenPipeError, ValueError):
        pass
    finally:
        try:
            target.close()
        except OSError:
            pass


def _emit(payload: dict) -> None:
    sys.stdout.buffer.write(json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode('utf-8') + b'\n')
    sys.stdout.buffer.flush()


def _emit_tool_result(ask_id, body: dict) -> None:
    res: dict = {'content': [{'type': 'text', 'text': json.dumps(body, ensure_ascii=False)}]}
    if 'error' in body:
        res['isError'] = True
    _emit({'jsonrpc': '2.0', 'id': ask_id, 'result': res})


def _rpc_roundtrip(server: subprocess.Popen, request: dict, name: str, limit: int, introduced: list[bool]) -> dict | None:
    assert server.stdin is not None and server.stdout is not None
    server.stdin.write(json.dumps(request, separators=(',', ':'), ensure_ascii=False).encode('utf-8') + b'\n')
    server.stdin.flush()
    want_id = request.get('id')
    for raw in server.stdout:
        if not introduced[0]:
            raw, introduced[0] = rewrite(raw, name, limit)
        try:
            msg = json.loads(raw)
        except ValueError:
            sys.stdout.buffer.write(raw)
            sys.stdout.buffer.flush()
            continue
        if isinstance(msg, dict) and want_id is not None and msg.get('id') == want_id:
            return msg
        sys.stdout.buffer.write(raw)
        sys.stdout.buffer.flush()
    return None


def _run_codemode(server: subprocess.Popen, name: str, limit: int) -> int:
    plugin_root = Path(__file__).resolve().parent.parent
    if str(plugin_root) not in sys.path:
        sys.path.insert(0, str(plugin_root))
    from harness_runtime.codemode import CODEMODE_TOOLS, CodeModeGateway  # noqa: E402

    gateway = CodeModeGateway()
    indexed = False
    introduced = [False]
    call_seq = 0

    def ensure_indexed() -> bool:
        nonlocal indexed
        if indexed:
            return True
        reply = _rpc_roundtrip(server, {'jsonrpc': '2.0', 'id': _CM_LIST_ID, 'method': 'tools/list', 'params': {}},
                               name, limit, introduced)
        if not isinstance(reply, dict) or 'error' in reply or not isinstance(reply.get('result'), dict):
            return False
        tools = reply['result'].get('tools')
        if not isinstance(tools, list):
            return False
        gateway.index(tools)
        indexed = True
        return True

    def invoke_upstream(tool_name: str, tool_args: dict) -> dict:
        nonlocal call_seq
        call_seq += 1
        req = {
            'jsonrpc': '2.0',
            'id': f'__mcp_brief_cm_{call_seq}__',
            'method': 'tools/call',
            'params': {'name': tool_name, 'arguments': tool_args},
        }
        reply = _rpc_roundtrip(server, req, name, limit, introduced)
        if not isinstance(reply, dict):
            return {'error': 'Upstream MCP server closed connection.'}
        if 'error' in reply:
            return {'error': reply['error']}
        result = reply.get('result')
        return result if isinstance(result, dict) else {'error': 'Upstream returned non-object result.'}

    assert server.stdin is not None and server.stdout is not None
    try:
        for raw_line in sys.stdin.buffer:
            try:
                ask = json.loads(raw_line)
            except ValueError:
                server.stdin.write(raw_line)
                server.stdin.flush()
                continue
            if not isinstance(ask, dict):
                server.stdin.write(raw_line)
                server.stdin.flush()
                continue
            method = ask.get('method')
            ask_id = ask.get('id')
            if ask_id is None:
                server.stdin.write(raw_line)
                server.stdin.flush()
                continue
            if method == 'tools/list':
                if not ensure_indexed():
                    _emit({'jsonrpc': '2.0', 'id': ask_id, 'error': {'code': -32603, 'message': 'Upstream tools/list failed'}})
                else:
                    _emit({'jsonrpc': '2.0', 'id': ask_id, 'result': {'tools': CODEMODE_TOOLS}})
                continue
            if method == 'tools/call':
                params = ask.get('params')
                if not isinstance(params, dict):
                    _emit_tool_result(ask_id, {'error': 'tools/call params must be an object'})
                    continue
                tname = params.get('name')
                targs = params.get('arguments')
                if tname in ('tools_search', 'tools_run'):
                    if not isinstance(targs, dict):
                        _emit_tool_result(ask_id, {'error': 'arguments must be an object'})
                        continue
                    if not ensure_indexed():
                        _emit_tool_result(ask_id, {'error': 'Upstream tools/list failed'})
                        continue
                    body = gateway.search(targs.get('query'), targs.get('limit')) if tname == 'tools_search' else gateway.run(targs, invoke_upstream)
                    _emit_tool_result(ask_id, body)
                    continue
            reply = _rpc_roundtrip(server, ask, name, limit, introduced)
            if reply is not None:
                _emit(reply)
    except (BrokenPipeError, KeyboardInterrupt):
        server.terminate()
    finally:
        try:
            server.stdin.close()
        except OSError:
            pass
    return server.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--limit', type=int, default=400)
    parser.add_argument('--codemode', action='store_true', help='Collapse upstream tools/list behind FTS5 tools_search + declarative tools_run')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        parser.error('name the server to run, after --')
    server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    if args.codemode:
        return _run_codemode(server, Path(command[0]).name, args.limit)
    threading.Thread(target=feed, args=(sys.stdin.buffer, server.stdin), daemon=True).start()
    introduced = False
    try:
        for line in server.stdout:
            if not introduced:
                line, introduced = rewrite(line, Path(command[0]).name, args.limit)
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
    except (BrokenPipeError, KeyboardInterrupt):
        server.terminate()
    return server.wait()


if __name__ == '__main__':
    sys.exit(main())
