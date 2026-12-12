"""Local checkpoints, process recovery and bounded repair."""

import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from skills.delegrix.scripts import persistent
from skills.delegrix.scripts.persistent_store import Conflict
from tests.persistent_support import (
    SKILL,
    Scenario,
    event,
    proof,
    sample,
    with_plan,
)


class LocalRecovery(Scenario):
    def test_v1_revision_labels_are_preserved_during_progress_and_advanced_on_change(self):
        data = sample()
        data["checkpoint"]["goal"]["revision"] = "contract-9"
        self.begin(data)
        self.do("observe", check_id="C1", status="passed", evidence=proof(goal_revision="contract-9"))
        self.assertEqual(self.state["checkpoint"]["goal"]["revision"], "contract-9")
        self.do("revise", reference="Check variant", recheck=["C1"])
        self.assertEqual(self.state["checkpoint"]["goal"]["revision"], "contract-10")

    def test_import_of_an_old_contract_or_subject_demotes_a_claimed_pass(self):
        data = sample()
        first, second = data["checkpoint"]["criteria"]
        first.update(status="passed", evidence=proof(goal_revision="0"))
        second.update(status="passed", evidence=proof(revision="old-dirty-tree"))
        self.begin(data)
        self.assertEqual([c["status"] for c in self.state["checkpoint"]["criteria"]], ["stale", "stale"])
        self.assertFalse(self.do("complete")["can_complete"])

    def test_opt_in_only_and_no_implicit_creation(self):
        self.cli("status", code=2)
        self.cli("apply", {}, code=2)
        self.assertFalse(self.path.exists())
        self.begin()
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        before = self.path.read_bytes()
        self.cli("start", sample(), code=2)
        self.cli("status")
        self.assertEqual(self.path.read_bytes(), before)

    def test_process_restart_keeps_confirmed_work_and_pause(self):
        data = sample()
        state = self.cli("start", data)
        passed = event(state, "observe", check_id="C1", status="passed", evidence=proof())
        state = self.cli("apply", passed)
        state = self.cli("apply", event(state, "pause"))
        recovered = self.cli("apply", event(state, "recover"))
        self.assertEqual(recovered["status"], "paused")
        self.assertIsNone(recovered["next_check"])
        self.cli("apply", event(recovered, "complete"), code=2)
        resumed = self.cli("apply", event(recovered, "resume"))
        self.assertEqual(resumed["checkpoint"]["goal"], data["checkpoint"]["goal"])
        self.assertEqual(resumed["policy"], data["policy"])
        self.assertEqual(resumed["next_check"], "C2")
        self.assertEqual(resumed["remaining_checks"], ["C2", "review"])
        self.assertEqual(self.cli("apply", passed), resumed)
        self.assertEqual(resumed["checkpoint"]["criteria"][0]["evidence"], proof())

    def test_checkpoint_evaluator_v1_round_trip(self):
        data = sample()
        data["checkpoint"] = json.loads((SKILL / "assets/goal-checkpoint-example.json").read_text())
        state = self.begin(data)
        self.do("recover")
        self.assertEqual(state["checkpoint"], self.state["checkpoint"])
        self.assertEqual(self.state["assessment"]["repair_history"]["attempt_count"], 1)
        self.assertEqual(self.state["status"], "blocked")
        self.assertFalse(self.do("complete")["can_complete"])

    def test_wrong_goal_revision_conflicting_replay_and_stale_writer(self):
        old = self.begin()
        change = event(old, "observe", check_id="C1", status="passed", evidence=proof())
        self.passed("C1")
        self.assertEqual(persistent.apply(self.path, change), self.state)
        for data in (dict(change, check_id="C2"), event(old, "pause"),
                     event(self.state, "pause", goal_id="other"), event(self.state, "pause", revision="2"),
                     dict(event(self.state, "pause"), version=True)):
            with self.subTest(data=data), self.assertRaises(Conflict):
                persistent.apply(self.path, data)
        self.assertEqual(self.state, persistent.status(self.path))

    def test_concurrent_updates_compare_and_swap(self):
        state = self.begin()

        def update(cid):
            try:
                persistent.apply(self.path, event(state, "observe", id=cid, check_id=cid,
                                                  status="passed", evidence=proof()))
                return True
            except Conflict:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(update, ["C1", "C2"]), [True, False])
        current = persistent.status(self.path)
        self.assertEqual(current["version"], 1)
        self.assertEqual(len(current["remaining_checks"]), 2)

    def test_corruption_does_not_recreate_or_roll_back(self):
        self.begin()
        self.passed("C1")
        db = sqlite3.connect(self.path)
        db.execute("UPDATE checkpoints SET snapshot = '{}' WHERE version = 1")
        db.commit()
        db.close()
        with self.assertRaisesRegex(Conflict, "corrupt"):
            persistent.status(self.path)
        self.cli("start", sample(), code=2)

    def test_sqlite_recovers_after_process_exit_during_uncommitted_page_flush(self):
        self.begin()
        self.passed("C1")
        self.do("pause")
        child = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute("PRAGMA cache_size=3")
