#!/usr/bin/env python3
"""Fleet: your agents know your rules, find your project, check their work before "done", and learn from your corrections.

  fleet setup [--dry-run] [--restore DIR]   put Fleet in every agent app on this computer (backed up, reversible)
  fleet status                              is it live in each app
  fleet look PAGE [--size WxH] [--phone]    pictures of a page the way the user sees it, and what is broken on it
  fleet case "a few of their words"         a correction becomes a test (then: fleet case check NAME)
  fleet learn --topic T "one line"          file what was found out where the next session is handed it
  fleet prove [--parts]                     the plain model against this harness, and against it minus each part
  fleet ref add URL --words "…" --meaning "…"  save a link the user sent, with their words and what they want from it
  fleet context "a request"                 what a chat would be told for it
  fleet make KIND "…" --out DIR             a picture, clip, song, sound, voice or 3D model on your own Google Colab"""
import importlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves this folder off the path
COMMANDS = {'setup': 'install.setup', 'status': 'install.status', 'look': 'look', 'case': 'case', 'learn': 'learn', 'prove': 'proof.run', 'ref': 'refs', 'context': 'context', 'make': 'make', 'brief': 'brief'}


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        print(__doc__); return 0 if not argv or argv[0] in ('-h', '--help', 'help') else 2
    try: return importlib.import_module('fleet.' + COMMANDS[argv[0]]).main(argv[1:]) or 0
    except (ValueError, OSError) as e: print(f'fleet {argv[0]}: {e}', file=sys.stderr); return 1
    except KeyboardInterrupt: return 130


if __name__ == '__main__': raise SystemExit(main(sys.argv[1:]))