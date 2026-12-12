#!/usr/bin/env python3
"""One short, ranked list of lessons that every session and every worker brief reads.

  fleet lessons                       list, repeats first
  fleet lessons add "When X, do Y."   a new lesson (the same words again count as a repeat)
  fleet lessons again N               the mistake behind lesson N happened again
  fleet lessons promote N "file: exact check" [--level architecture|static|verification|hook]
                                      ask for structure or code to enforce lesson N
  fleet lessons drop N                code enforces it now, or it stopped being true
"""
import datetime
import hashlib
import os
import re
import sys
from pathlib import Path

try:
    import fcntl
except ImportError:  # shortcut: no lock on Windows, add msvcrt locking if two sessions ever clash there
    fcntl = None

CAP, LONGEST, PROMOTE_AT = 12, 240, 3
PYRAMID_LEVELS = ('architecture', 'static', 'verification', 'hook')
HEADER = f'# Top lessons\n\nAt most {CAP}, repeats first. Change it with `fleet lessons`.\n\n'
LINE = re.compile(r'- (?:\[(\d+)x, (\d{4}-\d\d-\d\d)\] )?(.+)')


def state_file(variable, name):
    return Path(os.environ.get(variable) or Path.home() / '.local/share/unified-agent-harness' / name)


def ranked(rows):
    return sorted(rows, key=lambda row: (row[0], row[1]), reverse=True)


def read(file, today):
    text = file.read_text(encoding='utf-8') if file.exists() else ''
    found = (LINE.fullmatch(line.strip()) for line in text.splitlines())
    return ranked([int(m[1] or 1), m[2] or today, m[3]] for m in found if m)


def write(file, rows):
    file = Path(file).resolve()  # a symlinked list (the vault's lessons.md) stays linked
    part = file.with_name(file.name + '.part')
    part.write_text(HEADER + ''.join(f'- [{n}x, {day}] {text}\n' for n, day, text in ranked(rows)), encoding='utf-8')
    part.replace(file)


def pick(rows, number):
    if not number.isdigit() or not 1 <= int(number) <= len(rows):
        raise SystemExit(f'No lesson {number}. Run `fleet lessons` for the numbers.')
    return rows[int(number) - 1]


def add(rows, words, today):
    text = ' '.join(words.split())
    if not 1 <= len(text) <= LONGEST:
        raise SystemExit(f'A lesson is one line of 1 to {LONGEST} characters.')
    row = next((r for r in rows if r[2].lower() == text.lower()), None)
    if row:
        row[0], row[1] = row[0] + 1, today
        return rows, row
    row = [1, today, text]
    return [row] + rows[:CAP - 1], row  # the new one always gets in; the lowest, oldest one leaves


def _sanitize_note(text):
    return re.sub(r'/(?:home|Users)/[A-Za-z0-9_.-]+', '~', text)


def _write_evolve_note(file, row):
    if row[0] < 2:
        return
    lessons_dir = Path(os.environ.get('HARNESS_LESSONS_DIR') or file.parent / 'lessons')
    lessons_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(row[2].lower().encode('utf-8')).hexdigest()[:10]
    note = lessons_dir / f'auto-repeated-{digest}.md'
    body = (
        f'# Repeated lesson ({row[0]}x, {row[1]})\n\n'
        f'{_sanitize_note(row[2])}\n'
    )
    note.write_text(body, encoding='utf-8')


def _mirror_hindsight(text):
    if os.environ.get('HARNESS_NO_HINDSIGHT') == '1' or os.environ.get('HARNESS_LESSONS'):
        return
    try:
        plugin_root = Path(__file__).resolve().parent.parent
        if str(plugin_root) not in sys.path:
            sys.path.insert(0, str(plugin_root))
        from harness_runtime.core import hindsight_client
        key = os.environ.get('HINDSIGHT_API_KEY') or None
        hindsight_client('default', timeout=1.5).retain(
            _sanitize_note(text),
            context='fleet-lesson',
            api_key=key,
        )
    except Exception:
        pass


def list_rows(lessons_path=None):
    file = Path(lessons_path) if lessons_path else state_file('HARNESS_LESSONS', 'top-lessons.md')
    today = datetime.date.today().isoformat()
    rows = read(file, today)
    return [
        {
            'rank': idx,
            'count': row[0],
            'date': row[1],
            'text': row[2],
            'promote_ready': row[0] >= PROMOTE_AT,
        }
        for idx, row in enumerate(rows, 1)
    ]


