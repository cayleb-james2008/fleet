"""fleet look finds what a person would call out, and does not cry wolf."""
import shutil, unittest
from base import Home

BROKEN = '''<!doctype html><meta charset=utf-8><body style="font:16px sans-serif;margin:20px"><div style="border:1px solid #ccc;width:300px;padding:8px"><b>Balance</b><div>—</div></div>
<div style="width:90px;overflow:hidden;white-space:nowrap">A long title that does not fit</div><div style="position:relative;height:40px"><span style="position:absolute">First words</span><span style="position:absolute;left:10px;top:4px">Second words</span></div>
<div style="width:2200px">wide thing</div><img src="nope.png" width=50 height=50><a href="#">More</a><p>donâ€™t</p><div style="border:1px solid #333;width:400px;height:200px"></div><script>null.x</script>'''
FINE = '''<!doctype html><meta charset=utf-8><body style="font:16px sans-serif;margin:20px"><h1>Shop</h1><p>Balance: $12 — up since Monday</p><div style="width:90px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">A long title in a list</div>
<div style="position:relative"><span style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)">for screen readers</span><b>Orders</b></div><a href="/orders">Orders</a><div style="height:3000px"></div>'''


@unittest.skipUnless(any(map(shutil.which, ('chromium', 'chromium-browser', 'google-chrome', 'google-chrome-stable'))), 'needs Chromium')
class Look(Home):
    def test_it_lists_what_is_broken(self):
        page = self.home / 'a.html'; page.write_text(BROKEN); made, faults = self.use('look').look(str(page), '800x600', self.home / 'a.png', .3); said = '\n'.join(faults); self.assertTrue(made[0].stat().st_size > 1000)
        for fault in ('script error', 'did not load', 'says only "—"', 'Balance', 'text cut off', 'two texts lie on each other', 'wider than the screen', 'a picture does not load', 'a link that leads nowhere', 'garbled letters', 'an almost empty box'): self.assertIn(fault, said)

    def test_a_sound_page_has_no_faults_and_two_pictures_when_it_is_long(self):
        page = self.home / 'b.html'; page.write_text(FINE); made, faults = self.use('look').look(str(page), '390x844', self.home / 'b.png', .3); self.assertEqual(faults, []); self.assertEqual([f.name for f in made], ['b.png', 'b-whole.png'])

    def test_a_page_that_is_not_there_is_said(self): self.assertEqual(self.use('look').look('http://127.0.0.1:9/', '800x600', self.home / 'c.png', .1)[0], [])


if __name__ == '__main__': unittest.main()