"""Deterministic tests for the advisory Goal checkpoint evaluator (not a host smoke test)."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "delegrix" / "scripts" / "check_goal.py"
spec = importlib.util.spec_from_file_location("delegrix_goal_checkpoint", SCRIPT)
checkpoint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checkpoint)


def evidence(result="pytest: 14 passed", source="artifacts/test-output.txt"):
    return {"result": result, "source": source, "revision": "abc123", "environment": "linux-py313"}


def check(identifier="C1", *, status="passed", required=True, kind="test", **changes):
    item = {
        "id": identifier,
        "required": required,
        "acceptance_criterion": "The behavior passes the focused test.",
        "status": status,
        "kind": kind,
        "reason": "" if status == "passed" else "Focused test failed.",
        "next_action": "" if status == "passed" else "Fix the cause and rerun the test.",
        "evidence": evidence() if status == "passed" else None,
    }
    item.update(changes)
    return item


def record():
    return {
        "schema_version": 1,
        "goal": {"id": "G-1", "revision": "contract-1"},
        "subject": {"revision": "abc123", "environment": "linux-py313",
                    "description": "Integrated working-tree result at abc123", "integrated": True},
        "criteria": [check()],
        "gates": [{"id": "review", "required": True, "acceptance_criterion": "Independent review is complete.",
                   "status": "passed", "kind": "review", "reason": "", "next_action": "", "evidence": evidence("No material findings", "review.md")}],
        "holds": [],
        "repair_history": {"complete": True, "episodes": []},
    }


def attempt(identifier="R1", *, signature="UNIT_FAIL", progress="none", rerun="failed"):
    progress_data = {"kind": progress}
    if progress != "none":
        progress_data.update(reference="artifacts/diagnosis.txt", result="A new evidence-backed diagnosis changed the next action.")
    return {
        "id": identifier,
        "criterion_ids": ["C1"],
        "check_ids": ["unit"],
        "failure_signature": signature,
        "observed_failure": "Expected 200, observed 500.",
        "action": "Correct the request handler and rerun unit tests.",
        "progress": progress_data,
        "rerun_results": [{"check_id": "unit", "status": rerun,
                           "reference": "artifacts/unit-output.txt", "result": "Focused test output."}],
    }


def episode(*attempts, status="active", **extra):
    result = {"id": "E1", "status": status, "attempts": list(attempts)}
    if status == "resolved":
        result.update(resolution_reference="artifacts/unit-output.txt", resolution_result="The fixed regression test passed.")
    result.update(extra)
    return result


class GoalCheckpointScenarios(unittest.TestCase):
    def test_all_current_required_checks_with_evidence_are_eligible_not_closed(self):
        result = checkpoint.evaluate(record())
        self.assertEqual(result["assessment"], "eligible_to_close")
        self.assertTrue(result["closure_eligible"])
        self.assertEqual(result["native_goal_action"], "not_performed")
        self.assertFalse(result["evidence_independently_verified"])

    def test_failed_mandatory_check_blocks_and_names_criterion_and_action(self):
        value = record()
        value["criteria"] = [check(status="failed", kind="implementation")]
        result = checkpoint.evaluate(value)
        self.assertFalse(result["closure_eligible"])
        blocker = result["blockers"][0]
        self.assertEqual(blocker["check_id"], "C1")
        self.assertEqual(blocker["acceptance_criterion"], value["criteria"][0]["acceptance_criterion"])
        self.assertIn("rerun", blocker["next_action"])

    def test_successful_self_repair_and_observed_rerun_can_be_eligible(self):
        value = record()
        repair = attempt(progress="resolved", rerun="passed")
        value["repair_history"]["episodes"] = [episode(repair, status="resolved")]
        result = checkpoint.evaluate(value)
        self.assertTrue(result["closure_eligible"])
        self.assertEqual(result["repair_history"]["attempt_count"], 1)

    def test_repeated_failure_without_progress_stops_repair_loop(self):
        value = record()
        value["criteria"] = [check(status="failed")]
        value["repair_history"]["episodes"] = [episode(attempt("R1"), attempt("R2"))]
        result = checkpoint.evaluate(value)
        self.assertFalse(result["closure_eligible"])
        self.assertIn("REPEATED_FAILURE_WITHOUT_PROGRESS", result["repair_history"]["stop_reasons"])
        self.assertIn("repair_budget", [blocker["check_type"] for blocker in result["blockers"]])

    def test_multiple_independent_blocking_checks_are_all_reported(self):
        value = record()
        value["criteria"] = [check("C1", status="failed"),
                              check("C2", status="blocked", kind="tool", reason="Native checker is unavailable.", next_action="Restore checker access.")]
        result = checkpoint.evaluate(value)
        blockers = [b["check_id"] for b in result["blockers"] if b["check_type"] == "criterion"]
        self.assertEqual(blockers, ["C1", "C2"])
        self.assertEqual(len(result["required_actions"]), 2)

    def test_external_blocker_is_distinct_from_implementation_failure(self):
        value = record()
        value["criteria"] = [check("C1", status="blocked", kind="external",
                                   reason="Required external service is unavailable.",
                                   next_action="Retry when the service is restored.")]
        result = checkpoint.evaluate(value)
        self.assertEqual(result["blockers"][0]["kind"], "external")
        self.assertFalse(result["closure_eligible"])
        self.assertEqual(result["repair_history"]["repair_eligible_criterion_ids"], [])
        self.assertFalse(result["repair_history"]["repair_allowed"])

    def test_interruption_with_unreconciled_history_fails_closed(self):
        value = record()
        value["repair_history"]["complete"] = False
        result = checkpoint.evaluate(value)
        self.assertEqual(result["assessment"], "invalid_record")
        self.assertFalse(result["closure_eligible"])

    def test_premature_completion_claim_never_performs_native_close(self):
        value = record()
        value["criteria"] = [check(status="pending", reason="Required test has not run.",
                                   next_action="Run the required test.", evidence=None)]
        value["requested_native_completion"] = True  # A claim/request cannot override evidence.
        result = checkpoint.evaluate(value)
        self.assertFalse(result["closure_eligible"])
        self.assertEqual(result["native_goal_action"], "not_performed")

    def test_stale_evidence_is_not_a_pass_for_current_subject(self):
        value = record()
        value["criteria"][0]["evidence"]["revision"] = "old-sha"
        result = checkpoint.evaluate(value)
        self.assertEqual(result["criteria"][0]["status"], "stale")
        self.assertFalse(result["closure_eligible"])

    def test_valid_historical_exhaustion_does_not_veto_currently_passing_result(self):
        value = record()
        old = attempt("R1", rerun="passed")
        value["repair_history"].update(per_episode_limit=2, per_goal_limit=2)
        value["repair_history"]["episodes"] = [episode(old, attempt("R2", rerun="passed"), status="resolved")]
        result = checkpoint.evaluate(value)
        self.assertTrue(result["closure_eligible"])
        self.assertEqual(result["repair_history"]["exhausted_episodes"], ["E1"])
        self.assertFalse(result["repair_history"]["repair_allowed"])

    def test_resolved_old_episode_at_its_cap_does_not_stop_an_independent_repair(self):
        value = record()
        value["criteria"] = [check("C1", status="failed")]
        old_a = attempt("R1", rerun="failed")
        old_a["criterion_ids"] = ["C2"]
        old_b = attempt("R2", rerun="passed")
        old_b["criterion_ids"] = ["C2"]
        value["superseded_criterion_ids"] = ["C2"]
        value["repair_history"].update(per_episode_limit=2, per_goal_limit=4)
        value["repair_history"]["episodes"] = [episode(old_a, old_b, status="resolved")]
        result = checkpoint.evaluate(value)
        self.assertFalse(result["closure_eligible"])
        self.assertEqual(result["repair_history"]["stop_reasons"], [])
        self.assertEqual(result["repair_history"]["repair_eligible_criterion_ids"], ["C1"])
        self.assertTrue(result["repair_history"]["repair_allowed"])

    def test_a_b_a_recurrence_without_observed_progress_stops(self):
        value = record()
        value["criteria"] = [check("C1", status="failed")]
        one = attempt("R1", signature="FAIL_A", rerun="failed")
        two = attempt("R2", signature="FAIL_B", rerun="failed")
        three = attempt("R3", signature="FAIL_A", rerun="failed")
        value["repair_history"].update(per_episode_limit=4, per_goal_limit=4,
                                       limit_override_authorized=True, limit_override_reference="fixture: approval")
        value["repair_history"]["episodes"] = [episode(one, two, three)]
        result = checkpoint.evaluate(value)
        self.assertIn("REPEATED_FAILURE_WITHOUT_PROGRESS", result["repair_history"]["stop_reasons"])

    def test_new_attempt_without_rerun_invalidates_earlier_passing_rerun(self):
        value = record()
        first = attempt("R1", rerun="passed")
        second = attempt("R2", rerun="passed")
        second["rerun_results"] = []
        value["repair_history"]["episodes"] = [episode(first, second, status="resolved")]
        result = checkpoint.evaluate(value)
        self.assertEqual(result["assessment"], "invalid_record")
        self.assertFalse(result["closure_eligible"])

    def test_superseded_criterion_history_is_preserved_without_blocking_new_contract(self):
        value = record()
        value["criteria"] = [check("C2")]
        value["superseded_criterion_ids"] = ["C1"]
        old = attempt("R1", rerun="failed")
        value["repair_history"]["episodes"] = [episode(old, status="active")]
        result = checkpoint.evaluate(value)
        self.assertTrue(result["closure_eligible"])
        self.assertEqual(result["superseded_criterion_ids"], ["C1"])
        self.assertEqual(result["repair_history"]["episodes"][0]["status"], "superseded")
        self.assertEqual(result["repair_history"]["attempt_count"], 1)

    def test_stale_pass_replaces_success_reason_and_exposes_evidence_scope(self):
        value = record()
        value["criteria"][0]["evidence"]["environment"] = "windows-node20"
        result = checkpoint.evaluate(value)
        stale = result["criteria"][0]
        self.assertEqual(stale["status"], "stale")
        self.assertIn("different environment", stale["reason"])
        self.assertIn("Rerun", stale["next_action"])
        self.assertEqual(stale["evidence"]["environment"], "windows-node20")
        self.assertEqual(stale["evidence"]["result"], "pytest: 14 passed")

    def test_unhashable_input_is_reported_as_invalid_instead_of_crashing(self):
        value = record()
        value["criteria"][0]["status"] = []
        self.assertEqual(checkpoint.evaluate(value)["assessment"], "invalid_record")

    def test_missing_explicit_containers_or_malformed_history_deny_closure(self):
        for field in ("gates", "holds", "repair_history"):
            value = record()
            del value[field]
            with self.subTest(field=field):
                result = checkpoint.evaluate(value)
                self.assertEqual(result["assessment"], "invalid_record")
                self.assertFalse(result["closure_eligible"])
        value = record()
        value["repair_history"]["episodes"] = [{"id": "E1", "status": "resolved", "attempts": []}]
        result = checkpoint.evaluate(value)
        self.assertEqual(result["assessment"], "invalid_record")

    def test_cli_prints_json_without_mutating_source_record(self):
        value = record()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint.json"
            original = json.dumps(value, sort_keys=True)
            path.write_text(original, encoding="utf-8")
            completed = subprocess.run([sys.executable, str(SCRIPT), str(path)],
                                       capture_output=True, text=True, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue(json.loads(completed.stdout)["closure_eligible"])
            self.assertEqual(path.read_text(encoding="utf-8"), original)
            value["criteria"] = [check("C1", status="blocked", kind="external",
                                       reason="Сервис недоступен.", next_action="Дождаться восстановления.")]
            path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            completed = subprocess.run([sys.executable, str(SCRIPT), str(path)],
                                       capture_output=True, text=True, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("\\u0421", completed.stdout)


if __name__ == "__main__":
    unittest.main()
