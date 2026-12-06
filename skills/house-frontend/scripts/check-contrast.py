#!/usr/bin/env python3
"""Compute the contrast of the text colours in references/tokens.css and fail if
references/gates.md (section 3) or references/reconcile.md (item 13) state different figures.
Run: python3 -I skill/scripts/check-contrast.py"""
import re, sys, pathlib

ref = pathlib.Path(__file__).resolve().parent.parent / "references"
css = (ref / "tokens.css").read_text()
light_css = css[css.index(":root {"):css.index(':root[data-theme="dark"]')]
dark_css = css[css.index(':root[data-theme="dark"]'):css.index("/* Same dark values")]

def parse(block):
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6}|rgba?\([^)]*\))", block))

def rgb(v, under):
    if v.startswith("#"):
        return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))
    r, g, b, a = ([float(x) for x in re.findall(r"[\d.]+", v)] + [1])[:4] if v.count(",") == 3 else (*[float(x) for x in re.findall(r"[\d.]+", v)][:3], 1)
    return tuple(a * c + (1 - a) * u for c, u in zip((r, g, b), under))

def lum(c):
    f = lambda x: x / 255 / 12.92 if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4
    r, g, b = map(f, c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def ratio(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)

light = parse(light_css)
dark = {**light, **parse(dark_css)}

def pair(t, fg, bg):
    under = rgb(t["surface"], (255, 255, 255))
    b = rgb(t[bg], under)
    return ratio(rgb(t[fg], b), b)

# The four pairs reconcile.md item 13 names, plus the ones gates.md section 3 lists.
PAIRS = [
    ("placeholder, ink-3 on surface", "ink-3", "surface"),
    ("placeholder, ink-3 on board", "ink-3", "board"),
    ("Operations tag", "tag-ops-fg", "tag-ops-bg"),
    ("mint tag", "tag-mint-fg", "tag-mint-bg"),
    ("count-chip text, ink-2 on track", "ink-2", "track"),
    ("Active pill", "pill-active-fg", "pill-active-bg"),
]
gates = (ref / "gates.md").read_text()
g3 = gates[gates.index("## 3."):gates.index("## 4.")]
rec = (ref / "reconcile.md").read_text()
i13 = re.search(r"^13\. .*$", rec, re.M).group(0)

bad = 0
for label, fg, bg in PAIRS:
    r = f"{pair(light, fg, bg):.2f}"
    verdict = "passes" if pair(light, fg, bg) >= 4.5 else "FAILS"
    print(f"light {label}: {r} {verdict}")
    if verdict == "FAILS":   # the skill's own gate: small text needs 4.5 to 1
        print(f"  BELOW 4.5: {label}")
        bad += 1
    for name, text in (("gates.md section 3", g3), ("reconcile.md item 13", i13)):
        if label.startswith("placeholder, ink-3 on board") and name.startswith("reconcile"):
            continue
        if label == "Active pill" and name.startswith("reconcile"):
            continue
        if r not in text:
            print(f"  MISMATCH: {name} does not state {r} for {label}")
            bad += 1
for stale in ("4.07", "4.40", "4.17"):   # the figures from before the tokens were darkened
    for name, text in (("gates.md section 3", g3), ("reconcile.md item 13", i13)):
        if stale in text.replace("from " + stale, ""):   # "from 4.07 to 5.43" is history, not a claim
            print(f"  STALE: {name} still states {stale}")
            bad += 1
for bg in ("surface", "board"):   # dark mode stays at or above 4.5 too
    if pair(dark, "ink-3", bg) < 4.5:
        print(f"  BELOW 4.5: dark ink-3 on {bg} {pair(dark, 'ink-3', bg):.2f}")
        bad += 1
dr = f"{pair(dark, 'ink-3', 'surface'):.2f}"
if dr not in g3:
    print(f"  MISMATCH: gates.md section 3 does not state dark ink-3 on surface {dr}")
    bad += 1
print("check-contrast: " + ("FAILED" if bad else "ok"))
sys.exit(1 if bad else 0)
