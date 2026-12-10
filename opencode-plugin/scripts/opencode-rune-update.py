#!/usr/bin/env python3
"""Check, download, SHA-256 verify, install, and cleanly restart OpenCode (Rune) AppImage on Linux.

Zero external dependencies (Python 3 stdlib only). Never uses shell interpolation.

Subcommands:
  check   [--json] [--current VER]
  install [--json-progress] [--current VER] [--force]
  restart --wait-pid PID
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_FEED = 'https://api.github.com/repos/anomalyco/opencode-rune/releases?per_page=10'
ALLOWED_HOSTS = {'github.com', 'api.github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com'}
VER_RE = re.compile(r'OpenCode-Rune-([0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?)-linux-(?:x64|arm64)\.AppImage$')
DEV_RE = re.compile(r'^(\d+)\.(\d+)\.(\d+)(?:-dev-(\d+))?')


def detect_arch() -> str:
    override = os.environ.get('OPENCODE_UPDATE_ARCH', '').strip()
    if override in ('linux-x64', 'linux-arm64'):
        return override
    mach = platform.machine().lower()
    if mach in ('aarch64', 'arm64'):
        return 'linux-arm64'
    return 'linux-x64'


def paths_for_home(arch: str) -> dict[str, Path]:
    home = Path.home()
    apps_dir = home / 'Applications' / 'opencode'
    return {
        'home': home,
        'apps_dir': apps_dir,
        'symlink': apps_dir / f'OpenCode-Rune-{arch}.AppImage',
        'desktop': home / '.local' / 'share' / 'applications' / 'opencode.desktop',
        'launcher': home / '.local' / 'bin' / 'opencode-desktop',
        'archive': home / 'Work' / '_archive' / 'opencode-previous',
    }


def parse_version_key(ver: str) -> tuple[int, int, int, int, int]:
    cleaned = (ver or '').strip().lstrip('v')
    m = DEV_RE.match(cleaned)
    if not m:
        return (0, 0, 0, 0, 0)
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if m.group(4) is not None:
        return (major, minor, patch, 0, int(m.group(4)))
    return (major, minor, patch, 1, 0)


def detect_current_version(p: dict[str, Path], explicit: str = '') -> str:
    if explicit and explicit.strip():
        return explicit.strip().lstrip('v')
    link = p['symlink']
    if link.is_symlink():
        target_name = Path(os.readlink(link)).name
        m = VER_RE.match(target_name)
        if m:
            return m.group(1)
    if p['desktop'].is_file():
        for ln in p['desktop'].read_text(encoding='utf-8', errors='replace').splitlines():
            if ln.startswith('X-AppImage-Version='):
                val = ln.split('=', 1)[1].strip().lstrip('v')
                if val:
                    return val
    if p['apps_dir'].is_dir():
        found = []
        for item in p['apps_dir'].iterdir():
            m = VER_RE.match(item.name)
            if m and item.is_file() and not item.is_symlink():
                found.append(m.group(1))
        if found:
            found.sort(key=parse_version_key, reverse=True)
            return found[0]
    return ''


def _validate_download_url(url: str, custom_feed: bool) -> None:
    parsed = urllib.parse.urlparse(url)
    if custom_feed and parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost'):
        return
    if parsed.scheme != 'https' or (parsed.hostname or '').lower() not in ALLOWED_HOSTS:
        raise ValueError(f'Refusing untrusted download URL host: {parsed.hostname}')


def fetch_latest_release(arch: str) -> dict:
    feed_url = os.environ.get('OPENCODE_UPDATE_FEED_URL', '').strip() or DEFAULT_FEED
    custom_feed = bool(os.environ.get('OPENCODE_UPDATE_FEED_URL', '').strip())
    req = urllib.request.Request(
        feed_url,
        headers={
            'User-Agent': 'opencode-rune-updater/1.0',
            'Accept': 'application/vnd.github+json',
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read(2 * 1024 * 1024)
    releases = json.loads(raw.decode('utf-8'))
    if not isinstance(releases, list):
        raise ValueError('Unexpected release feed payload (expected list)')

    suffix = f'-{arch}.AppImage'
    for rel in releases:
        if not isinstance(rel, dict) or rel.get('draft'):
            continue
        assets = rel.get('assets')
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get('name') or '')
            if not name.startswith('OpenCode-Rune-') or not name.endswith(suffix):
                continue
            m = VER_RE.match(name)
            ver = m.group(1) if m else str(rel.get('tag_name') or '').lstrip('v')
            url = str(asset.get('browser_download_url') or '')
            _validate_download_url(url, custom_feed)
            digest_raw = str(asset.get('digest') or '').strip()
            sha256 = digest_raw.split(':', 1)[1].lower() if digest_raw.lower().startswith('sha256:') else ''
            if sha256 and not re.fullmatch(r'[0-9a-f]{64}', sha256):
                raise ValueError('Malformed SHA-256 digest in release metadata')
            return {
                'version': ver,
                'releaseName': str(rel.get('name') or rel.get('tag_name') or ver),
                'publishedAt': str(rel.get('published_at') or ''),
                'releaseUrl': str(rel.get('html_url') or ''),
                'assetName': name,
                'assetSize': int(asset.get('size') or 0),
                'assetUrl': url,
                'sha256': sha256,
            }
    raise ValueError(f'No OpenCode Rune {arch} AppImage found in recent releases')


def check_update(explicit_current: str = '') -> dict:
    arch = detect_arch()
    p = paths_for_home(arch)
    current = detect_current_version(p, explicit_current)
    latest = fetch_latest_release(arch)
    avail = bool(latest['version']) and (
        not current or parse_version_key(latest['version']) > parse_version_key(current)
    )
    return {
        'ok': True,
        'arch': arch,
        'currentVersion': current,
        'latestVersion': latest['version'],
        'updateAvailable': avail,
        'releaseName': latest['releaseName'],
        'publishedAt': latest['publishedAt'],
        'releaseUrl': latest['releaseUrl'],
        'assetName': latest['assetName'],
        'assetSize': latest['assetSize'],
        'assetUrl': latest['assetUrl'],
        'sha256': latest['sha256'],
    }


def _emit(event: dict, json_mode: bool) -> None:
    if json_mode:
        print(json.dumps(event), flush=True)
    else:
        pct = event.get('percent')
        prefix = f"[{event.get('stage')}{' ' + str(pct) + '%' if pct is not None else ''}]"
        print(f"{prefix} {event.get('message', '')}", flush=True)


def _update_desktop_version(desktop_path: Path, version: str) -> None:
    if not desktop_path.is_file():
        return
    lines = desktop_path.read_text(encoding='utf-8', errors='replace').splitlines()
    found = False
    out = []
    for ln in lines:
        if ln.startswith('X-AppImage-Version='):
            out.append(f'X-AppImage-Version={version}')
            found = True
        else:
            out.append(ln)
    if not found:
        out.append(f'X-AppImage-Version={version}')
    tmp = desktop_path.with_name(f'.{desktop_path.name}.tmp.{os.getpid()}')
    tmp.write_text('\n'.join(out) + '\n', encoding='utf-8')
    os.replace(tmp, desktop_path)


def install_update(explicit_current: str = '', force: bool = False, json_mode: bool = False) -> int:
    arch = detect_arch()
    p = paths_for_home(arch)
    part_file: Path | None = None
    try:
        _emit({'stage': 'checking', 'percent': 0, 'message': 'Checking for OpenCode updates...'}, json_mode)
        info = check_update(explicit_current)
        latest = info['latestVersion']
        if not info['updateAvailable'] and not force:
            _emit({
                'stage': 'up-to-date',
                'percent': 100,
                'version': info['currentVersion'] or latest,
                'restartReady': False,
                'message': f"OpenCode {info['currentVersion'] or latest} is already up to date.",
            }, json_mode)
            return 0

        p['apps_dir'].mkdir(parents=True, exist_ok=True)
        final_path = p['apps_dir'] / info['assetName']
        part_file = p['apps_dir'] / f".{info['assetName']}.part.{os.getpid()}"

        custom_feed = bool(os.environ.get('OPENCODE_UPDATE_FEED_URL', '').strip())
        _validate_download_url(info['assetUrl'], custom_feed)

        _emit({
            'stage': 'downloading',
            'percent': 1,
            'downloadedBytes': 0,
            'totalBytes': info['assetSize'],
            'version': latest,
            'message': f'Downloading OpenCode {latest}...',
        }, json_mode)

        req = urllib.request.Request(info['assetUrl'], headers={'User-Agent': 'opencode-rune-updater/1.0'})
        hasher = hashlib.sha256()
        downloaded = 0
        total = info['assetSize']
        last_emit_pct = 1
        last_emit_t = time.monotonic()

        with urllib.request.urlopen(req, timeout=180) as resp:
            if not total:
                cl = resp.headers.get('Content-Length')
                if cl and cl.isdigit():
                    total = int(cl)
            with part_file.open('wb') as out:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    now = time.monotonic()
                    pct = min(95, int((downloaded / total) * 95)) if total > 0 else 50
                    if pct >= last_emit_pct + 2 or (now - last_emit_t) >= 0.45:
                        last_emit_pct = pct
                        last_emit_t = now
                        _emit({
                            'stage': 'downloading',
                            'percent': pct,
                            'downloadedBytes': downloaded,
                            'totalBytes': total,
                            'version': latest,
                            'message': f'Downloading OpenCode {latest} ({pct}%)...',
                        }, json_mode)

        _emit({
            'stage': 'verifying',
            'percent': 96,
            'version': latest,
            'message': 'Verifying SHA-256 checksum and binary header...',
        }, json_mode)

        if info['assetSize'] > 0 and downloaded != info['assetSize']:
            raise ValueError(f"Download size mismatch: got {downloaded} bytes, expected {info['assetSize']}")

        actual_sha = hasher.hexdigest()
        if info['sha256'] and actual_sha != info['sha256']:
            raise ValueError(f"SHA-256 verification failed: expected {info['sha256'][:12]}..., got {actual_sha[:12]}...")

        with part_file.open('rb') as fh:
            magic = fh.read(4)
        if magic != b'\x7fELF':
            raise ValueError('Downloaded file is not a valid ELF AppImage binary')

        _emit({
            'stage': 'installing',
            'percent': 98,
            'version': latest,
            'message': f'Installing OpenCode {latest}...',
        }, json_mode)

        part_file.chmod(0o755)
        os.replace(part_file, final_path)
        part_file = None

        # Atomic symlink swap: OpenCode-Rune-linux-x64.AppImage -> OpenCode-Rune-<ver>-linux-x64.AppImage
        tmp_link = p['apps_dir'] / f".{p['symlink'].name}.tmp.{os.getpid()}"
        if tmp_link.exists() or tmp_link.is_symlink():
            tmp_link.unlink()
        tmp_link.symlink_to(final_path.name)
        os.replace(tmp_link, p['symlink'])

        # Save verified sha256 sidecar
        (final_path.with_name(final_path.name + '.sha256')).write_text(
            f'{actual_sha}  {final_path.name}\n',
            encoding='utf-8',
        )

        # Update desktop entry version metadata
        _update_desktop_version(p['desktop'], latest)
        if shutil.which('update-desktop-database') and p['desktop'].parent.is_dir():
            subprocess.run(['update-desktop-database', str(p['desktop'].parent)], capture_output=True, check=False)

        # Archive older AppImages so ~/Applications/opencode keeps only the single active version
        p['archive'].mkdir(parents=True, exist_ok=True)
        for item in sorted(p['apps_dir'].iterdir()):
            if item.is_symlink() or item.name == final_path.name or item.name == final_path.name + '.sha256':
                continue
            if item.name.startswith('OpenCode-Rune-') and (
                item.name.endswith('.AppImage') or item.name.endswith('.sha512') or item.name.endswith('.sha256')
            ):
                dst = p['archive'] / item.name
                if dst.exists():
                    dst = p['archive'] / f'{item.name}.{int(time.time())}'
                try:
                    shutil.move(str(item), str(dst))
                except OSError:
                    pass

        _emit({
            'stage': 'done',
            'percent': 100,
            'version': latest,
            'installedPath': str(final_path),
            'sha256': actual_sha,
            'restartReady': True,
            'message': f'OpenCode {latest} installed. Click Restart to launch it.',
        }, json_mode)
        return 0
    except Exception as exc:
        if part_file is not None and part_file.exists():
            try:
                part_file.unlink()
            except OSError:
                pass
        _emit({'stage': 'error', 'percent': 0, 'message': str(exc)}, json_mode)
        return 1


def restart_after_exit(wait_pid: int) -> int:
    """Wait until wait_pid exits cleanly (releasing single-instance lock), then launch opencode-desktop."""
    import signal

    arch = detect_arch()
    p = paths_for_home(arch)
    launcher = p['launcher'] if p['launcher'].is_file() else p['symlink']
    start = time.monotonic()
    deadline = start + 15.0
    sent_term = False
    if wait_pid > 1:
        while time.monotonic() < deadline:
            try:
                os.kill(wait_pid, 0)
            except (ProcessLookupError, PermissionError):
                break
            if not sent_term and (time.monotonic() - start) >= 4.0:
                try:
                    os.kill(wait_pid, signal.SIGTERM)
                except OSError:
                    break
                sent_term = True
            time.sleep(0.2)
    time.sleep(0.4)
    subprocess.Popen(
        [str(launcher)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='OpenCode (Rune) Linux AppImage updater')
    sub = ap.add_subparsers(dest='cmd', required=True)

    c = sub.add_parser('check', help='Check for latest OpenCode Rune release')
    c.add_argument('--json', action='store_true')
    c.add_argument('--current', default='')

    ins = sub.add_parser('install', help='Download, verify, and install the latest OpenCode Rune release')
    ins.add_argument('--json-progress', action='store_true')
    ins.add_argument('--current', default='')
    ins.add_argument('--force', action='store_true')

    rst = sub.add_parser('restart', help='Wait for current OpenCode PID to exit, then relaunch')
    rst.add_argument('--wait-pid', type=int, required=True)

    args = ap.parse_args(argv)
    if args.cmd == 'check':
        try:
            info = check_update(args.current)
        except Exception as exc:
            if args.json:
                print(json.dumps({'ok': False, 'error': str(exc)}))
            else:
                print(f'Error: {exc}', file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(info, indent=2))
        else:
            status = f"update available ({info['currentVersion']} -> {info['latestVersion']})" if info['updateAvailable'] else f"up to date ({info['currentVersion']})"
            print(f"OpenCode {status}")
        return 0
    if args.cmd == 'install':
        return install_update(args.current, force=args.force, json_mode=args.json_progress)
    if args.cmd == 'restart':
        return restart_after_exit(args.wait_pid)
    return 2


if __name__ == '__main__':
    raise SystemExit(main())