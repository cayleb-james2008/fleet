"""Helpers for a job's check.py. import sys; sys.path.insert(0, '/tmp/check'); from see import *"""
import http.server, functools, json, os, re, subprocess, sys, threading, time
from pathlib import Path
OUT = Path(os.environ.get('JOB_OUT', '/tmp/out')); HOME = Path.home(); START = Path(os.environ.get('JOB_START', '/tmp/start'))
REPLY = Path(os.environ['JOB_REPLY']).read_text(errors='replace') if os.environ.get('JOB_REPLY') else ''
_questions = []

def fail(why): print('NOT OK:', why); sys.exit(1)
def need(ok, why):
    if not ok: fail(why)
def sh(cmd, cwd=None, timeout=120): return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, errors='replace', timeout=timeout)

def ask(question, want, images=(), text=None):
    """Leave a yes/no question for the judge. `want` is the answer that means his complaint is not there."""
    _questions.append({'ask': question, 'want': want, 'images': [Path(i).name for i in images], **({'text': text} if text else {})})
    (OUT / 'judge.json').write_text(json.dumps(_questions))

def serve(folder):
    """A folder as a web page on a free port; returns its address."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(folder))); threading.Thread(target=s.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{s.server_port}/'

def browser():
    """The newest Chromium that is really there, whatever build this Playwright was made for."""
    import glob
    return (sorted(glob.glob(str(HOME / '.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell'))) or sorted(glob.glob(str(HOME / '.cache/ms-playwright/chromium-*/chrome-linux64/chrome'))) or ['/usr/lib/chromium/chromium'])[-1]

class page:
    """with page(url, 1280, 800) as p: a Playwright page; p.errors holds what went wrong in its console."""
    def __init__(self, url=None, w=1280, h=800, **kw): self.a = (url, w, h, kw)
    def __enter__(self):
        from playwright.sync_api import sync_playwright
        url, w, h, kw = self.a; self.pw = sync_playwright().start(); self.b = self.pw.chromium.launch(executable_path=browser(), args=['--no-sandbox', '--autoplay-policy=no-user-gesture-required']); p = self.b.new_page(viewport={'width': w, 'height': h}, **kw)
        p.errors = []; p.on('pageerror', lambda e: p.errors.append(str(e))); p.on('console', lambda m: m.type == 'error' and p.errors.append(m.text))
        if url: p.goto(url, wait_until='load', timeout=30000); p.wait_for_timeout(1200)
        return p
    def __exit__(self, *a): self.b.close(); self.pw.stop()

def shot(p, name, full=False): p.screenshot(path=str(OUT / name), full_page=full); return OUT / name