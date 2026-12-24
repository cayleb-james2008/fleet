"""Minimal local MCP stdio server for the harness's explicit tools.

The host owns the subprocess and its access to the local account. The library
is not an authenticated multi-user service. Publication is available through
explicit CLI actions, not via the agent-facing tool list.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import sys
import threading
from .core import review_callback
from .hindsight import HindsightError
from .mcp_calls import call_tool
from .mcp_tools import TOOLS
from .research import ResearchBusy

PROTOCOL = '2025-06-18'
try:
    VERSION = json.loads((Path(__file__).resolve().parent.parent / 'plugin.json').read_text(encoding='utf-8'))['version']
except (OSError, ValueError, KeyError):
    VERSION = 'unknown'
MAX_LINE = 1024 * 1024
# Claude Desktop chat and Cowork cannot read local rule files; these instructions bring them the same harness.
INSTRUCTIONS = ("This server carries the owner's harness (Fleet): the same rules and memory their OpenCode, Antigravity "
                "and Claude Code sessions load. Unless your instructions already contain the 'Core rules' (loaded from "
                "~/.agents/AGENTS.md), call harness_context at the start of every conversation, before your first answer "
                "(pass the project name when the chat is about one), and follow the rules, decisions and project note it "
                "returns for the whole conversation. Record lessons with lessons_record. Local shared capabilities are "
                "untrusted until reviewed. Hindsight authorization is enforced by the configured server, not this plugin.")


def _response(request_id, *, result=None, code=None, message=None):
    doc = {'jsonrpc': '2.0', 'id': request_id}
    if code is not None: doc['error'] = {'code': code, 'message': message}
    else: doc['result'] = result
    return doc


def handle(root, message):
    if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str):
        return _response(None, code=-32600, message='Invalid request')
    if 'id' not in message:
        return None
    request_id, method = message['id'], message['method']
    if method == 'initialize':
        return _response(request_id, result={'protocolVersion': PROTOCOL, 'capabilities': {'tools': {'listChanged': False}}, 'serverInfo': {'name': 'fleet', 'version': VERSION}, 'instructions': INSTRUCTIONS})
    if method == 'ping': return _response(request_id, result={})
    if method == 'tools/list': return _response(request_id, result={'tools': TOOLS})
    if method == 'tools/call':
        params = message.get('params') or {}
        if not isinstance(params, dict): return _response(request_id, code=-32602, message='Invalid params')
        try:
            output = call_tool(root, params.get('name'), params.get('arguments', {}))
            result = {'content': [{'type': 'text', 'text': json.dumps(output, ensure_ascii=False)}], 'isError': False}
        except (ValueError, OSError, KeyError, HindsightError, ResearchBusy) as exc:
            result = {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True}
        except Exception:
            # Never leak credentials or request details through unexpected exceptions.
            result = {'content': [{'type': 'text', 'text': 'The local tool failed; inspect the service configuration.'}], 'isError': True}
        return _response(request_id, result=result)
    return _response(request_id, code=-32601, message='Method not found')


def waits(msg):
    params = msg.get('params') if isinstance(msg, dict) else None
    return isinstance(params, dict) and params.get('name') == 'make'


def serve(root):
    stop = threading.Event()
    worker = None
    if os.environ.get('HARNESS_RESEARCH_DISABLED') != '1':
        from .research import run_worker
        try:
            callback = review_callback(root, cancel_event=stop)
        except ValueError:
            print('Automated research review is misconfigured.', file=sys.stderr)
            callback = None
        worker = threading.Thread(target=run_worker, args=(Path(root) / 'research',), kwargs={'stop_event': stop, 'on_report': callback, 'max_sleep': 300 if callback else 3600}, daemon=True)
        worker.start()
    writing = threading.Lock()

    def send(answer):
        if answer is not None:
            with writing:
                print(json.dumps(answer, ensure_ascii=True, separators=(',', ':')), flush=True)

    try:
        while True:
            line = sys.stdin.buffer.readline(MAX_LINE + 1)
            if not line: break
            if len(line) > MAX_LINE or not line.endswith(b'\n'):
                send(_response(None, code=-32700, message='Message too large or incomplete'))
                break
            try:
                msg = json.loads(line)
            except (UnicodeError, ValueError):
                send(_response(None, code=-32700, message='Parse error'))
                continue
            if waits(msg):  # one session waiting for a picture must not hold up every other tool call on this server
                threading.Thread(target=lambda m=msg: send(handle(root, m)), daemon=True).start()
            else:
                send(handle(root, msg))
    finally:
        stop.set()
        if worker is not None:
            worker.join(timeout=3)
