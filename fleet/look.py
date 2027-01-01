"""fleet look: see a page the way the user will. Takes pictures of a file or address and lists what is broken on it.

  fleet look PAGE [PAGE...] [--size 1700x1390] [--phone] [--wait 3] [--out FOLDER or FILE.png]
Without --size it takes two: a desktop window (1700x1390) and a phone (390x844). A long page gets a second picture of all of it.
PAGE is an address, a file or a folder; files are served for the moment, so a page that loads its own data works.
The list is a start, not the look itself: open the pictures."""
import argparse, base64, functools, http.server, json, os, re, select, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
from urllib.parse import quote
from .store import read

FAULTS = read(Path(__file__).with_name('faults.js')); MOST = 14
START = (20, 60)  # seconds a browser gets for its first answer, and a second one when that stayed out


def browser():
    for p in ('/usr/lib/chromium/chromium', *map(shutil.which, ('chromium', 'chromium-browser', 'google-chrome', 'google-chrome-stable', 'chrome', 'msedge')), '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'):
        if p and Path(p).exists(): return p
    raise SystemExit('No Chromium or Chrome found: install one, or take the picture another way.')


class Chrome:
    """A browser of its own, driven through a pipe: no port, no other program."""
    def __init__(self, profile, limit):
        there, self.out = os.pipe(); self.back, here = os.pipe(); self.n, self.rest, self.heard = 0, b'', []
        argv = [browser(), '--headless=new', '--no-sandbox', '--hide-scrollbars', '--no-first-run', '--mute-audio', '--disable-background-networking', f'--user-data-dir={profile}', '--remote-debugging-pipe', 'about:blank']
        self.p = subprocess.Popen([sys.executable, '-c', f'import os,sys; os.dup2({there},63); os.dup2({here},64); os.dup2(63,3); os.dup2(64,4); os.execv(sys.argv[1], sys.argv[1:])', *argv], pass_fds=(there, here), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        os.close(there); os.close(here); self.page = None
        try: self.page = self('Target.attachToTarget', targetId=self('Target.createTarget', limit, url='about:blank')['targetId'], flatten=True)['sessionId']
        except OSError: self.close(); raise

    def next(self, until):
        while b'\0' not in self.rest:
            if not select.select([self.back], [], [], max(0, until - time.monotonic()))[0]: return None
            got = os.read(self.back, 1 << 20)
            if not got: raise OSError('the browser closed')
            self.rest += got
        one, self.rest = self.rest.split(b'\0', 1); return json.loads(one)

    def __call__(self, method, limit=30, **params):
        self.n += 1; me = self.n; os.write(self.out, json.dumps({'id': me, 'method': method, 'params': params, **({'sessionId': self.page} if self.page else {})}).encode() + b'\0'); until = time.monotonic() + limit
        while m := self.next(until):
            if m.get('id') == me:
                if 'error' in m: raise OSError(m['error'].get('message', method))
                return m['result']
            self.heard.append(m)
        raise OSError(f'no answer to {method}')

    def wait(self, event, limit):
        until = time.monotonic() + limit
        while not any(m.get('method') == event for m in self.heard):
            m = self.next(until)
            if not m: return False
            self.heard.append(m)
        return True

    def listen(self, seconds):
        until = time.monotonic() + seconds
        while m := self.next(until): self.heard.append(m)

    def close(self):
        try: self.p.terminate(); self.p.wait(5)
        except subprocess.TimeoutExpired: self.p.kill(); self.p.wait(5)
        os.close(self.out); os.close(self.back)


def started(folder):
    """Now and then a browser never answers after its start, on a busy computer most of all: it is ended, and another one tried."""
    for n, limit in enumerate(START, 1):
        try: return Chrome(Path(folder) / str(n), limit)
        except OSError as e: last = e
    raise OSError(f'the browser did not start: {last}')


def told(heard):
    """What the page itself complained about: errors, and files that did not come."""
    asked = {}; out = []
    for m in heard:
        p, kind = m.get('params', {}), m.get('method')
        if kind == 'Network.requestWillBeSent': asked[p['requestId']] = p['request']['url']
        elif kind == 'Network.responseReceived' and p['response']['status'] >= 400: out.append(f"{p['response']['status']} from {p['response']['url'][:160]}")
        elif kind == 'Network.loadingFailed' and not p.get('canceled'): out.append(f"did not load ({p.get('errorText', '')}): {asked.get(p['requestId'], '')[:160]}")
        elif kind == 'Runtime.exceptionThrown': d = p['exceptionDetails']; out.append('script error: ' + ((d.get('exception') or {}).get('description') or d.get('text', ''))[:220].replace('\n', ' '))
        elif kind == 'Runtime.consoleAPICalled' and p.get('type') == 'error': out.append('console error: ' + ' '.join(str(a.get('value', a.get('description', ''))) for a in p.get('args', []))[:220])
    return [x for x in dict.fromkeys(out) if 'favicon' not in x]


class Files(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_error(self, code, *a):
        if self.path == '/favicon.ico': self.send_response(204); self.end_headers()
        else: super().send_error(code, *a)


def address(page):
    """Something on this disk as a real address, for as long as this program runs."""
    if re.match(r'\w+:', page): return page
    f = Path(page).expanduser().resolve()
    if not (f.is_dir() or f.suffix.lower() in ('.html', '.htm') and f.is_file()): return f.as_uri()
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Files, directory=str(f if f.is_dir() else f.parent))); threading.Thread(target=s.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{s.server_port}/' + ('' if f.is_dir() else quote(f.name))


def look(page, size, file, wait):
    """(pictures taken, what is broken)"""
    url = address(page); wide, high = map(int, size.split('x')); made = []
    with tempfile.TemporaryDirectory(prefix='look-', ignore_cleanup_errors=True) as profile:
        try: c = started(profile)
        except OSError as e: return [], [str(e)]
        try:
            for part in ('Page', 'Runtime', 'Network'): c(f'{part}.enable')
            c('Emulation.setDeviceMetricsOverride', width=wide, height=high, deviceScaleFactor=1, mobile=wide < 600); got = c('Page.navigate', url=url)
            if got.get('errorText'): return [], [f"the page does not open: {got['errorText']}"]
            slow = not c.wait('Page.loadEventFired', 30); c.listen(wait)
            seen = c('Runtime.evaluate', expression=f'({FAULTS})({wide})', returnByValue=True)['result'].get('value') or {}; faults = told(c.heard) + seen.get('faults', [])
            if slow: faults.insert(0, 'after 30 seconds the page was still loading')
            if url != page and url.startswith('http'): faults = [f.replace(url[:url.index('/', 8) + 1], '') for f in faults]  # served only for this look: the file's own name is enough
            def shot(to, **kw): to.write_bytes(base64.b64decode(c('Page.captureScreenshot', format='png', **kw)['data'])); made.append(to)
            shot(file); tall = min(seen.get('tall', 0), 6000)
            if tall > high * 1.15: shot(file.with_name(file.stem + '-whole.png'), captureBeyondViewport=True, clip={'x': 0, 'y': 0, 'width': wide, 'height': tall, 'scale': 1})
        except OSError as e: return made, [f'the browser gave up: {e}']
        finally: c.close()
    return made, faults


def main(argv):
    a = argparse.ArgumentParser(prog='fleet look', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('page', nargs='+'); a.add_argument('--size', action='append'); a.add_argument('--phone', action='store_true')
    a.add_argument('--wait', type=float, default=3); a.add_argument('--out', type=Path); o = a.parse_args(argv); one = o.out if o.out and o.out.suffix == '.png' else None
    out = one.parent if one else o.out or Path(tempfile.mkdtemp(prefix=f'look-{time.strftime("%H%M%S")}-')); out.mkdir(parents=True, exist_ok=True); bad = 0
    for p in o.page:
        name = re.sub(r'\W+', '-', p.rstrip('/').rsplit('/', 1)[-1]).strip('-')[:40] or 'page'
        for i, s in enumerate(o.size or (['390x844'] if o.phone else ['1700x1390', '390x844'])):
            file = one if one and not i and p == o.page[0] else out / f'{one.stem if one else name}-{s}.png'; made, faults = look(p, s, file.resolve(), o.wait); bad += not made
            print(f"{s}: {', '.join(map(str, made)) or 'NO PICTURE'}" + ''.join(f'\n  {x}' for x in faults[:MOST]) + (f'\n  … and {len(faults) - MOST} more' if len(faults) > MOST else ''))
    return 1 if bad else 0