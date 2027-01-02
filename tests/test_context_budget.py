"""Context-budget and module-size ratchet: keeps always-on prompt lean and source files small."""
import re, unittest
from base import ROOT


class ContextBudget(unittest.TestCase):
    def test_core_stays_under_budget(self):
        core = (ROOT / 'CORE.md').read_bytes()
        # Keep CORE.md <= 6000 B so CORE.md + user owner.md stays comfortably <= 8 KB
        self.assertLessEqual(len(core), 6000, f'CORE.md is {len(core)} B > 6000 B')

    def test_shipped_skill_descriptions_stay_concise(self):
        for f in sorted((ROOT / 'skills').glob('*/SKILL.md')):
            text = f.read_text(encoding='utf-8', errors='replace')
            m = re.search(r'(?ms)^description:\s*(.*?)(?=^\w[\w-]*:|^---)', text)
            desc = ' '.join((m.group(1) if m else '').strip(' "\'>|-').split())
            self.assertLessEqual(len(desc.encode()), 240, f'{f.parent.name} description is {len(desc.encode())} B > 240 B')

    def test_source_files_stay_under_300_lines(self):
        for pattern in ('harness.py', 'fleet/*.py', 'fleet/*/*.py', 'opencode-plugin/src/*.mjs'):
            for f in sorted(ROOT.glob(pattern)):
                lines = len(f.read_text(encoding='utf-8').splitlines())
                self.assertLessEqual(lines, 300, f'{f.relative_to(ROOT)} has {lines} lines > 300')


if __name__ == '__main__': unittest.main()
