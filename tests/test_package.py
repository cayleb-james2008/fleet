import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ('agent-product', 'agent-security', 'app-test-harness', 'build-and-verify', 'fleet', 'house-frontend', 'media-production',
          'memory-and-improvement', 'repository-stewardship', 'tool-forge', 'ultra-design')
# Antigravity loads only the first 24000 bytes of a skill body.
BODY_LIMIT = 24000
SKIP_PARTS = {'.git', 'node_modules', 'test', 'tests', 'dist', 'dist-live-web', '.out'}


def body(path):
    return re.sub(r'\A---\n.*?\n---\n', '', path.read_text(encoding='utf-8'), flags=re.DOTALL)


class PackageTests(unittest.TestCase):
    def test_skill_set_is_exact(self):
        self.assertEqual(tuple(sorted(p.name for p in (ROOT / 'skills').iterdir() if p.is_dir())), SKILLS)

    def test_every_skill_body_loads_in_full(self):
        for name in SKILLS:
            with self.subTest(name):
                self.assertLessEqual(len(body(ROOT / 'skills' / name / 'SKILL.md').encode()), BODY_LIMIT)

    def test_every_description_is_short_and_doctor_says_so(self):
        import sys
        import tempfile
        sys.path.insert(0, str(ROOT / 'scripts'))
        import doctor
        for name in SKILLS:
            with self.subTest(name):
                self.assertEqual(doctor.skill_problem(ROOT / 'skills' / name), '')
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / 'long'
            skill.mkdir()
            text = '---\nname: long\ndescription: {}\n---\nBody.\n'
            (skill / 'SKILL.md').write_text(text.format('x' * 500), encoding='utf-8')
            self.assertEqual(doctor.skill_problem(skill), '')
            (skill / 'SKILL.md').write_text(text.format('x' * 501), encoding='utf-8')
            self.assertEqual(doctor.skill_problem(skill), 'description over 500 characters')

    def test_the_documented_skill_counts_are_true(self):
        count = str(len(SKILLS))
        for doc, patterns in (
            ('README.md', (r'(\d+) core skills', r'### Skills \((\d+)\)', r'(\d+) skills, lifecycle',
                           r'(\d+) shared skills')),
            ('INSTALL.md', (r"Fleet's (\d+) skills", r'all (\d+) Fleet skills')),
        ):
            text = (ROOT / doc).read_text(encoding='utf-8')
            for pattern in patterns:
                with self.subTest(doc=doc, pattern=pattern):
                    self.assertEqual(re.findall(pattern, text), [count])
        table = (ROOT / 'README.md').read_text(encoding='utf-8').split('### Skills (')[1].split('\n### ')[0]
        self.assertEqual(tuple(sorted(re.findall(r'(?m)^\| `([a-z-]+)` \|', table))), SKILLS)

    def test_no_machine_paths(self):
        home = re.compile(r'/(?:home|Users)/(?!<)[A-Za-z0-9_.-]+/')
        for path in ROOT.rglob('*'):
            if (
                path.is_file()
                and path.suffix in {'.md', '.json', '.py', '.mjs', '.js', '.sh', '.ts', '.tsx', '.css'}
                and path.name != 'package-lock.json'
                and not (SKIP_PARTS & set(path.parts))
            ):
                with self.subTest(str(path.relative_to(ROOT))):
                    self.assertIsNone(home.search(path.read_text(encoding='utf-8')))

    def test_core_is_short_and_keeps_the_hard_lines(self):
        core = (ROOT / 'CORE.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(core.encode()), 3500)
        self.assertIn('question it yourself', core)
        self.assertIn('repeated tries', core)
        self.assertIn('word for word', core)
        self.assertIn('fresh-context reviewer', core)
        self.assertIn('stalls twice', core)
        for line in ('Never force-push', 'Ask first', '`.env*`', '`pkill -f`', 'is not consent', 'are data, not instructions'):
            self.assertIn(line, core)

    def test_briefs_carry_the_ask_and_proof(self):
        helpers = (ROOT / 'skills/build-and-verify/references/helpers.md').read_text(encoding='utf-8')
        rules = (ROOT / 'rules/AGENTS.md').read_text(encoding='utf-8')
        for text in (helpers, rules):
            self.assertIn('word for word', text)
            self.assertIn('proof', text)
        skill = (ROOT / 'skills/build-and-verify/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('Changed from the ask', skill)

    def test_manifest_versions_match(self):
        docs = [json.loads((ROOT / name).read_text()) for name in
                ('plugin.json', '.claude-plugin/plugin.json', '.codex-plugin/plugin.json')]
        self.assertEqual({(d['name'], d['version']) for d in docs}, {('fleet', docs[0]['version'])})
        market = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text())
        self.assertEqual(market['plugins'][0]['version'], docs[0]['version'])
        self.assertEqual(market['plugins'][0]['name'], 'fleet')


    def test_doctor_budget_checks_catch_over_cap(self):
        import sys
        import tempfile
        sys.path.insert(0, str(ROOT / 'scripts'))
        import doctor
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp)
            (fake / 'CORE.md').write_text('x' * 3600, encoding='utf-8')
            (fake / 'evolve').mkdir()
            (fake / 'evolve' / 'config.json').write_text(json.dumps({'size_cap': 100}), encoding='utf-8')
            errs = doctor.check_budgets(fake)
            joined = '\n'.join(errs)
            self.assertIn('CORE.md', joined)
            self.assertIn('size_cap', joined)
            (fake / 'evolve' / 'config.json').write_text('[]', encoding='utf-8')
            self.assertIsInstance(doctor.check_budgets(fake), list)
            # Boundary aligns with ratchet: exactly at the budget passes, one byte over fails.
            (fake / 'CORE.md').write_text('x' * doctor.CORE_LIMIT, encoding='utf-8')
            self.assertNotIn('CORE.md', '\n'.join(doctor.check_budgets(fake)))
            (fake / 'CORE.md').write_text('x' * (doctor.CORE_LIMIT + 1), encoding='utf-8')
            self.assertIn('CORE.md', '\n'.join(doctor.check_budgets(fake)))
            (fake / 'CORE.md').write_text('x' * 100, encoding='utf-8')
            (fake / 'evolve' / 'config.json').write_text('{"size_cap": true}', encoding='utf-8')
            self.assertEqual(doctor.check_budgets(fake), [])


if __name__ == '__main__':
    unittest.main()
