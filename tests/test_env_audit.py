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

    def test_skills_audit_detects_budget_unref_collisions_slop_and_broken_links(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        import env_audit

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo'
            skills = repo / 'skills'
            (repo / 'evolve').mkdir(parents=True)
            (repo / 'evolve' / 'config.json').write_text(json.dumps({'size_cap': 1000}), encoding='utf-8')
            (repo / 'CORE.md').write_text('# Core\n', encoding='utf-8')

            alpha = skills / 'alpha'
            (alpha / 'references').mkdir(parents=True)
            (alpha / 'references' / 'used.md').write_text('# Used\nDetails.\n', encoding='utf-8')
            (alpha / 'references' / 'orphan.md').write_text('# Orphan\n' + ('stale ' * 40), encoding='utf-8')
            (alpha / 'SKILL.md').write_text(
                '---\nname: alpha\ndescription: Alpha skill\n---\n'
                'See [used guide](references/used.md) and [missing guide](references/missing.md).\n'
                'IMPORTANT: always double-check your work.\n'
                '```markdown\n[example](references/not-a-real-link.md)\n```\n'
                + ('padding text line\n' * 80),
                encoding='utf-8',
            )

            beta = skills / 'beta'
            beta.mkdir(parents=True)
            (beta / 'SKILL.md').write_text(
                '---\nname: beta\ndescription: Huge skill\n---\n' + ('x' * 24500) + '\n',
                encoding='utf-8',
            )

            catalog = Path(tmp) / 'skills.json'
            catalog.write_text(json.dumps({
                'roots': {'fleet': str(skills)},
                'categories': [
                    {'id': 'cat1', 'name': 'One', 'when': ['\\balpha\\b'], 'read': ['fleet:alpha']},
                    {'id': 'cat2', 'name': 'Two', 'when': ['\\balpha\\b', 'alpha build'], 'read': ['fleet:alpha', 'fleet:ghost']},
                ],
            }), encoding='utf-8')

            report = env_audit.audit_skills(repo, catalog_path=catalog)
            self.assertFalse(report['ok'])
            self.assertGreater(report['total_editable_bytes'], 1000)
            self.assertGreater(report['over_cap_by'], 0)

            by_name = {s['name']: s for s in report['skills']}
            self.assertFalse(by_name['alpha']['over_body_limit'])
            self.assertTrue(by_name['beta']['over_body_limit'])

            unref_paths = [u['path'] for u in report['unreferenced_references']]
            self.assertEqual(unref_paths, ['alpha/references/orphan.md'])

            broken = [b['target'] for b in report['broken_links']]
            self.assertEqual(broken, ['references/missing.md'])

            slop_cats = {f['category'] for f in report['slop_findings']}
            self.assertIn('boosters', slop_cats)
            self.assertIn('verification_rituals', slop_cats)
            self.assertIn('oversized_file', slop_cats)

            col_types = {c['type'] for c in report['collisions']}
            self.assertIn('duplicate_pattern', col_types)
            self.assertIn('overlapping_pattern', col_types)
            self.assertIn('missing_target', col_types)
            self.assertTrue(any(s['target'] == 'fleet:alpha' for s in report['shared_read_targets']))

            human = env_audit.format_skills_human(report)
            self.assertIn('Skills Audit — NEEDS ATTENTION', human)
            self.assertIn('OVER CAP', human)

            # Direct CLI execution with --skills --json
            cli_res = subprocess.run(
                [sys.executable, str(ROOT / 'scripts' / 'env_audit.py'), '--skills', '--json', str(repo)],
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(cli_res.returncode, 0, cli_res.stderr)
            cli_data = json.loads(cli_res.stdout)
            self.assertIn('total_editable_bytes', cli_data)

            missing_res = subprocess.run(
                [sys.executable, str(ROOT / 'scripts' / 'env_audit.py'), '--skills', str(Path(tmp) / 'nope')],
                capture_output=True, text=True, timeout=20,
            )
            self.assertNotEqual(missing_res.returncode, 0)

    def test_skills_audit_fixes_fleet_root_default_path_deps_and_tmp_scan(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        import env_audit

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fleet_skills = base / 'fleet_skills'
            (fleet_skills / 'build-and-verify').mkdir(parents=True)
            (fleet_skills / 'build-and-verify' / 'SKILL.md').write_text('# Build\n', encoding='utf-8')

            ext_skills = base / 'ext_skills'
            (ext_skills / 'caller').mkdir(parents=True)
            (ext_skills / 'caller' / 'SKILL.md').write_text(
                '---\nname: caller\ndescription: Calls skills\n---\n'
                'Call the Skill tool with "missing-helper".\n'
                'Write report to /tmp/report.html.\n'
                'Never write to /tmp in production.\n'
                'Keep logs in .loop/tmp/run.log.\n',
                encoding='utf-8',
            )

            catalog = base / 'skills.json'
            catalog.write_text(json.dumps({
                'roots': {'fleet': str(fleet_skills), 'shared': str(ext_skills)},
                'categories': [
                    {'id': 'b', 'name': 'B', 'when': [r'\bbuild\b'], 'read': ['fleet:build-and-verify']},
                ],
            }), encoding='utf-8')

            report = env_audit.audit_skills(ext_skills, catalog_path=catalog)
            self.assertEqual(report['collisions'], [])
            self.assertEqual([d['target_skill'] for d in report['missing_skill_deps']], ['missing-helper'])
            self.assertEqual(len(report['tmp_violations']), 1)
            self.assertEqual(report['tmp_violations'][0]['line'], 6)
            self.assertFalse(report['ok'])

        # Running `harness.py audit --skills --json` from an unrelated cwd defaults to fleet/skills
        with tempfile.TemporaryDirectory() as unrelated:
            res = subprocess.run(
                [sys.executable, str(ROOT / 'harness.py'), 'audit', '--skills', '--json'],
                cwd=unrelated,
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(Path(data['skills_root']).expanduser().resolve(), (ROOT / 'skills').resolve())

    def test_repo_spine_separation_and_hotspots_scanner(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        import env_audit

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(['git', '-C', str(repo), 'init', '-q'], check=True)
            (repo / 'AGENTS.md').write_text(
                '# Rules\nCoding standards: naming conventions, type annotations, lint rules, line cap, file cap.\n',
                encoding='utf-8',
            )
            (repo / 'src').mkdir()
            (repo / 'src' / 'god.py').write_text('x = 1\n' * 1100, encoding='utf-8')
            subprocess.run(['git', '-C', str(repo), 'add', '-A'], check=True)
            subprocess.run(
                ['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'init'],
                check=True,
            )

            rep = env_audit.audit_repo(repo)
            self.assertTrue(rep['spine']['mixed_standards_in_agents'])
            self.assertFalse(rep['spine']['standards_separated'])
            self.assertTrue(any('Separate AGENTS.md' in r['action'] for r in rep['recommendations']))

            hs = env_audit.audit_hotspots(repo, days=30)
            self.assertTrue(hs['ok'])
            self.assertEqual(hs['oversized_count'], 1)
            self.assertEqual(hs['hotspots'][0]['path'], 'src/god.py')
            self.assertTrue(hs['hotspots'][0]['oversized'])

            cli = self.run_audit('--hotspots', '--json', str(repo))
            self.assertEqual(cli.returncode, 0, cli.stderr)
            cli_data = json.loads(cli.stdout)
            self.assertEqual(cli_data['hotspots'][0]['path'], 'src/god.py')


if __name__ == '__main__':
    unittest.main()
