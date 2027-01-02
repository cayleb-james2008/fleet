"""The reversible part of the installer: every change is backed up and journalled, and restore replays it."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def exists(path):
    return path.exists() or path.is_symlink()


def remove(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def copy_aside(path, destination):
    """Copy a file, link or folder without following links."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir() and not path.is_symlink():
        shutil.copytree(path, destination, symlinks=True)
    else:
        shutil.copy2(path, destination, follow_symlinks=False)


class Journal:
    def __init__(self, directory, dry_run):
        self.directory = directory
        self.dry_run = dry_run
        self.entries = []
        self.failures = []
        if not dry_run:
            if (directory / 'manifest.json').exists():
                raise SystemExit(f'{directory} already holds a manifest; choose a new --backup-dir')
            (directory / 'files').mkdir(parents=True, exist_ok=True)
            os.chmod(directory, 0o700)

    def say(self, text):
        print(('would ' if self.dry_run else '') + text)

    def fail(self, why):
        self.failures.append(why)
        print('  FAILED ' + why, file=sys.stderr)

    def record(self, entry):
        self.entries.append(entry)
        (self.directory / 'manifest.json').write_text(json.dumps(self.entries, indent=2) + '\n', encoding='utf-8')

    def slot(self, path):
        return self.directory / 'files' / f'{len(self.entries):03d}-{path.name}'

    def replace(self, path, *, text=None, link=None):
        """Put a file or a symlink at path, keeping what was there."""
        if link is not None and path.is_symlink() and os.readlink(path) == str(link):
            return
        if text is not None and path.is_file() and not path.is_symlink():
            try:
                if path.read_bytes() == text.encode('utf-8'):
                    return
            except OSError:
                pass
        self.say(f'link {path} -> {link}' if link is not None else f'write {path}')
        if self.dry_run:
            return
        saved = None
        if exists(path):
            saved = self.slot(path)
            copy_aside(path, saved)
        self.record({'op': 'replace', 'path': str(path), 'saved': str(saved) if saved else None})
        path.parent.mkdir(parents=True, exist_ok=True)
        if exists(path):
            remove(path)
        if link is not None:
            path.symlink_to(link)
        else:
            path.write_text(text, encoding='utf-8')

    def stage_dir(self, path, build_fn):
        """Stage a directory at path while journaling its previous state for --restore."""
        self.say(f'stage {path}')
        if self.dry_run:
            return
        saved = None
        if exists(path):
            saved = self.slot(path)
            copy_aside(path, saved)
        self.record({'op': 'replace', 'path': str(path), 'saved': str(saved) if saved else None})
        path.parent.mkdir(parents=True, exist_ok=True)
        if exists(path):
            remove(path)
        build_fn(path)

    def retire(self, path):
        """Move an old copy into the backup."""
        if not exists(path):
            return
        self.say(f'retire {path}')
        if self.dry_run:
            return
        saved = self.slot(path)
        self.record({'op': 'move', 'path': str(path), 'saved': str(saved)})
        shutil.move(str(path), str(saved))

    def append(self, path, block):
        current = path.read_bytes().decode('utf-8', errors='replace') if path.exists() else ''
        if block.strip() in current:
            return
        self.say(f'append to {path}: {" ".join(block.split())}')
        if self.dry_run:
            return
        if path.exists():
            copy_aside(path, self.slot(path))
        self.record({'op': 'append', 'path': str(path), 'block': block})
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(block)

    def run(self, command, undo=None):
        self.say('run ' + ' '.join(command))
        if self.dry_run:
            return
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            self.failures.append(f'{" ".join(command)}: timed out')
            print('  FAILED ' + self.failures[-1], file=sys.stderr)
            return
        output = (done.stdout + done.stderr).strip()
        if done.returncode == 0:
            if undo:
                self.record({'op': 'run', 'undo': undo})
        elif 'already' not in output.lower():
            self.failures.append(f'{" ".join(command)}: exit {done.returncode}: {output[-400:]}')
            print('  FAILED ' + self.failures[-1], file=sys.stderr)


def restore(directory, dry_run):
    manifest = directory / 'manifest.json'
    entries = json.loads(manifest.read_text(encoding='utf-8'))
    failures = []
    for index, entry in reversed(list(enumerate(entries))):
        op = entry['op']
        if op == 'run':
            print(('would ' if dry_run else '') + 'run ' + ' '.join(entry['undo']))
            if not dry_run:
                try:
                    done = subprocess.run(entry['undo'], capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
                except subprocess.TimeoutExpired:
                    failures.append(' '.join(entry['undo']) + ': timed out')
                else:
                    if done.returncode != 0:
                        failures.append(' '.join(entry['undo']))
            continue
        path = Path(entry['path'])
        print(('would ' if dry_run else '') + f'restore {path}')
        if dry_run:
            continue
        if op == 'append':
            if path.exists():
                path.write_text(path.read_text(encoding='utf-8', errors='replace').replace(entry['block'], '', 1), encoding='utf-8')
        elif op == 'move':
            if exists(path):
                failures.append(f'{path} exists again; the old copy stays at {entry["saved"]}')
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(entry['saved'], str(path))
        elif op == 'replace':
            if exists(path):
                if not path.is_symlink():
                    copy_aside(path, directory / 'before-restore' / f'{index:03d}-{path.name}')
                remove(path)
            if entry['saved']:
                copy_aside(Path(entry['saved']), path)
    if not dry_run:
        manifest.rename(directory / 'manifest.restored.json')
    for failure in failures:
        print('FAILED ' + failure, file=sys.stderr)
    return 1 if failures else 0