def record_lesson(words, lessons_path=None):
    file = Path(lessons_path) if lessons_path else state_file('HARNESS_LESSONS', 'top-lessons.md')
    today = datetime.date.today().isoformat()
    file.parent.mkdir(parents=True, exist_ok=True)
    with open(f'{file}.lock', 'w') as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        rows = read(file, today)
        rows, row = add(rows, words, today)
        write(file, rows)
        _write_evolve_note(file, row)
        _mirror_hindsight(row[2])
        number = ranked(rows).index(row) + 1
    return {
        'rank': number,
        'count': row[0],
        'date': row[1],
        'text': row[2],
        'promote_ready': row[0] >= PROMOTE_AT,
    }


def _parse_promote(rest):
    level = 'static'
    pos = []
    i = 0
    end_opts = False
    while i < len(rest):
        tok = rest[i]
        if not end_opts and tok == '--':
            end_opts = True
            i += 1
            continue
        if not end_opts and tok == '--level':
            if i + 1 >= len(rest):
                return None, None
            cand = rest[i + 1].strip().lower()
            if cand not in PYRAMID_LEVELS:
                return None, None
            level = cand
            i += 2
        elif not end_opts and tok.startswith('--level='):
            cand = tok.split('=', 1)[1].strip().lower()
            if cand not in PYRAMID_LEVELS:
                return None, None
            level = cand
            i += 1
        elif not end_opts and tok.startswith('-'):
            return None, None
        else:
            pos.append(tok)
            i += 1
    if len(pos) != 2 or not pos[1].strip():
        return None, None
    return pos, level


def main(argv):
    command, rest = (argv[0], argv[1:]) if argv else ('list', [])
    promote_args, promote_level = (None, None)
    if command == 'promote':
        promote_args, promote_level = _parse_promote(rest)
        if promote_args is None:
            print(f'Usage: fleet lessons promote N "file: exact check" [--level {"|".join(PYRAMID_LEVELS)}]', file=sys.stderr)
            return 2
    elif (command, len(rest)) not in {('list', 0), ('add', 1), ('again', 1), ('drop', 1)}:
        print(__doc__)
        return 2
    file, today = state_file('HARNESS_LESSONS', 'top-lessons.md'), datetime.date.today().isoformat()
    file.parent.mkdir(parents=True, exist_ok=True)
    with open(f'{file}.lock', 'w') as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        rows = read(file, today)
        if command == 'list':
            print('\n'.join(f'{i}. [{n}x, {day}] {text}' for i, (n, day, text) in enumerate(rows, 1)) or 'No lessons yet.')
            return 0
        if command == 'promote':
            row = pick(rows, promote_args[0])
            proposals = state_file('HARNESS_PROPOSALS', 'proposals.md')
            proposals.parent.mkdir(parents=True, exist_ok=True)
            with proposals.open('a', encoding='utf-8') as out:  # append, so a linked proposals file is kept
                out.write(f'\n## Hard check for a repeated mistake ({today})\n\n'
                          f'- pyramid level: {promote_level} (prefer architecture > static > verification > hook > prose)\n'
                          f'- target and exact change: {" ".join(promote_args[1].split())}\n'
                          f'- supporting lesson: "{row[2]}" (seen {row[0]} times)\n'
                          '- planted-violation proof: confirm the new check fails on a real past violation before trusting it\n'
                          '- weed old examples: clean up existing workaround copies so agents stop imitating them\n'
                          '- cuts to pay for itself: drop the lesson line and any duplicate prose once enforced\n')
            print(f'Proposed in {proposals} (level={promote_level}). Applies only with owner yes; then `fleet lessons drop {promote_args[0]}`.')
            return 0
        if command == 'drop':
            rows.remove(pick(rows, rest[0]))
            write(file, rows)
            return 0
        if command == 'again':
            row = pick(rows, rest[0])
            row[0], row[1] = row[0] + 1, today
        else:
            rows, row = add(rows, rest[0], today)
        write(file, rows)
        _write_evolve_note(file, row)
        _mirror_hindsight(row[2])
        number = ranked(rows).index(row) + 1
        print(f'{number}. [{row[0]}x] {row[2]}')
        if row[0] >= PROMOTE_AT:
            print(f'Seen {row[0]} times. Have code enforce it: fleet lessons promote {number} "file: exact check"')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
