#!/usr/bin/env python3
"""Run an MCP server and shorten the instructions it puts into every session.

A server's instructions are read by every session and every helper, used or not (Blender's: 1,700 tokens each time).
Everything passes through untouched except that one text: when it is over the limit, the whole of it is saved to a file
and the session gets the beginning and the file's path.

  mcp_brief.py [--limit 400] -- blender-mcp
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
            target.close()  # the server ends when its input does
        except OSError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--limit', type=int, default=400)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        parser.error('name the server to run, after --')
    server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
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