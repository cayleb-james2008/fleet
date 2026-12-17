"""Tests for Proactive Idea Challenger & NLSpec Synthesizer (scripts/ideate.py)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from harness_runtime import signals as sig_rt  # noqa: E402
import ideate  # noqa: E402


class IdeateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "state"
        self.state.mkdir(parents=True)
        self.vault = self.state / "vault"
        (self.vault / "projects").mkdir(parents=True)
        (self.vault / "methods").mkdir(parents=True)
        (self.vault / "Home.md").write_text("# Vault\n", encoding="utf-8")
        (self.vault / "projects" / "fleet.md").write_text(
            "---\nname: fleet\npaths:\n  - ~/Work/projects/fleet\n---\n# Fleet\n\n"
            "## Now\n- Keep kernel under budget.\n\n"
            "## Next\n- Add signal factory clustering and follow-up checks.\n- Harden evolve skill scoring.\n",
            encoding="utf-8",
        )
        (self.vault / "methods" / "README.md").write_text(
            "| Area | Current pick | Next challenger |\n|---|---|---|\n"
            "| Self-improvement | Trust Pyramid | GEPA proposer |\n",
            encoding="utf-8",
        )
        sig_rt.ingest_signal(
            kind="friction",
            area="evolve",
            title="Evolve loop rejected 3 times in a row",
            severity=3,
            feasibility=0.85,
            state_root=self.state,
        )

    def test_challenge_offline_outputs_mutations_rubric_critic_and_enriched_nlspec(self):
        res1 = ideate.challenge_idea(
            "Auto-add a new prompt rule whenever a session fails",
            domain="fleet",
            live=False,
            state_root=self.state,
            vault_path=self.vault,
        )
        res2 = ideate.challenge_idea(
            "Auto-add a new prompt rule whenever a session fails",
            domain="fleet",
            live=False,
            state_root=self.state,
            vault_path=self.vault,
        )
        self.assertEqual(res1, res2)
        self.assertEqual(res1["mode"], "offline")
        self.assertGreaterEqual(len(res1["blind_spots"]), 2)
        self.assertEqual(len(res1["mutations"]), 3)
        self.assertEqual(
            {m["strategy"] for m in res1["mutations"]},
            {"subtraction_simplifier", "architectural_10x", "contrarian_sota"},
        )
        for m in res1["mutations"]:
            self.assertEqual(set(m["scores"]), set(ideate.RUBRIC_AXES))
            self.assertIn("critic_adjustment", m)
            self.assertIn("final_score", m)

        nlspec = res1["winner"]["nlspec"]
        for key in ("goal", "non_goals", "target_paths", "holdout_checks", "followup_check", "merge_danger", "tickets", "review_axes"):
            self.assertIn(key, nlspec)
        self.assertIn(nlspec["merge_danger"]["door_type"], ("1-way", "2-way"))
        self.assertIn(nlspec["merge_danger"]["blast_radius"], ("small", "medium", "large"))
        self.assertIn(nlspec["merge_danger"]["review_depth"], ("fast", "standard", "adversarial"))
        self.assertTrue(2 <= len(nlspec["tickets"]) <= 4)
        for t in nlspec["tickets"]:
            for tk in ("id", "title", "scope", "target_paths", "verify_cmd"):
                self.assertIn(tk, t)
        self.assertIn("spec_checks", nlspec["review_axes"])
        self.assertIn("standards_checks", nlspec["review_axes"])

    def test_merge_danger_rules_1way_and_large_blast_radius(self):
        md_auth = ideate.classify_merge_danger("Update auth token schema and publish gate", ["harness_runtime/mcp_server.py"])
        self.assertEqual(md_auth["door_type"], "1-way")
        self.assertEqual(md_auth["blast_radius"], "large")
        self.assertEqual(md_auth["review_depth"], "adversarial")

        md_small = ideate.classify_merge_danger("Format CLI help output", ["docs/help.md"])
        self.assertEqual(md_small["door_type"], "2-way")
        self.assertEqual(md_small["blast_radius"], "small")
        self.assertEqual(md_small["review_depth"], "fast")

    def test_propose_mines_signals_and_ingests_to_inbox(self):
        out = ideate.propose_specs(
            project="fleet",
            top=3,
            to_inbox=True,
            live=False,
            state_root=self.state,
            vault_path=self.vault,
        )
        self.assertEqual(len(out["proposals"]), 3)
        self.assertEqual(len(out["ingested_to_inbox"]), 3)
        for prop in out["proposals"]:
            self.assertIn("merge_danger", prop["nlspec"])
            self.assertTrue(2 <= len(prop["nlspec"]["tickets"]) <= 4)
            self.assertIn("review_axes", prop["nlspec"])

        inbox = sig_rt.rank_inbox(top_k=10, state_root=self.state)
        self.assertTrue(any(r["kind"] == "proactive_proposal" for r in inbox))

    def test_live_mode_defaults_to_session_model_and_supports_explicit_overrides(self):
        with self.assertRaises(ValueError):
            ideate._opencode_json_call("anthropic/claude-sonnet-4", "hi", {})

        seen_cmds = []

        def fake_default_run(cmd, **kwargs):
            seen_cmds.append(cmd)
            if len(seen_cmds) == 1:
                payload = {
                    "blind_spots": ["Missing follow-up verification"],
                    "mutations": [
                        {
                            "strategy": "architectural_10x",
                            "title": "Closed loop",
                            "thesis": "Auto loop",
                            "approach": "Wire signal to follow-up check with frozen eval.",
                            "scores": {"impact": 9, "leverage_per_effort": 8, "verifiability": 9, "novelty": 8, "risk_adjusted": 8},
                            "nlspec": {"goal": "Automate check loop"},
                        }
                    ],
                }
            else:
                payload = {"adjustments": {"architectural_10x": {"delta": 0.4, "notes": ["Strong holdout alignment"]}}}
            line = json.dumps({"type": "text", "part": {"text": "```json\n" + json.dumps(payload) + "\n```"}})
            return mock.Mock(returncode=0, stdout=line + "\n", stderr="")

        with mock.patch.object(ideate.shutil, "which", return_value="/usr/bin/opencode"), \
             mock.patch.object(ideate.subprocess, "run", side_effect=fake_default_run):
            res_default = ideate.challenge_idea("Improve evolve loop", domain="fleet", live=True, state_root=self.state, vault_path=self.vault)

        self.assertEqual(res_default["mode"], "live")
        self.assertTrue(all("-m" not in cmd for cmd in seen_cmds))
        self.assertEqual(res_default["models"], {"proposer": "session-default", "critic": "session-default"})

        seen_models = []

        def fake_run(cmd, **kwargs):
            m_idx = cmd.index("-m") + 1
            model = cmd[m_idx]
            seen_models.append(model)
            if model == "vendor/model-a":
                return mock.Mock(returncode=1, stdout="", stderr="429 quota limit reached")
            if model == "vendor/model-b":
                payload = {
                    "blind_spots": ["Missing follow-up verification"],
                    "mutations": [
                        {
                            "strategy": "architectural_10x",
                            "title": "Closed loop",
                            "thesis": "Auto loop",
                            "approach": "Wire signal to follow-up check with frozen eval.",
                            "scores": {"impact": 9, "leverage_per_effort": 8, "verifiability": 9, "novelty": 8, "risk_adjusted": 8},
                            "nlspec": {"goal": "Automate check loop"},
                        }
                    ],
                }
            else:
                payload = {
                    "adjustments": {
                        "architectural_10x": {"delta": 0.4, "notes": ["Strong holdout alignment"]},
                    }
                }
            line = json.dumps({"type": "text", "part": {"text": "```json\n" + json.dumps(payload) + "\n```"}})
            return mock.Mock(returncode=0, stdout=line + "\n", stderr="")

        with mock.patch.object(ideate.shutil, "which", return_value="/usr/bin/opencode"), \
             mock.patch.object(ideate.subprocess, "run", side_effect=fake_run):
            res = ideate.challenge_idea(
                "Improve evolve loop",
                domain="fleet",
                live=True,
                state_root=self.state,
                vault_path=self.vault,
                models=["vendor/model-a", "vendor/model-b"],
                critic_model="vendor/critic",
            )

        self.assertEqual(res["mode"], "live")
        self.assertEqual(seen_models, ["vendor/model-a", "vendor/model-b", "vendor/critic"])
        self.assertEqual(res["models"]["proposer"], "vendor/model-b")
        self.assertEqual(res["models"]["critic"], "vendor/critic")

    def test_cli_smoke(self):
        self.assertEqual(ideate.main(["--state", str(self.state), "challenge", "Harden verify", "--domain", "fleet", "--vault", str(self.vault), "--json"]), 0)
        self.assertEqual(ideate.main(["--state", str(self.state), "propose", "--project", "fleet", "--vault", str(self.vault), "--top", "2", "--json"]), 0)


if __name__ == "__main__":
    unittest.main()
