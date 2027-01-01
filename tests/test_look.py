"""fleet look finds what a person would call out, and does not cry wolf."""
import os, shutil, unittest
from unittest import mock
from base import Home

BROKEN = '''<!doctype html><meta charset=utf-8><body style="font:16px sans-serif;margin:20px"><div style="border:1px solid #ccc;width:300px;padding:8px"><b>Balance</b><div>—</div></div>
<div style="width:90px;overflow:hidden;white-space:nowrap">A long title that does not fit</div><div style="position:relative;height:40px"><span style="position:absolute">First words</span><span style="position:absolute;left:10px;top:4px">Second words</span></div>
<div style="width:2200px">wide thing</div><img src="nope.png" width=50 height=50><a href="#">More</a><p>donâ€™t</p><div style="border:1px solid #333;width:400px;height:200px"></div><script>null.x</script>'''
FINE = '''<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><body style="font:16px sans-serif;margin:20px"><h1>Shop</h1><p>Balance: $12 — up since Monday</p><div style="width:90px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">A long title in a list</div>
<div style="position:relative"><span style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)">for screen readers</span><b>Orders</b></div><a href="/orders">Orders</a><div style="height:3000px"></div>'''


@unittest.skipUnless(any(map(shutil.which, ('chromium', 'chromium-browser', 'google-chrome', 'google-chrome-stable'))), 'needs Chromium')
class Look(Home):
    def test_it_lists_what_is_broken(self):
        page = self.home / 'a.html'; page.write_text(BROKEN); made, faults = self.use('look').look(str(page), '800x600', self.home / 'a.png', .3); said = '\n'.join(faults); self.assertTrue(made[0].stat().st_size > 1000)
        for fault in ('script error', '404 from', 'says only "—"', 'Balance', 'text cut off', 'two texts lie on each other', 'wider than the screen', 'a picture does not load', 'a link that leads nowhere', 'garbled letters', 'an almost empty box'): self.assertIn(fault, said)

    def test_a_sound_page_has_no_faults_and_two_pictures_when_it_is_long(self):
        page = self.home / 'b.html'; page.write_text(FINE); made, faults = self.use('look').look(str(page), '390x844', self.home / 'b.png', .3); self.assertEqual(faults, []); self.assertEqual([f.name for f in made], ['b.png', 'b-whole.png'])

    def test_a_file_that_loads_its_own_data_works(self):
        shop = self.home / 'my shop'; shop.mkdir(); (shop / 'n.json').write_text('[7]'); page = shop / 'index.html'; page.write_text('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><h1 id=n>—</h1><script>fetch("n.json").then(r=>r.json()).then(x=>{n.textContent=x[0]+" eggs"})</script>')
        for where in (page, shop): made, faults = self.use('look').look(str(where), '390x844', self.home / 'd.png', .3); self.assertTrue(made); self.assertEqual(faults, [])

    def test_a_copy_that_is_not_connected_is_said_first(self):
        page = self.home / 'e.html'; page.write_text('<!doctype html><meta charset=utf-8><h1>Accounts</h1><div>Main account <b>Tab not linked</b></div><div>—</div><p>Orders go out as soon as the market opens and the feed is back; nothing waits for you here in the meantime.</p>')
        made, faults = self.use('look').look(str(page), '390x844', self.home / 'e.png', .3); self.assertIn('a source is off here ("Tab not linked")', faults[0]); self.assertIn('says only', faults[1])

    def test_what_sticks_out_on_a_phone_is_said_and_a_drawing_is_no_empty_box(self):
        page = self.home / 'p.html'; look = self.use('look').look; view = '<meta name=viewport content="width=device-width,initial-scale=1">'
        body = '<!doctype html><meta charset=utf-8>%s<h1>Orders</h1><table style="min-width:620px;border:1px solid"><tr><td>Corner Bakery</td></tr></table><div><svg viewBox="0 0 300 150" style="width:300px;height:150px;background:#eef3ea"><ellipse cx=150 cy=75 rx=40 ry=50 /></svg></div>'
        page.write_text(body % view); faults = look(str(page), '390x844', self.home / 'p.png', .3)[1]; self.assertEqual(len(faults), 1, faults); self.assertIn('px wider than the screen, because of <t', faults[0])
        page.write_text(body % ''); self.assertIn('has no <meta name="viewport">', look(str(page), '390x844', self.home / 'p.png', .3)[1][0])

    def test_a_browser_that_never_answers_is_ended_and_another_one_tried(self):
        look = self.use('look'); page = self.home / 'f.html'; page.write_text(FINE); first = self.home / 'first'; real = look.browser(); slow = self.home / 'browser'
        slow.write_text(f'#!/bin/sh\n[ -e {first} ] && exec {real} "$@"\necho $$ > {first}; exec sleep 300\n'); slow.chmod(0o755)
        with mock.patch.object(look, 'browser', lambda: str(slow)), mock.patch.object(look, 'START', (1, 60), create=True): made, faults = look.look(str(page), '800x600', self.home / 'f.png', .1)
        self.assertEqual(faults, []); self.assertTrue(made)
        with self.assertRaises(ProcessLookupError, msg='the first one still runs'): os.kill(int(first.read_text()), 0)
        dead = self.home / 'dead'; dead.write_text('#!/bin/sh\nexec sleep 300\n'); dead.chmod(0o755)
        with mock.patch.object(look, 'browser', lambda: str(dead)), mock.patch.object(look, 'START', (.2, .2), create=True): made, faults = look.look(str(page), '800x600', self.home / 'g.png', .1)
        self.assertEqual(made, []); self.assertIn('the browser did not start', faults[0])

    def test_a_page_that_is_not_there_is_said(self): self.assertEqual(self.use('look').look('http://127.0.0.1:9/', '800x600', self.home / 'c.png', .1)[0], [])


if __name__ == '__main__': unittest.main()