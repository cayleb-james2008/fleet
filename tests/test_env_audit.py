import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class EnvAuditTest(unittest.TestCase):
    def run_audit(self, *args, env=None):
        return subprocess.run(
            [sys.executable, str(ROOT / 'harness.py'), 'audit', *args],
            capture_output=True,
            text=True,
            env=env or os.environ,
            timeout=20,
        )

    def test_detects_weeds_suppressions_prose_bloat_and_missing_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'package.json').write_text(json.dumps({
                'name': 'sample-app',
                'scripts': {'test': 'vitest', 'lint': 'eslint .', 'typecheck': 'tsc --noEmit'},
            }), encoding='utf-8')
            src = repo / 'src'
            src.mkdir()
            (src / 'widget.ts').write_text(
                '// workaround: release later in case it flickers\n'
                '// eslint-disable-next-line @typescript-eslint/no-explicit-any\n'
                'export function kick(fn: any) {\n'
                '  // do not remove: quick fix for timing\n'
                '  setTimeout(() => fn(), 0);\n'
                '}\n',
                encoding='utf-8',
            )
            (repo / 'AGENTS.md').write_text('# Rules\n' + ('Always check this prose rule.\n' * 300), encoding='utf-8')

            res = self.run_audit(str(repo), '--json')
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertTrue(data['ok'])
            self.assertIn('lint', data['static']['detected_checks'])
            self.assertIn('typecheck', data['static']['detected_checks'])
            self.assertIn('test', data['static']['detected_checks'])
            self.assertGreaterEqual(data['codebase']['suppressions']['count'], 1)
            self.assertGreaterEqual(data['codebase']['workaround_comments']['count'], 2)
            self.assertGreaterEqual(data['codebase']['timer_hacks']['count'], 1)
            self.assertGreaterEqual(data['codebase']['any_casts']['count'], 1)
            self.assertEqual(data['codebase']['oversized_files']['count'], 0)

            # A >1000-line source file triggers oversized_files (1k-line sprawl rule)
            (src / 'giant.ts').write_text('export const x = 1;\n' * 1050, encoding='utf-8')
            res_big = self.run_audit(str(repo), '--json')
            self.assertEqual(res_big.returncode, 0, res_big.stderr)
            big_data = json.loads(res_big.stdout)
            self.assertEqual(big_data['codebase']['oversized_files']['count'], 1)
            self.assertTrue(any('giant.ts' in s for s in big_data['codebase']['oversized_files']['samples']))
            self.assertFalse(data['verification']['has_feature_map'])
            self.assertGreater(data['prose']['total_bytes'], 6000)
            self.assertGreater(data['prose']['root_bytes'], 6000)
            self.assertGreater(data['prose']['est_root_tokens'], 1500)
            self.assertTrue(any('AGENTS.md' in f['path'] for f in data['prose']['oversized_roots']))
            self.assertTrue(len(data['recommendations']) >= 2)

    def test_recognizes_feature_map_formal_specs_and_clean_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'pyproject.toml').write_text('[tool.pytest.ini_options]\n', encoding='utf-8')
            (repo / 'tests').mkdir()
            (repo / 'tests' / 'test_ok.py').write_text('def test_ok():\n    assert 1 == 1\n', encoding='utf-8')
            (repo / 'app.py').write_text('def add(a: int, b: int) -> int:\n    return a + b\n', encoding='utf-8')
            fmap = repo / '.agents' / 'skills' / 'verify-app' / 'features'
            fmap.mkdir(parents=True)
            (fmap / 'README.md').write_text('# Feature Map\n', encoding='utf-8')
            (repo / 'specs').mkdir()
            (repo / 'specs' / 'Queue.tla').write_text('---- MODULE Queue ----\n====\n', encoding='utf-8')
            (repo / 'AGENTS.md').write_text('# Rules\nKeep it short.\n', encoding='utf-8')

            res = self.run_audit(str(repo), '--json')
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertTrue(data['ok'])
            self.assertEqual(data['codebase']['suppressions']['count'], 0)
            self.assertEqual(data['codebase']['workaround_comments']['count'], 0)
            self.assertTrue(data['verification']['has_feature_map'])
            self.assertTrue(data['verification']['has_formal_specs'])
            self.assertEqual(data['prose']['oversized_roots'], [])

    def test_cli_accepts_json_flag_without_path_and_blocks_symlinks_and_js_decrement(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / 'outside.json'
            outside.write_text(json.dumps({'scripts': {'lint': 'eslint .'}, 'devDependencies': {'fast-check': '1'}}), encoding='utf-8')
            repo = base / 'repo'
            repo.mkdir()
            os.symlink(outside, repo / 'package.json')
            # JS --x decrement must not be counted as a comment
            (repo / 'counter.js').write_text('let x = 10;\n--x;\n--x;\n', encoding='utf-8')
            # High comment density + oversized root should sort 1-codebase BEFORE 4-prose
            (repo / 'heavy.py').write_text(('# c\n' * 60) + ('x = 1\n' * 110), encoding='utf-8')
            (repo / 'AGENTS.md').write_text('# Rules\n' + ('Keep prose small.\n' * 400), encoding='utf-8')

            # Run with --json ONLY (no explicit path) from cwd=repo
            res = subprocess.run(
                [sys.executable, str(ROOT / 'harness.py'), 'audit', '--json'],
                cwd=str(repo),
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertNotIn('lint', data['static']['detected_checks'])
            self.assertFalse(data['verification']['has_property_testing'])
            layers = [r['layer'] for r in data['recommendations']]
            self.assertEqual(layers, sorted(layers), f'recommendations out of pyramid order: {layers}')
            # counter.js has 3 code lines + heavy.py has 110 code lines = 113 code lines, 60 comments (not 62)
            self.assertEqual(data['codebase']['comment_lines'], 60)

            # Symlinked parent dirs (frontend, .github, .harness) must not escape repo
            ext_dir = base / 'ext_pkg'
            (ext_dir / 'workflows').mkdir(parents=True)
            (ext_dir / 'package.json').write_text(json.dumps({'scripts': {'lint': 'eslint .'}, 'devDependencies': {'fast-check': '1'}}), encoding='utf-8')
            (ext_dir / 'tsconfig.json').write_text('{}', encoding='utf-8')
            (ext_dir / 'workflows' / 'ci.yml').write_text('name: ci\n', encoding='utf-8')
            (ext_dir / 'contract.json').write_text('{}', encoding='utf-8')
            os.symlink(ext_dir, repo / 'frontend')
            os.symlink(ext_dir, repo / '.github')
            (repo / '.harness').mkdir()
            os.symlink(ext_dir / 'contract.json', repo / '.harness' / 'contract.json')
            esc = self.run_audit(str(repo), '--json')
            self.assertEqual(esc.returncode, 0, esc.stderr)
            esc_data = json.loads(esc.stdout)
            self.assertEqual(esc_data['static']['detected_checks'], [])
            self.assertFalse(esc_data['verification']['has_property_testing'])
            self.assertFalse(esc_data['verification']['has_contract'])

            # Dash-prefixed directory name works via --
            dash_dir = base / '-weird'
            dash_dir.mkdir()
            dash_res = subprocess.run(
                [sys.executable, str(ROOT / 'harness.py'), 'audit', '--', '-weird'],
                cwd=str(base),
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(dash_res.returncode, 0, dash_res.stderr)

            # Unreadable pyproject.toml must not crash audit_repo
            pp = repo / 'pyproject.toml'
            pp.write_text('[tool.pytest]\n', encoding='utf-8')
            os.chmod(pp, 0o000)
            try:
                res2 = self.run_audit(str(repo), '--json')
                self.assertEqual(res2.returncode, 0, res2.stderr)
            finally:
                os.chmod(pp, 0o644)

    def test_human_output_and_missing_path_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'main.py').write_text('print("hi")\n', encoding='utf-8')
            human = self.run_audit(str(repo))
            self.assertEqual(human.returncode, 0, human.stderr)
            self.assertIn('Trust Pyramid Audit', human.stdout)
            self.assertIn('Codebase', human.stdout)
            self.assertIn('Prose', human.stdout)

            missing = self.run_audit(str(repo / 'does-not-exist'))
            self.assertNotEqual(missing.returncode, 0)
            self.assertTrue(missing.stderr.strip())

    def test_skips_vendor_and_node_modules_and_secret_filenames(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        import env_audit

        self.assertTrue(env_audit.is_sensitive_name('.' + 'env'))
        self.assertTrue(env_audit.is_sensitive_name('.' + 'env.local'))
        self.assertTrue(env_audit.is_sensitive_name('server.pem'))
        self.assertTrue(env_audit.is_sensitive_name('api.key'))
        self.assertFalse(env_audit.is_sensitive_name('app.ts'))

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            nm = repo / 'node_modules' / 'pkg'
            nm.mkdir(parents=True)
            (nm / 'bad.js').write_text('// eslint-disable\nsetTimeout(() => {}, 0);\n', encoding='utf-8')
            (repo / 'app.js').write_text('export const ok = 1;\n', encoding='utf-8')

            res = self.run_audit(str(repo), '--json')
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data['codebase']['suppressions']['count'], 0)
            self.assertEqual(data['codebase']['timer_hacks']['count'], 0)
            home_str = str(Path.home())
            self.assertNotIn(home_str, res.stdout)


if __name__ == '__main__':
    unittest.main()
