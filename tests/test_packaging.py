"""Validate the shipped Skill and its optional integrations (static evidence only)."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "delegrix"


class PackageContract(unittest.TestCase):
    def test_static_validator(self):
        result = subprocess.run([sys.executable, str(SKILL / "scripts" / "validate.py")],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_integration_docs_ship(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        integration = (SKILL / "references" / "integration-workflows.md").read_text(encoding="utf-8")
        for fragment in ("ForgeGuard", "ForgeScope", "AGENTS.md", "authorization", "integration-workflows.md"):
            self.assertIn(fragment, skill + integration)
        self.assertIn("analysis-only", integration)
        self.assertIn("unverified declaration", integration)

    def test_default_auto_activation_and_task_goal_contract(self):
        skill = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
        guide = (SKILL / 'references' / 'integration-workflows.md').read_text(encoding='utf-8')
        goal = (SKILL / 'assets' / 'task-goal.md').read_text(encoding='utf-8')
        for token in ('ForgeGuard first', 'ForgeScope', 'Goal', 'host-activated',
                      'instructions-loaded', 'unavailable'):
            self.assertIn(token, skill + guide)
        self.assertLess(skill.index('**ForgeGuard first**'), skill.index('**Create or reuse a Goal'))
        self.assertLess(skill.index('**Create or reuse a Goal'), skill.index('**ForgeScope next**'))
        for token in ('Outcome:', 'Target:', 'Success criteria:', 'Evidence:',
                      'In scope:', 'Out of scope:', 'Stop / escalate:'):
            self.assertIn(token, goal)
        self.assertIn('Never create a separate task', goal)
        self.assertIn('does not grant permission', goal)

    def test_goal_architecture_contract_ships(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        contract = (SKILL / "references" / "goal-architecture.md").read_text(encoding="utf-8")
        goal = (SKILL / "assets" / "task-goal.md").read_text(encoding="utf-8")
        self.assertIn("references/goal-architecture.md", skill)
        self.assertIn("../references/goal-architecture.md", goal)
        for fragment in ("Compatible active native goal", "Conflicting active goal",
                         "no usable native goal API", "ForgeGuard unavailable",
                         "do not create native goal state", "one authoritative representation",
                         "Apache-2.0"):
            self.assertIn(fragment, contract)

    def test_goal_v2_guidance_ships_and_is_routed(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        architecture = (SKILL / "references" / "goal-architecture.md").read_text(encoding="utf-8")
        definition = (SKILL / "references" / "goal-definition.md").read_text(encoding="utf-8")
        lifecycle = (SKILL / "references" / "goal-lifecycle.md").read_text(encoding="utf-8")
        evaluation = (SKILL / "references" / "goal-evaluation.md").read_text(encoding="utf-8")
        template = (SKILL / "assets" / "task-goal.md").read_text(encoding="utf-8")
        for name in ("goal-definition.md", "goal-lifecycle.md", "goal-evaluation.md"):
            self.assertIn("references/" + name, skill)
            self.assertIn(name, architecture)
            self.assertIn("../references/" + name, template)
        for fragment in ("Explicit goal-backed intent", "inspection error", "never blindly repeat creation",
                         "materially conflicting", "not a second authority"):
            self.assertIn(fragment, definition)
        for fragment in ("pending:", "passed:", "failed:", "blocked:", "stale:",
                         "invalidate affected previous evidence", "dirty worktree"):
            self.assertIn(fragment, lifecycle)
        for fragment in ("every mandatory criterion", "do not report completed",
                         "native completion cannot be confirmed", "not a test result"):
            self.assertIn(fragment, evaluation)

    def test_goal_regression_scenarios_ship_with_stable_ids(self):
        import re

        guide = SKILL / "references" / "goal-regression-scenarios.md"
        evaluation = (SKILL / "references" / "goal-evaluation.md").read_text(encoding="utf-8")
        self.assertIn(f"]({guide.name})", evaluation)
        self.assertTrue(guide.is_file(), "manual regression scenarios must ship")
        ids = re.findall(r"(?m)^\| (GI-\d{3}) \|", guide.read_text(encoding="utf-8"))
        self.assertEqual(len(ids), len(set(ids)), "scenario IDs must be unique")
        self.assertTrue({f"GI-{n:03}" for n in range(1, 10)}.issubset(ids))

    def test_goal_automation_guide_and_routing_ship(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        guide_path = SKILL / "references" / "goal-automation.md"
        self.assertIn("references/goal-automation.md", skill)
        self.assertTrue(guide_path.is_file(), "automatic Goal guidance must ship")
        guide = guide_path.read_text(encoding="utf-8")
        self.assertIn("](goal-lifecycle.md#reconcile-native-updates)", guide)
        self.assertIn("](goal-evaluation.md#completion-gate)", guide)
        self.assertIn("## Manual acceptance scenarios", guide)

    def test_goal_decomposition_routing(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        guide = (SKILL / "references" / "goal-decomposition.md").read_text(encoding="utf-8")
        self.assertIn("references/goal-decomposition.md", skill)
        self.assertIn("assets/goal-preflight-example.json", skill)
        for fragment in ("never an independent authoritative goal", "dependency-ready waves",
                         "schema version 1 remains supported", "not completion or permission"):
            self.assertIn(fragment, guide)
        for name in ("worker-brief.md", "handoff.md"):
            self.assertIn("criterion IDs", (SKILL / "assets" / name).read_text(encoding="utf-8"))

    def test_engsense_integration_is_conditional(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        guide = (SKILL / "references" / "engsense-interop.md").read_text(encoding="utf-8")
        workflow = (SKILL / "references" / "integration-workflows.md").read_text(encoding="utf-8")
        self.assertIn("references/engsense-interop.md", skill)
        self.assertIn("engsense-interop.md", workflow)
        for fragment in ("not-needed", "host-activated", "instructions-loaded",
                         "unavailable", "Avoid recursive Skill invocation",
                         "Never auto-install", "downgrade mandatory criteria",
                         "research-gated source-specific lenses",
                         "not proof of implementation"):
            self.assertIn(fragment, guide)
        self.assertLess(skill.index("**ForgeGuard first**"), skill.index("**Create or reuse a Goal"))
        self.assertLess(skill.index("**Create or reuse a Goal"), skill.index("**ForgeScope next**"))

    def test_goal_recovery_contract(self):
        guide = (ROOT / "skills/delegrix/references/goal-recovery.md").read_text(encoding="utf-8")
        for fragment in (
            "at most two repair attempts per episode and four across the current goal",
            "does not reset the episode",
            "a previous failure state recurs (oscillation)",
            "revoked authorization",
            "invalidate evidence affected by that change",
            "do not label the implementer's self-review independent",
            "leave that gate unmet",
            "not live execution evidence",
            "not a token budget",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, guide)
        for name in (
            "SKILL.md",
            "references/goal-lifecycle.md",
            "references/goal-evaluation.md",
            "references/goal-architecture.md",
            "references/dispatch-integration.md",
            "references/integration-workflows.md",
        ):
            with self.subTest(name=name):
                self.assertIn("goal-recovery.md", (ROOT / "skills/delegrix" / name).read_text(encoding="utf-8"))

    def test_release_version_coherence(self):
        import json
        import re

        version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        source = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        cli = (ROOT / "bin/delegrix.js").read_text(encoding="utf-8")
        self.assertRegex(version, r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
        self.assertRegex(source, rf"""(?m)^\s*version:\s*(['"]?){re.escape(version)}\1\s*$""")
        self.assertRegex(cli, rf"""const VERSION = (['"]){re.escape(version)}\1;""")
        self.assertTrue((ROOT / "docs" / "releases" / f"v{version}.md").is_file())

    def test_bundled_preflight_example(self):
        import json
        spec = importlib.util.spec_from_file_location("delegrix_example_check", SKILL / "scripts" / "check_plan.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        plan = json.loads((SKILL / "assets" / "preflight-example.json").read_text(encoding="utf-8"))
        self.assertEqual(mod.evaluate(plan), [])


if __name__ == "__main__":
    unittest.main()
