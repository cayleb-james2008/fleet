"""Bring a model's files to this machine: from Hugging Face or a web address, or from the owner's Google Drive when that measured faster."""
from __future__ import annotations

import os
import shutil
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from worker import again

DRIVE = Path('/content/drive/MyDrive/fleet-make')


def wanted(config, listing=None):
    """[(repo, revision, path in repo, path under models/)] from {"repo@revision": ["file", "file => folder/name", "*", "* => folder"]}.

    A * is the whole repo, kept in its own shape. A repo can also be a web address that the file names are added to."""
    rows = []
    for source, files in (config.get('weights') or {}).items():
        repo, _, revision = source.partition('@')
        for name in files:
            path, _, target = (part.strip() for part in name.partition('=>'))
            if path == '*':
                rows += [(repo, revision or None, one, f'{target}/{one}' if target else one) for one in (listing or listed)(repo, revision or None)]
            else:
                rows.append((repo, revision or None, path, target or path.removeprefix('split_files/')))
    return rows


def listed(repo, revision):
    from huggingface_hub import HfApi
    skip = ('.gitattributes', '.png', '.jpg', '.gif', '.mp4', '.md')
    return [name for name in HfApi(token=False).list_repo_files(repo, revision=revision) if not name.endswith(skip)]


def fetch(worker, models):
    """Download everything that is missing, a few files at once. Returns the gigabytes moved."""
    models.mkdir(parents=True, exist_ok=True)
    rows = wanted(worker.config)
    if worker.config.get('on_colab'):
        make_room(models, {row[3] for row in rows})
    rows = [row for row in rows if not (models / row[3]).is_file()]
    if not rows:
        return 0
    worker.say(f'Loading the model files ({len(rows)}).')
    take = from_drive if worker.config.get('weights_from') == 'drive' else from_source
    begun = time.time()
    with ThreadPoolExecutor(4) as pool:
        sizes = list(pool.map(lambda row: again(lambda: take(models, *row)), rows))
    total = sum(sizes) / 1e9
    worker.emit('note', text=f'Model files are here: {total:.0f} GB in {time.time() - begun:.0f} seconds.')
    return round(total, 1)


def make_room(models, keep):
    """A machine that ran another model still holds its files, and the disk does not hold two big ones."""
    for path in models.rglob('*'):
        if path.is_file() and path.stat().st_size > 1e6 and path.relative_to(models).as_posix() not in keep:
            path.unlink()


def from_source(models, repo, revision, path, target):
    room = models.parent / 'arriving' / repo.replace('/', '--')
    if repo.startswith('https://'):
        got = room / path
        got.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f'{repo}/{path}', timeout=60) as source, open(got, 'wb') as sink:
            shutil.copyfileobj(source, sink, 16 * 1024 * 1024)
            if sink.tell() != int(source.headers.get('Content-Length') or sink.tell()):
                raise RuntimeError(f'{path} arrived incomplete')
    else:
        os.environ.setdefault('HF_XET_HIGH_PERFORMANCE', '1')
        os.environ.setdefault('HF_HUB_DISABLE_PROGRESS_BARS', '1')
        from huggingface_hub import hf_hub_download
        got = Path(hf_hub_download(repo, path, revision=revision, local_dir=room, token=False))  # looking for one asks Colab, which only answers a browser
    final = models / target
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(got, final)
    return final.stat().st_size


def from_drive(models, repo, revision, path, target):
    """Straight copies in big blocks; the first time a file is not in Drive yet, it comes from Hugging Face and is saved there."""
    kept, final = DRIVE / repo.removeprefix('https://') / path, models / target
    if not kept.is_file():
        size = from_source(models, repo, revision, path, target)
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(final, kept.with_suffix('.part'))
        kept.with_suffix('.part').rename(kept)
        return size
    final.parent.mkdir(parents=True, exist_ok=True)
    with open(kept, 'rb') as source, open(final, 'wb') as sink:
        shutil.copyfileobj(source, sink, 64 * 1024 * 1024)
    return final.stat().st_size
