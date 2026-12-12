"""Conditional updates and readback on a simulated native Goal host."""

import json
import subprocess
import sys

from skills.delegrix.scripts import persistent
from skills.delegrix.scripts.persistent_store import Conflict
from tests.persistent_support import (
    ROOT,
    Scenario,
    event,
    proof,
    sample,
    with_plan,
)


class NativeReadback(Scenario):
    def test_late_close_for_previous_revision_cannot_close_newer_requirements(self):
        self.begin(native=True)
        self.passed()
        self.host.timeout = "before"
        self.do("complete")
        request = self.state["native"]["pending"]
        self.do("revise", reference="Additional regression", recheck=["C1"])
        self.host.goal.update(last_request_id=request["request_id"], version="v2", status="completed")
        self.do("recover")
        self.assertEqual(self.state["checkpoint"]["goal"]["revision"], "2")
        self.assertEqual(self.state["native"]["status"], "completed")
        self.assertEqual(self.state["status"], "blocked")
        self.assertEqual(self.state["remaining_checks"], ["C1", "review"])
        self.assertEqual(self.host.calls.count("update_goal"), 1)

    def test_paused_requirement_update_waits_for_authorized_sync(self):
        self.begin(native=True)
        self.do("pause")
        self.do("revise", reference="Changed tests", recheck=["C1"])
        self.assertEqual(self.state["status"], "paused")
        self.assertTrue(self.state["native"]["unsynced"])
        self.assertNotIn("update_goal", self.host.calls)
        self.do("resume")
        self.do("sync")
        self.assertEqual(self.host.goal["revision"], "2")

    def test_crash_after_native_commit_is_reconciled_without_another_write(self):
        self.begin(native=True)
        self.passed()
        request = event(self.state, "complete")
        response = self.path.parent / "native.json"
        child = """
import json, os, sys
from pathlib import Path
from tests.persistent_support import SimulatedHost, persistent
class Crash(SimulatedHost):
    def update_goal(self, request):
        super().update_goal(request)
        Path(sys.argv[2]).write_text(json.dumps(self.goal), encoding='utf-8')
        os._exit(51)
persistent.apply(sys.argv[1], json.load(sys.stdin), host=Crash())
"""
        result = subprocess.run([sys.executable, "-B", "-c", child, str(self.path), str(response)],
                                cwd=ROOT, input=json.dumps(request), capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 51, result.stderr)
        self.host.goal = json.loads(response.read_text(encoding="utf-8"))
        self.state = persistent.status(self.path)
        self.assertEqual(self.state["native"]["pending"]["request_id"], self.host.goal["last_request_id"])
        self.assertFalse(self.state["can_complete"])
        self.assertEqual(self.do("recover")["status"], "completed")
        self.assertNotIn("update_goal", self.host.calls)
        self.assertEqual(persistent.apply(self.path, request, host=self.host), self.state)

    def test_unreadable_native_state_blocks_dispatch_and_dynamic_permissions_block_closure(self):
        self.begin(with_plan(), native=True)
        self.host.caps["goal_read"] = False
        self.assertEqual(self.do("dispatch")["status"], "blocked")
        self.assertFalse(self.host.launches)
        self.host.caps["goal_read"] = True
        self.do("recover")
        self.do("take_over", task_id="unit", review="Local review", evidence=proof())
        self.passed()
        self.host.denied.add("goal_complete")
        self.assertEqual(self.do("complete")["status"], "blocked")
        self.assertNotIn("update_goal", self.host.calls)

    def test_missing_identity_never_creates_a_duplicate(self):
        self.host.caps.pop("goal_read")
        with self.assertRaises(Conflict):
            self.begin(native=True)
        self.assertFalse(self.path.exists())
        self.assertNotIn("update_goal", self.host.calls)

    def test_local_progress_keeps_identity_revision_and_native_objective(self):
        self.begin(native=True)
        self.passed("C1")
        self.do("complete")
        self.assertNotIn("update_goal", self.host.calls)
        self.assertEqual(self.state["checkpoint"]["goal"], sample()["checkpoint"]["goal"])
        self.assertEqual(self.host.goal["objective"], "Verify Delegrix tests")
        self.assertEqual(self.host.goal["version"], "v1")

    def test_conditional_revision_and_completion_with_timeout_and_readback(self):
        self.begin(native=True)
        self.host.timeout = "after"
        adjustment = event(self.state, "revise", reference="Check changed input", recheck=["C2"])
        self.state = persistent.apply(self.path, adjustment, host=self.host)
        self.assertEqual(self.host.calls[-3:], ["read_goal", "update_goal", "read_goal"])
        self.assertEqual(self.host.goal["revision"], "2")
        self.assertEqual(self.state["native"]["version"], "v2")
        self.assertEqual(self.host.goal["id"], "delegrix-tests")
        self.assertNotIn("repair_history", self.host.goal)
        self.assertEqual(persistent.apply(self.path, adjustment, host=self.host), self.state)
        for cid in ("C1", "C2", "review"):
            self.do("observe", check_id=cid, status="passed", evidence=proof(goal_revision="2"))
        close = event(self.state, "complete")
        self.do("complete")
        self.assertEqual(self.host.calls[-3:], ["read_goal", "update_goal", "read_goal"])
        self.assertEqual(self.state["status"], "completed")
        self.assertEqual(self.host.goal["status"], "completed")
        self.assertEqual(self.state["native"]["version"], "v3")
        self.assertEqual(persistent.apply(self.path, close, host=self.host), self.state)
        self.assertEqual(self.host.calls.count("update_goal"), 2)

    def test_timeout_before_result_requires_definitive_non_application_before_retry(self):
        self.begin(native=True)
        self.passed()
        self.host.timeout = "before"
        self.do("complete")
        self.assertEqual(self.host.calls[-2:], ["update_goal", "read_goal"])
        operation = self.state["native"]["pending"]["request_id"]
        self.host.timeout = None
        self.do("recover")
        self.do("complete")
        self.assertEqual(self.state["status"], "blocked")
        self.assertEqual(self.host.calls.count("update_goal"), 1)
        self.host.goal.update(rejected_request_id=operation)
        self.do("recover")
        self.assertIsNone(self.state["native"]["pending"])
        self.do("complete")
        self.assertEqual(self.host.calls.count("update_goal"), 2)
        self.assertEqual(self.state["status"], "completed")

    def test_unsupported_native_mutation_does_not_masquerade_as_success(self):
        self.begin(native=True)
        self.host.caps["goal_revise"] = False
        self.do("revise", reference="Review the new inputs", recheck=["C2"])
        self.assertEqual(self.state["checkpoint"]["goal"]["revision"], "2")
        self.assertEqual(self.host.goal["revision"], "1")
        self.assertTrue(self.state["native"]["unsynced"])
        self.assertEqual(self.do("complete")["status"], "blocked")
        self.assertNotIn("update_goal", self.host.calls)
        self.host.caps["goal_revise"] = True
        self.do("sync")
        self.assertFalse(self.state["native"]["unsynced"])
        self.host.caps["conditional_goal_update"] = False
        for cid in ("C1", "C2", "review"):
            self.do("observe", check_id=cid, status="passed", evidence=proof(goal_revision="2"))
        self.assertEqual(self.do("complete")["status"], "blocked")
        self.assertEqual(self.host.goal["status"], "active")
        self.assertEqual(self.host.calls.count("update_goal"), 1)

    def test_mismatched_identity_version_or_status_prevents_overwrite(self):
        self.begin(native=True)
        self.passed()
        original = self.host.goal
        for change in ({"version": "v2"}, {"objective": "different task"}, {"status": "completed"},
                       {"id": "other-goal"}, {"revision": "3"}):
            self.host.goal = dict(original, **change)
            self.assertEqual(self.do("complete")["status"], "blocked")
        self.assertNotIn("update_goal", self.host.calls)

    def test_proven_native_close_after_local_subject_drift_does_not_close_local_gate(self):
        self.begin(native=True)
        self.passed()
        self.host.timeout = "before"
        self.do("complete")
        request = self.state["native"]["pending"]
        self.host.goal.update(last_request_id=request["request_id"], version="v2", status="completed")
        self.do("recover", subject=dict(self.state["checkpoint"]["subject"], revision="new"))
        self.assertEqual(self.state["native"]["status"], "completed")
        self.assertEqual(self.state["status"], "blocked")
        self.assertFalse(self.state["can_complete"])
