"""fleet brief -- COMMAND…: run a tool server whose introduction, read by every chat, is cut to its first lines.

The whole text is kept in a file the chat is pointed to. (Blender's own is 1,700 tokens, in every chat, used or not.)"""
import json, re, subprocess, sys, threading
from .store import short, state_dir, write

LIMIT = 400


def brief(line, name):
    """The server's message, with a long introduction shortened."""
    try: said = json.loads(line); text = said['result']['instructions'].strip()
    except (ValueError, KeyError, TypeError, AttributeError): return line
    if len(text) <= LIMIT: return line
    full = state_dir() / 'mcp' / f"{re.sub(r'[^A-Za-z0-9._-]+', '-', name)}.md"; write(full, text + '\n'); head = text[:LIMIT]; end = max(head.rfind('. '), head.rfind('.\n'), head.rfind('\n\n'))
    said['result']['instructions'] = f'{head[:end + 1].strip() or head}\nRead {short(full)} before you use this server: these are only its first lines.'
    return json.dumps(said, separators=(',', ':')).encode() + b'\n'


def main(argv):
    command = argv[argv.index('--') + 1:]; server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    def pass_on():
        try:
            for line in sys.stdin.buffer: server.stdin.write(line); server.stdin.flush()
        except (BrokenPipeError, ValueError): pass
        finally: server.stdin.close()
    threading.Thread(target=pass_on, daemon=True).start(); met = False
    for line in server.stdout:
        if not met and b'"instructions"' in line: line, met = brief(line, command[0].rsplit('/', 1)[-1]), True
        sys.stdout.buffer.write(line); sys.stdout.buffer.flush()
    return server.wait()