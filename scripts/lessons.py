#!/usr/bin/env python3
"""One short, ranked list of lessons that every session and every worker brief reads.

  fleet lessons                       list, repeats first
  fleet lessons add "When X, do Y."   a new lesson (the same words again count as a repeat)
  fleet lessons again N               the mistake behind lesson N happened again
  fleet lessons promote N "file: exact check"   ask for code to enforce lesson N
  fleet lessons drop N                code enforces it now, or it stopped being true
"""
import datetime
import os
import re
import sys
from pathlib import Path

try:
    import fcntl
except ImportError:  # shortcut: no lock on Windows, add msvcrt locking if two sessions ever clash there
    fcntl = None

CAP, LONGEST, PROMOTE_AT = 12, 240, 3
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


def main(argv):
    command, rest = (argv[0], argv[1:]) if argv else ('list', [])
    if (command, len(rest)) not in {('list', 0), ('add', 1), ('again', 1), ('drop', 1), ('promote', 2)}:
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
            row = pick(rows, rest[0])
            proposals = state_file('HARNESS_PROPOSALS', 'proposals.md')
            proposals.parent.mkdir(parents=True, exist_ok=True)
            with proposals.open('a', encoding='utf-8') as out:  # append, so a linked proposals file is kept
                out.write(f'\n## Hard check for a repeated mistake ({today})\n\n'
                          f'- target and exact change: {" ".join(rest[1].split())}\n'
                          f'- supporting lesson: "{row[2]}" (seen {row[0]} times)\n'
                          '- cuts to pay for itself: the lesson line, dropped once the check is in place\n')
            print(f'Proposed in {proposals}. It applies only with the owner\'s yes; then `fleet lessons drop {rest[0]}`.')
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
        number = ranked(rows).index(row) + 1
        print(f'{number}. [{row[0]}x] {row[2]}')
        if row[0] >= PROMOTE_AT:
            print(f'Seen {row[0]} times. Have code enforce it: fleet lessons promote {number} "file: exact check"')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
