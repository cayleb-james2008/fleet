"""`fleet make`: the same jobs as the agent tool, from a terminal."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import webbrowser
from pathlib import Path

from . import api, entries, measured, resident
from .colab import Colab, ColabError, clean
from .store import LIVE

HELP = '''\
make something:
  fleet make picture "a clay fox, studio light" --out art/
  fleet make picture "the character in picture 1, in the style of picture 2" --in fox.png --in style.png --out art/ --name fox
  fleet make video "the fox jumps" --in fox.png --out clips/ --set seconds=5
  fleet make voice "Welcome back." --out voice/
  fleet make text --in prompts.jsonl --out answers/

look after it:
  fleet make                 what is in line, what is running, and every option
  fleet make wait JOB        keep waiting for a job handed in earlier
  fleet make numbers         measured startup, time and compute units per type
  fleet make stop            shut down every machine this tool started
  fleet make local [start|stop|status]   the LLM that stays on, on this computer
  fleet make signin [--drive]            the owner's one-time Google sign-in
'''


def parser():
    p = argparse.ArgumentParser(prog='fleet make', description='Make pictures, video, music, sound, voice, 3D models or LLM answers on Google Colab.',
                                epilog=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('what', nargs='?', help=f'{" | ".join(entries.KINDS)}, or wait | numbers | stop | local | signin')
    p.add_argument('prompt', nargs='?', default='', help='What it should be (for voice: the words to say)')
    p.add_argument('--in', dest='inputs', action='append', default=[], metavar='FILE', help='Input file; repeat for more')
    p.add_argument('--out', help='Folder for the results')
    p.add_argument('--name', help='File name for the result, without the ending')
    p.add_argument('--set', dest='sets', action='append', default=[], metavar='OPTION=VALUE', help='Change one of the model\'s options')
    p.add_argument('--model', help='Use another model than the default for this type')
    p.add_argument('--no-wait', action='store_true', help='Hand the job in and return its id')
    p.add_argument('--drive', action='store_true', help='With signin: also allow the owner\'s Google Drive')
    p.add_argument('--units', type=float, help='With numbers: compute units a month buys')
    return p


def show(doc):
    print(json.dumps(doc, indent=2, ensure_ascii=False))


def main(root, argv):
    if argv[:1] == ['run-line']:
        from .line import Line
        Line(root, argv[1]).run()
        return 0
    a = parser().parse_args(argv)
    if a.what in (None, 'status'):
        show(api.overview(root))
    elif a.what == 'stop':
        show(api.stop(root))
    elif a.what == 'numbers':
        show(measured.numbers(root, a.units))
    elif a.what == 'local':
        show(resident.act(root, a.prompt or 'status'))
    elif a.what == 'signin':
        return sign_in(root, a.drive)
    else:
        return follow(root, a)
    return 0


def follow(root, a):
    if a.what == 'wait':
        job = api.wait(root, a.prompt, 0)
    else:
        if not a.out:
            raise ValueError('--out is needed: the folder to save results in')
        bad = [s for s in a.sets if '=' not in s]
        if bad:
            raise ValueError(f'--set needs OPTION=VALUE, not {bad[0]!r}')
        job = api.submit(root, a.what, a.prompt, a.inputs, a.out, dict(s.split('=', 1) for s in a.sets), a.model, a.name)
    if not a.no_wait:
        while job['state'] in LIVE:
            job = api.wait(root, job['id'], 60, on_note=lambda note: print(f'[{job["id"]}] {note}', file=sys.stderr, flush=True))
    show(api.report(job))
    return 1 if job['state'] == 'failed' else 0


def sign_in(root, drive):
    """The owner's part, in their own terminal. Google's command keeps the sign-in in the system keyring; Fleet never sees it."""
    colab = Colab(Path(root) / 'make')
    while not signed_in(colab):
        input('Press Enter to open Google\'s sign-in page in your browser. ')
        wrong = ask_google(colab)
        if wrong:
            print(f'\nThat did not work ({wrong}). A code only lives a few minutes, so take a fresh one.\n')
    print('\nGoogle Colab: signed in.', flush=True)
    if drive:
        name = 'fleet-drive-check'
        print('\nNow Google Drive, where models could be kept closer to Colab. This starts a small machine for a minute.', flush=True)
        try:
            colab.new(name, None)
            if subprocess.run(colab.argv('drivemount', '-s', name), env=colab.env()).returncode:
                print('Google Drive is not connected. Everything works without it.')
        except ColabError as exc:
            print(f'{exc}\nIf you have never used Colab: open https://colab.research.google.com once, accept its terms, and run this again.', file=sys.stderr)
        finally:
            colab.stop(name)
    pages = {e['accept']: e['title'] for e in entries.load(root)['models'].values() if e.get('accept')}
    for page, title in pages.items():
        if input(f'\n{title} may be used once you agree to its license at {page}\nPress Enter to open that page, or type s if you already did. ').strip() != 's':
            webbrowser.open(page)
    print('\nAll set. You can close this window.')
    return 0


def signed_in(colab):
    try:
        colab.usage()
    except ColabError as exc:
        if exc.kind != 'signin':
            raise ValueError(exc) from None
        return False
    return True


def ask_google(colab):
    """One round of Google's own sign-in: open its page, let the owner paste the code it shows. Returns what went wrong, or nothing."""
    last = 'no answer'
    child = subprocess.Popen(colab.argv('usage'), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=colab.env())
    for line in child.stderr:
        last = clean(line)[-200:] or last
        link = re.search(r'https://accounts\.google\.com/\S+', line)
        if link:
            webbrowser.open(link.group(0))
            print('\nApprove it there, copy the code it shows, paste it here and press Enter.\n\n'
                  f'If no page opened, use this link:\n{link.group(0)}\n\nCode: ', end='', flush=True)
    return last if child.wait() else ''