db.execute("PRAGMA cache_spill=ON")
db.execute("BEGIN IMMEDIATE")
db.execute("UPDATE checkpoints SET snapshot=zeroblob(2000000) WHERE version=2")
os._exit(91)
"""
        result = subprocess.run([sys.executable, "-B", "-c", child, str(self.path)],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 91, result.stderr)
        self.assertEqual(self.cli("status"), self.state)
        self.assertEqual(self.do("resume")["next_check"], "C2")

    def test_required_checks_approval_hold_and_terminal_guard(self):
        data = sample()
        data["checkpoint"]["gates"].append(dict(data["checkpoint"]["gates"][0],
                                                id="approval", kind="authorization"))
        self.begin(data)
        self.passed("C1", "C2")
        self.assertFalse(self.do("complete")["can_complete"])
        self.passed("review")
        self.assertEqual(self.do("complete")["remaining_checks"], ["approval"])
        self.passed("approval")
        self.do("block", hold=dict(id="scope", kind="authorization", reason="Check consent",
                                   next_action="Reconcile the grant."))
        self.assertEqual(self.do("complete")["status"], "blocked")
        self.do("unblock", hold_id="scope", resolution="Confirmed scope")
        self.assertTrue(self.state["can_complete"])
        self.assertEqual(self.do("complete")["status"], "completed")
        self.assertIsNone(self.state["native"])
        self.assertEqual(self.host.calls, [])
        for action in ("resume", "pause", "cancel", "complete"):
            with self.assertRaises(Conflict):
                self.do(action)

    def test_subject_and_environment_drift_persist_even_on_premature_close(self):
        self.begin()
        self.passed()
        old = self.state["checkpoint"]["subject"]
        changed = dict(old, revision="tree-with-dirty-diff")
        current = self.do("complete", subject=changed)
        self.assertFalse(current["can_complete"])
        self.assertEqual(current["remaining_checks"], ["C1", "C2", "review"])
        self.assertEqual(current["checkpoint"]["criteria"][0]["evidence"], proof())
        with self.assertRaises(Conflict):
            self.passed("C1")
        self.do("observe", check_id="C1", status="passed", evidence=proof(revision=changed["revision"]))
        self.do("recover", subject=dict(changed, environment="different Python"))
        self.assertEqual(self.state["checkpoint"]["criteria"][0]["status"], "stale")

    def test_revise_retains_unaffected_evidence_and_cannot_relax_the_contract(self):
        self.begin()
        self.passed()
        new = {"id": "C3", "required": True, "acceptance_criterion": "Check the npm package."}
        self.do("revise", reference="New user request", recheck=["C2"], add_criteria=[new])
        current = self.state["checkpoint"]
        self.assertEqual(current["goal"], {"id": "delegrix-tests", "revision": "2"})
        self.assertEqual([(c["id"], c["status"]) for c in current["criteria"]],
                         [("C1", "passed"), ("C2", "stale"), ("C3", "pending")])
        self.assertEqual(current["gates"][0]["status"], "stale")
        for changes in ({"add_criteria": [dict(new, id="C2", required=False)]},
                        {"remove": ["C2"]}, {"policy": {}}, {"add_gates": [dict(new, id="review")]}):
            with self.assertRaises(Conflict):
                self.do("revise", reference="Try weakening", **changes)
        with self.assertRaises(Conflict):
            self.passed("C2")
        for cid in ("C2", "C3", "review"):
            self.do("observe", check_id=cid, status="passed", evidence=proof(goal_revision="2"))
        self.assertEqual(self.do("complete")["status"], "completed")

    def test_reject_invalid_history_and_missing_evidence(self):
        data = sample()
        data["checkpoint"]["repair_history"]["complete"] = False
        with self.assertRaises(Conflict):
            self.begin(data)
        self.begin()
        for obs in ({}, dict(proof(), result=""), dict(proof(), environment="old"), dict(proof(), goal_id="other")):
            with self.assertRaises(Conflict):
                self.do("observe", check_id="C1", status="passed", evidence=obs)
        self.assertFalse(self.do("complete")["can_complete"])


class RepairRecovery(Scenario):
    def fail_check(self, cid="C1"):
        self.do("observe", check_id=cid, status="failed", evidence=dict(proof(), result="assertion failed"),
                reason="Observed an assertion failure.", next_action="Isolate the cause.")

    def attempt(self, attempt_id="A1", episode_id="unit", cid="C1", **params):
        return self.do("start_repair", episode_id=episode_id, attempt={
            "id": attempt_id, "criterion_ids": [cid], "check_ids": [cid], "action": "Correct the fixture.",
            "observed_failure": "The fixture omitted a case.", "failure_signature": "fixture-" + cid
        }, **params)

    def finish(self, progress="resolved", attempt_id="A1", episode_id="unit", cid="C1"):
        progress_data = {"kind": progress}
        if progress != "none":
            progress_data.update(reference=attempt_id + ".log", result="New cause isolated or resolved.")
        rerun = {"check_id": cid, "reference": attempt_id + ".log", "result": "Test output.",
                 "status": "passed" if progress == "resolved" else "failed"}
        return self.do("finish_repair", attempt_id=attempt_id, episode_id=episode_id,
                       progress=progress_data, rerun_results=[rerun])

    def test_interrupted_attempt_counts_and_no_progress_stops_even_after_rename(self):
        self.begin()
        self.fail_check()
        self.attempt()
        self.do("recover")
        with self.assertRaisesRegex(Conflict, "interrupted"):
            self.attempt("A2")
        self.finish(progress="none")
        self.do("recover")
        for name in ("unit", "renamed"):
            with self.assertRaises(Conflict):
                self.attempt("A2", name)
        history = self.state["assessment"]["repair_history"]
        self.assertEqual(history["attempt_count"], 1)
        self.assertEqual(history["blocked_episodes"], ["unit"])
        self.passed()
        self.assertFalse(self.do("complete")["can_complete"])
        self.do("resolve_repair", attempt_id="A1", episode_id="unit",
                progress={"kind": "resolved", "reference": "review", "result": "Verified current fixture"},
                rerun_results=[{"check_id": "C1", "reference": "new.log", "result": "pass", "status": "passed"}])
        self.assertTrue(self.state["can_complete"])
        history = self.state["checkpoint"]["repair_history"]
        previous = history["episodes"][0]["attempts"][0]["before_recheck"]
        self.assertEqual(previous["rerun_results"][0]["status"], "failed")
        self.assertEqual(self.state["assessment"]["repair_history"]["attempt_count"], 1)

    def test_last_reserved_repair_may_run_but_does_not_allow_a_second_attempt(self):
        data = with_plan()
        data["checkpoint"]["repair_history"]["per_episode_limit"] = 1
        self.begin(data)
        self.fail_check()
        self.do("dispatch")
        self.assertFalse(self.host.launches)
        self.attempt(retry_task="unit")
        self.do("recover")
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 1)
        self.host.finish(status="failed")
        self.do("recover")
        self.finish("diagnosis")
        with self.assertRaises(Conflict):
            self.attempt("A2", retry_task="unit")
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 1)

    def test_verified_diagnosis_allows_bounded_retry_requiring_fresh_evidence(self):
        self.begin()
        self.fail_check()
        self.attempt()
        self.finish("diagnosis")
        self.do("recover")
        self.attempt("A2")
        self.finish("resolved", "A2")
        self.assertEqual(self.state["assessment"]["repair_history"]["attempt_count"], 2)
        self.assertFalse(self.do("complete")["can_complete"])
        self.passed()
        self.assertEqual(self.do("complete")["status"], "completed")

    def test_per_goal_limit_survives_revision_change(self):
        data = sample()
        data["checkpoint"]["repair_history"]["per_goal_limit"] = 1
        self.begin(data)
        self.fail_check()
        self.attempt()
        self.finish()
        self.passed("C1")
        self.fail_check("C2")
        self.do("revise", reference="Recheck C2", recheck=["C2"])
        self.do("recover")
        self.assertEqual(self.state["checkpoint"]["criteria"][1]["status"], "stale")
        self.do("observe", check_id="C2", status="failed", evidence=dict(proof(goal_revision="2"), result="failed"),
                reason="Reproduced on current contract.", next_action="Check remaining repair budget.")
        with self.assertRaises(Conflict):
            self.attempt("A2", "other", "C2")
        self.assertIn("GOAL_REPAIR_LIMIT_EXCEEDED", self.state["assessment"]["repair_history"]["stop_reasons"])

    def test_worker_replacement_needs_started_repair_and_launch_capacity(self):
        self.begin(with_plan(total=2))
        self.do("dispatch")
        self.host.finish(status="failed")
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 1)
        self.fail_check()
        self.attempt(retry_task="unit")
        self.host.caps["max_total_workers"] = 1
        self.do("dispatch")
        self.assertIn("exhausted", self.state["worker_issue"])
        self.host.caps["max_total_workers"] = 2
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 2)
        self.host.finish(1)
        self.do("recover")
        with self.assertRaises(Conflict):
            self.accept(index=0)
        self.accept(index=1)
        self.finish()
        self.assertEqual(len(self.state["tasks"]["unit"]["attempts"]), 2)
        self.assertEqual(self.state["assessment"]["repair_history"]["attempt_count"], 1)
