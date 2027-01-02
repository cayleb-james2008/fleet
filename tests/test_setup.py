"""Setup in a home that is not yours: every app is told, every setting that was there stays, and undo leaves no trace."""
import json, os, subprocess, sys, unittest
from base import Home, ROOT

SETTINGS = '''{
  // mine, with an address in it
  "$schema": "https://opencode.ai/config.json",
  "model": "x/y", // keep
  "mcp": {
    "servers": {
      // an older Fleet's tool server
      "fleet": {
        "type": "local",
        "command": ["python3", "/x/fleet/harness.py", "mcp"]
      },
      "other": { "type": "local", "command": ["o"] },
    }
  },
}
'''


class Setup(Home):
    def setUp(self):
        super().setUp(); stub = self.home / 'stub'; stub.mkdir(); self.calls = self.home / 'calls.log'
        for app in ('claude', 'codex', 'agy', 'opencode', 'freebuff-desktop'): f = stub / app; f.write_text(f'#!/bin/sh\necho "{app} $*" >> "{self.calls}"\n'); f.chmod(0o755)
        for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'XDG_RUNTIME_DIR', 'FLEET_VAULT', 'HARNESS_HOME'): os.environ.pop(name, None)
        os.environ['PATH'] = f'{stub}{os.pathsep}/usr/bin{os.pathsep}/bin'
        self.settings = self.home / '.config/opencode/opencode.jsonc'; self.settings.parent.mkdir(parents=True); self.settings.write_text(SETTINGS)
        skills = self.home / '.agents/skills'; (skills / 'theirs').mkdir(parents=True); (skills / 'theirs/SKILL.md').write_text('mine'); (skills / 'gone').symlink_to(ROOT / 'skills/gone')

    def fleet(self, *a):
        done = subprocess.run([sys.executable, str(ROOT / 'harness.py'), *a], capture_output=True, text=True, timeout=60); return done.returncode, done.stdout + done.stderr

    def files(self):
        skip = ('stub', 'calls.log', '.local/share/unified-agent-harness/install-backups', 'vault', '.local/share/unified-agent-harness/vault')
        return {str(p.relative_to(self.home)): (os.readlink(p) if p.is_symlink() else p.read_bytes()) for p in self.home.rglob('*') if (p.is_symlink() or p.is_file()) and not str(p.relative_to(self.home)).startswith(skip)}

    def test_in_and_out_again(self):
        before = self.files(); code, said = self.fleet('setup'); self.assertEqual(code, 0, said); shared = self.home / '.agents/AGENTS.md'
        self.assertIn('## Hard lines', shared.read_text())
        for page in ('.claude/CLAUDE.md', '.codex/AGENTS.md', '.gemini/config/AGENTS.md', '.config/opencode/AGENTS.md', '.AGENTS.md'): self.assertEqual((self.home / page).resolve(), shared.resolve())
        new = self.settings.read_text(); self.assertIn('// mine, with an address in it', new); self.assertIn('"model": "x/y", // keep', new); self.assertIn('"other"', new); self.assertIn('plugins/fleet-opencode', new); self.assertNotIn('harness.py', new)
        self.assertFalse((self.home / '.agents/skills/gone').is_symlink()); self.assertTrue((self.home / '.claude/skills/theirs').is_symlink())
        calls = self.calls.read_text()
        for call in ('claude plugin install fleet@fleet-local', 'codex plugin add fleet@fleet-local', 'agy plugin install'): self.assertIn(call, calls)
        backup = next((self.home / '.local/share/unified-agent-harness/install-backups').iterdir()); code, said = self.fleet('setup', '--restore', str(backup))
        self.assertEqual(code, 0, said); self.assertEqual(self.files(), before)

    def test_a_dry_run_and_a_second_run_change_nothing(self):
        before = self.files(); self.assertEqual(self.fleet('setup', '--dry-run')[0], 0); self.assertEqual(self.files(), before)
        self.fleet('setup'); once = self.files(); self.fleet('setup'); self.assertEqual(self.files(), once)

    def test_status_says_what_is_missing(self):
        code, said = self.fleet('status'); self.assertEqual(code, 1); self.assertIn('opencode: ', said); self.assertIn('not switched on', said)
        self.fleet('setup'); said = self.fleet('status')[1]; self.assertIn('opencode: live', said); self.assertIn('the hook: answers', said)

    def test_status_catches_stale_plugin_copy_and_missing_entrypoint(self):
        self.fleet('setup')
        # Antigravity copy matches version in plugin.json, but fleet/words.py drifted behind the checkout
        apps = self.use('install.apps')
        status = self.use('install.status')
        agy_plug = self.home / '.gemini/config/plugins/fleet'
        apps.bundle(agy_plug, without=('hooks', '.claude-plugin', '.codex-plugin'))
        self.assertIn('antigravity: live', self.fleet('status')[1])
        (agy_plug / 'fleet/words.py').write_text('# stale copy\n')
        code, said = self.fleet('status')
        self.assertEqual(code, 1); self.assertIn('antigravity: ', said); self.assertIn('behind', said)
        # Codex copy matches version but drifts on a bundled file
        codex_plug = self.home / '.codex/plugins/cache/fleet-local/fleet' / status.version()
        apps.bundle(codex_plug, without=('plugin.json',))
        self.assertIn('codex: live', self.fleet('status')[1])
        (codex_plug / 'fleet/look.py').write_text('# stale\n')
        code, said = self.fleet('status')
        self.assertEqual(code, 1); self.assertIn('codex: ', said); self.assertIn('behind', said)
        # OpenCode plugin with broken exports entrypoint (like the index.ts -> index.mjs outage)
        bad_plug = self.home / 'bad-oc-plugin'; bad_plug.mkdir()
        (bad_plug / 'package.json').write_text(json.dumps({'name': 'fleet-opencode', 'exports': {'.': './src/missing.mjs'}}))
        link = self.home / '.config/opencode/plugins/fleet-opencode'; link.unlink(); link.symlink_to(bad_plug)
        code, said = self.fleet('status')
        self.assertEqual(code, 1); self.assertIn('opencode: ', said); self.assertIn('entry', said)
        # Edge-case, traversal, and Node ESM package.json inputs
        outside = self.home / 'outside.mjs'; outside.write_text('export default {};\n')
        (bad_plug / 'src').mkdir(); (bad_plug / 'src/ok.mjs').write_text('export default {};\n')
        (bad_plug / 'src/unreadable.mjs').write_text('export default {};\n'); (bad_plug / 'src/unreadable.mjs').chmod(0o000)
        self.addCleanup(lambda: (bad_plug / 'src/unreadable.mjs').chmod(0o644) if (bad_plug / 'src/unreadable.mjs').exists() else None)
        (bad_plug / 'src/escape.mjs').symlink_to(outside)
        for payload in (
            '[]', 'null', '{bad json',
            '{"exports": {".": {"import": "./missing.mjs"}}}', '{"exports": {".": 123}}', '{"main": "a\\u0000b"}',
            '{"exports": {".": "src/ok.mjs"}}',
            '{"exports": {".": {"import": null, "default": "./src/ok.mjs"}}}',
            '{"exports": {".": {".": "./src/ok.mjs"}}}',
            '{"exports": {".": "./src/unreadable.mjs"}}',
            '{"exports": {".": "./src/escape.mjs"}}',
            '{"exports": {".": "./src/ok.mjs", "default": "./src/ok.mjs"}}',
            '{"exports": {".": "./src/../src/ok.mjs"}}',
            json.dumps({'exports': {'.': str(outside)}}),
            json.dumps({'exports': {'.': '../outside.mjs'}}),
            json.dumps({'main': str(outside)}),
            json.dumps({'main': '../outside.mjs'}),
        ):
            (bad_plug / 'package.json').write_text(payload)
            self.assertFalse(status.opencode_entry(bad_plug), payload)
        (bad_plug / 'package.json').write_bytes(b'\xff\xfe')
        self.assertFalse(status.opencode_entry(bad_plug))
        for ok_pkg in (
            {'exports': {'.': './src/ok.mjs'}},
            {'exports': {'.': ['./src/ok.mjs']}},
            {'exports': {'.': [None, './src/ok.mjs']}},
            {'exports': {'.': [{'import': None}, './src/ok.mjs']}},
            {'exports': {'.': {'import': './src/ok.mjs'}}},
            {'exports': {'.': {'import': {'default': './src/ok.mjs'}}}},
            {'exports': {'.': {'import': {'types': './src/ok.d.ts'}, 'default': './src/ok.mjs'}}},
        ):
            (bad_plug / 'package.json').write_text(json.dumps(ok_pkg))
            self.assertTrue(status.opencode_entry(bad_plug), ok_pkg)
        # Extra stale files in installed copies and stale OpenCode copies are caught
        (agy_plug / 'fleet/words.py').write_bytes((ROOT / 'fleet/words.py').read_bytes())
        self.assertIn('antigravity: live', self.fleet('status')[1])
        (agy_plug / 'fleet/extra_stale.py').write_text('# orphan\n')
        self.assertIn('antigravity: its plugin is behind', self.fleet('status')[1])
        oc_copy = self.home / 'oc-copy'; import shutil
        shutil.copytree(ROOT / 'opencode-plugin', oc_copy)
        (oc_copy / 'src/notes.mjs').write_text('// drifted\n')
        link.unlink(); link.symlink_to(oc_copy)
        self.assertIn('opencode: its plugin is behind', self.fleet('status')[1])

    def test_opencode_false_greens_and_bad_settings_handled_cleanly(self):
        self.fleet('setup')
        # Commented-out plugin, non-plugin substring, corrupt JSON, and empty jsonc+valid json never false-green
        for cfg_text in ('{\n  "plugins": [\n    // "fleet-opencode"\n  ]\n}\n', '{"note": "disabled fleet-opencode", "plugins": []}', '{ broken "fleet-opencode"', ''):
            self.settings.write_text(cfg_text)
            code, said = self.fleet('status')
            self.assertEqual(code, 1, cfg_text); self.assertNotIn('opencode: live', said, cfg_text)
        # Malformed opencode.json / mcp.json never crash setup or abort ~/.local/bin/fleet install
        (self.home / '.agents/mcp.json').write_text('[]')
        for bad_cfg in ('', '[]', 'null', '123', '"{}"', '{"plugins": null}', '{"plugins": 42}'):
            self.settings.write_text(bad_cfg)
            code, said = self.fleet('setup')
            self.assertEqual(code, 1, bad_cfg); self.assertIn('by hand', said, bad_cfg)
            self.assertTrue((self.home / '.local/bin/fleet').is_file())
        for ok_null_mcp in ('{"mcp": null}', '{"mcp": {"servers": null}}'):
            self.settings.write_text(ok_null_mcp)
            code, said = self.fleet('setup')
            self.assertEqual(code, 0, ok_null_mcp + said)
            self.assertIn('fleet-opencode', self.settings.read_text())
        # Non-UTF8 AGENTS.md and same-second setup re-runs succeed cleanly
        self.settings.write_text(SETTINGS)
        (self.home / '.agents/AGENTS.md').write_bytes(b'\xff\xfe\x80')
        self.assertEqual(self.fleet('setup')[0], 0)
        self.assertEqual(self.fleet('setup')[0], 0)

    def test_claude_reinstall_refreshes_cache_and_restore_preserves_install(self):
        apps = self.use('install.apps'); status = self.use('install.status')
        self.fleet('setup')
        claude_cache = self.home / '.claude/plugins/cache/fleet-local/fleet' / status.version()
        apps.bundle(claude_cache)
        (claude_cache / 'fleet/words.py').write_text('# stale\n')
        (self.home / '.claude/plugins/known_marketplaces.json').write_text('{"fleet-local": {}}')
        self.calls.write_text('')
        code, said = self.fleet('setup')
        self.assertEqual(code, 0, said)
        calls = self.calls.read_text()
        self.assertIn('claude plugin uninstall fleet@fleet-local', calls)
        self.assertIn('claude plugin install fleet@fleet-local', calls)
        # Second-run manifest must not record destructive uninstall undo for already-installed plugins
        backups = sorted((self.home / '.local/share/unified-agent-harness/install-backups').iterdir())
        manifest = json.loads((backups[-1] / 'manifest.json').read_text())
        undos = [' '.join(e['undo']) for e in manifest if e.get('op') == 'run']
        self.assertFalse(any('claude plugin uninstall' in u for u in undos), undos)
        # restore() passes stdin=DEVNULL and catches TimeoutExpired cleanly
        from unittest import mock
        journal = self.use('install.journal')
        bdir = self.home / 'b-timeout'; bdir.mkdir()
        (bdir / 'manifest.json').write_text(json.dumps([{'op': 'run', 'undo': ['false']}]))
        seen_kw = {}
        def fake_run(cmd, **kw):
            seen_kw.update(kw); raise subprocess.TimeoutExpired(cmd, 180)
        with mock.patch.object(journal.subprocess, 'run', side_effect=fake_run):
            rc = journal.restore(bdir, dry_run=False)
        self.assertEqual(rc, 1); self.assertEqual(seen_kw.get('stdin'), subprocess.DEVNULL)
        # Orphaned Claude cache / uninstalled installed_plugins.json never false-greens and setup refreshes cleanly
        apps.bundle(claude_cache)
        (self.home / '.claude/plugins/installed_plugins.json').write_text('{"version": 2, "plugins": {}}')
        (claude_cache / '.orphaned_at').write_text('2027-01-02\n')
        code, said = self.fleet('status')
        self.assertIn('claude: its plugin is not version', said)
        self.calls.write_text('')
        self.assertEqual(self.fleet('setup')[0], 0)
        self.assertNotIn('claude plugin uninstall', self.calls.read_text())
        # Disabled Claude & Antigravity plugins are reported; setup re-enables Antigravity
        apps.bundle(claude_cache)
        (self.home / '.claude/plugins/installed_plugins.json').write_text('{"version": 2, "plugins": {"fleet@fleet-local": [{}]}}')
        (claude_cache / '.orphaned_at').unlink(missing_ok=True)
        (self.home / '.claude/settings.json').write_text('{"enabledPlugins": {"fleet@fleet-local": false}}')
        (self.home / '.gemini/config/config.json').write_text('{"plugins": {"fleet": {"enabled": false}}}')
        apps.bundle(self.home / '.gemini/config/plugins/fleet', without=('hooks', '.claude-plugin', '.codex-plugin'))
        code, said = self.fleet('status')
        self.assertIn('claude: its plugin is disabled', said)
        self.assertIn('antigravity: its plugin is disabled', said)
        self.calls.write_text('')
        self.assertEqual(self.fleet('setup', '--apps', 'antigravity')[0], 0)
        self.assertIn('agy plugin enable fleet', self.calls.read_text())

    def test_status_resilient_to_custom_vault_unreadable_rules_and_readonly_state(self):
        # Vault with only rules/roblox.md (no screens.md) still passes status
        vault = self.home / 'custom-vault'
        (vault / 'rules').mkdir(parents=True)
        (vault / 'rules/roblox.md').write_text('when: roblox|luau\n# Roblox\n- Test in Studio.\n')
        os.environ['FLEET_VAULT'] = str(vault)
        self.fleet('setup')
        code, said = self.fleet('status')
        self.assertIn('the hook: answers; 1 rule pages by kind of work', said)
        # Unreadable vault/rules AND unreadable vault_root both report error (never 0 rule pages)
        (vault / 'rules').chmod(0o000)
        self.addCleanup(lambda: (vault / 'rules').chmod(0o755))
        code, said = self.fleet('status')
        self.assertEqual(code, 1); self.assertIn('could not read', said); self.assertNotIn('0 rule pages', said)
        (vault / 'rules').chmod(0o755)
        vault.chmod(0o000)
        self.addCleanup(lambda: vault.chmod(0o755))
        code, said = self.fleet('status')
        self.assertEqual(code, 1); self.assertIn('could not read', said); self.assertNotIn('0 rule pages', said)
        vault.chmod(0o755)
        # Stale status.json inside read-only state_dir/context falls back to fresh probe session
        ctx = self.home / '.local/share/unified-agent-harness/context'; ctx.mkdir(parents=True, exist_ok=True)
        (ctx / 'status.json').write_text('{"seen": ["topic:roblox"]}')
        ctx.chmod(0o555)
        self.addCleanup(lambda: ctx.chmod(0o755))
        _, said = self.fleet('status')
        self.assertIn('the hook: answers', said)
        # Antigravity hook also answers when state_dir/context is read-only
        ag = self.hook('prompt', 'antigravity', {'conversationId': 'ro-ag', 'lastUserInput': 'work on roblox', 'workspacePaths': [str(self.home)]})
        self.assertIn('Roblox', ag['injectSteps'][0]['systemMessage']['systemMessage'])
        # Unreadable owner.md refuses to overwrite AGENTS.md (never silently drops owner rules)
        (vault / 'rules/owner.md').write_text('# Owner\n- keep me\n')
        self.assertEqual(self.fleet('setup', '--apps', 'opencode')[0], 0)
        before_agents = (self.home / '.agents/AGENTS.md').read_text()
        (vault / 'rules/owner.md').chmod(0o000)
        self.addCleanup(lambda: (vault / 'rules/owner.md').chmod(0o644))
        self.assertEqual(self.fleet('setup', '--apps', 'opencode')[0], 1)
        self.assertEqual((self.home / '.agents/AGENTS.md').read_text(), before_agents)
        (vault / 'rules/owner.md').chmod(0o644)
        # Commented { and "plugins": [ + UTF-8 BOM in opencode.jsonc, ~ dedup, and chmod 000 setup fail cleanly
        apps = self.use('install.apps')
        self.settings.write_text('\ufeff// my config {v2}\n{\n  // "plugins": []\n  "model": "x/y"\n}\n')
        self.assertEqual(self.fleet('setup', '--apps', 'opencode')[0], 0)
        self.assertIn('fleet-opencode', self.settings.read_text())
        self.settings.write_text('{\n  "plugins": ["~/.config/opencode/plugins/fleet-opencode"]\n}\n')
        self.assertEqual(self.fleet('setup', '--apps', 'opencode')[0], 0)
        self.assertEqual(len(apps.plain(self.settings.read_text())['plugins']), 1)
        self.settings.chmod(0o000)
        self.addCleanup(lambda: self.settings.chmod(0o644))
        code, said = self.fleet('status')
        self.assertEqual(code, 1); self.assertIn('settings file cannot be read', said)
        self.assertEqual(self.fleet('setup', '--apps', 'opencode', '--dry-run')[0], 1)
        self.assertEqual(self.fleet('setup', '--apps', 'opencode')[0], 1)
        self.settings.chmod(0o644)
        # Empty dirs remaining in vault after --restore still allow fresh setup to re-seed Home.md
        empty_v = self.home / 'empty-dirs-vault'
        for sub in ('projects', 'runs', 'references', 'rules'): (empty_v / sub).mkdir(parents=True)
        os.environ['FLEET_VAULT'] = str(empty_v)
        self.assertEqual(self.fleet('setup', '--apps', 'opencode')[0], 0)
        self.assertTrue((empty_v / 'Home.md').is_file())

    def test_settings_that_cannot_be_read_are_left_alone(self):
        self.settings.write_text('{ "model": '); code, said = self.fleet('setup'); self.assertEqual(code, 1); self.assertIn('by hand', said); self.assertEqual(self.settings.read_text(), '{ "model": ')


if __name__ == '__main__': unittest.main()