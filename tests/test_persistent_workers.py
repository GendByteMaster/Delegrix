"""Delegation through an explicitly simulated worker host."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from skills.delegrix.scripts import persistent
from skills.delegrix.scripts.persistent_store import Conflict
from tests.persistent_support import (
    ROOT,
    SKILL,
    Scenario,
    event,
    proof,
    sample,
    with_plan,
    worker,
)


class WorkerDispatch(Scenario):
    def test_revocation_gate_suspends_active_job_until_restored_and_explicitly_resumed(self):
        data = with_plan()
        data["checkpoint"]["gates"][0].update(kind="authorization", status="passed", evidence=proof())
        self.begin(data)
        self.do("dispatch")
        self.do("observe", check_id="review", status="blocked", reason="Consent interrupted",
                next_action="Verify permission again")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "paused")
        self.do("resume")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "paused")
        self.passed("review")
        self.do("resume")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "running")
        self.do("revise", reference="Changed terms", recheck=["C1"])
        self.assertEqual(self.state["checkpoint"]["gates"][0]["status"], "stale")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "paused")
        self.do("resume")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "paused")

    def test_added_requirements_stay_with_coordinator_without_expanding_approval(self):
        data = with_plan()
        data["plan"]["goal"].update(id="delegrix-tests", revision="1")
        self.begin(data)
        original = self.state["policy"]
        self.do("revise", reference="Verify package as well", add_criteria=[
            {"id": "C3", "required": True, "acceptance_criterion": "Validate dry-run package contents."}
        ])
        self.assertEqual(self.state["plan"]["goal"]["coordinator_criteria"][-1], "C3")
        self.assertEqual(self.state["plan"]["goal"]["revision"], "2")
        self.assertEqual(self.state["policy"], original)
        self.do("dispatch")
        self.assertEqual(self.host.launches[0]["goal_revision"], "2")
        self.assertEqual(self.host.launches[0]["criterion_ids"], ["C1"])

    def test_shipped_plan_runs_two_independent_repository_checks_on_simulated_host(self):
        seed = sample()
        plan = json.loads((SKILL / "assets/persistent-plan-example.json").read_text(encoding="utf-8"))
        seed["plan"] = plan
        seed["policy"]["approvals"].append(plan["authorization"]["reference"])
        self.begin(seed)
        rendezvous = Barrier(2)
        jobs = {}
        original = self.host.spawn

        def check(brief):
            rendezvous.wait(timeout=10)
            if brief["task_id"] == "python-review":
                source, expected = "tests/test_goal_checkpoint.py", "test_interruption_with_unreconciled_history"
            else:
                source, expected = "test/cli.test.js", "install/status/uninstall codex"
            self.assertIn(source.split("/")[0], brief["read_paths"])
            self.assertIn(expected, (ROOT / source).read_text(encoding="utf-8"))
            return {"source": source, "result": "Located " + expected}

        with ThreadPoolExecutor(max_workers=2) as pool:
            def submit(brief):
                receipt = original(brief)
                jobs[brief["request_id"]] = pool.submit(check, brief)
                return receipt

            self.host.spawn = submit
            self.do("dispatch")
            self.assertEqual(self.state["worker_summary"]["live_or_unknown"], 2)
            for i, job in enumerate(jobs.values()):
                self.host.finish(i, evidence=job.result(timeout=15))
        self.do("recover")
        self.assertEqual(self.state["worker_summary"]["confirmed"], 2)
        self.assertEqual(self.state["worker_summary"]["contributors"], [])
        self.assertEqual(self.state["remaining_checks"], ["C1", "C2", "review"])

    def test_concurrent_redelivery_of_the_same_dispatch_never_spawns_twice(self):
        request = event(self.begin(with_plan()), "dispatch")
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(persistent.apply, self.path, request, host=self.host) for _ in range(2)]
            for future in attempts:
                future.result(timeout=10)
        self.assertEqual(len(self.host.launches), 1)
        self.assertEqual(persistent.status(self.path)["worker_summary"]["reserved"], 1)

    def test_local_fallback_is_not_a_verified_worker_contribution(self):
        data = with_plan()
        data["plan"]["project"] = {"min_meaningful_workers": 1}
        self.begin(data)
        self.do("take_over", task_id="unit", review="Primary ran the tests", evidence=proof())
        self.passed()
        self.assertEqual(self.do("complete")["status"], "blocked")
        self.assertFalse(self.state["worker_summary"]["minimum_met"])
        self.assertFalse(self.state["can_complete"])

    def test_imported_v1_passes_are_not_relaunched_but_dirty_code_needs_local_recheck(self):
        data = with_plan()
        data["checkpoint"]["criteria"][0].update(status="passed", evidence=proof())
        self.begin(data)
        self.do("dispatch")
        self.assertFalse(self.host.launches)
        self.do("recover", subject=dict(self.state["checkpoint"]["subject"], revision="dirty"))
        self.assertEqual(self.state["tasks"]["unit"]["status"], "review")
        self.do("take_over", task_id="unit", review="Inspected new tests", evidence=proof(revision="dirty"))
        self.do("observe", check_id="C1", status="passed", evidence=proof(revision="dirty"))
        self.assertFalse(self.host.launches)
        self.assertEqual(self.state["next_check"], "C2")

    def test_affected_dependencies_lose_passes_without_a_second_launch(self):
        self.begin(with_plan(worker("unit", "C1"), worker("reader", "C2", depends=["unit"])))
        for i, name in enumerate(("unit", "reader")):
            self.do("dispatch")
            self.host.finish(i)
            self.do("recover")
            self.accept(name, i)
        self.passed()
        self.do("revise", reference="C1 inputs changed", recheck=["C1"])
        self.do("dispatch")
        self.assertEqual(self.state["remaining_checks"], ["C1", "C2", "review"])
        self.assertEqual(self.state["remaining_tasks"], ["unit", "reader"])
        self.assertEqual(len(self.host.launches), 2)
        with self.assertRaises(Conflict):
            self.accept("reader", 1, action="reverify", goal_revision="2")

    def test_unavailable_control_does_not_claim_host_paused_and_holds_survive_restart(self):
        self.begin(with_plan())
        self.do("dispatch")
        self.host.caps["pause"] = False
        self.do("pause")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "running")
        self.assertIn("unavailable", self.state["issues"][0])
        self.do("block", hold={"id": "H1", "kind": "conflict", "reason": "Open review",
                               "next_action": "Check scope"})
        self.do("recover")
        with self.assertRaises(Conflict):
            self.do("resume")
        self.do("unblock", hold_id="H1", resolution="Review complete")
        self.do("resume")
        self.assertFalse(self.host.controls)

    def test_blocked_authorization_prevents_launch(self):
        data = with_plan()
        data["checkpoint"]["gates"][0].update(kind="authorization", status="blocked")
        self.begin(data)
        self.assertEqual(self.do("dispatch")["status"], "blocked")
        self.assertFalse(self.host.launches)

    def test_dependent_wave_waits_for_inspection_and_never_updates_goal_from_worker(self):
        data = with_plan(worker("unit", "C1", "tests/unit.py"), worker("cli", "C2", "test/cli.test.js"),
                         worker("reviewer", "C1", depends=["unit"]))
        self.begin(data)
        self.do("dispatch")
        self.assertEqual([b["task_id"] for b in self.host.launches], ["unit", "cli"])
        brief = self.host.launches[0]
        self.assertFalse(brief["may_update_goal"] or brief["may_delegate"])
        self.assertEqual(brief["criterion_ids"], ["C1"])
        self.assertEqual(brief["goal_id"], "delegrix-tests")
        self.assertNotIn("policy", brief)
        self.host.finish(0, goal={"status": "completed"}, action="complete", checks=["C1"])
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 2)
        self.assertEqual(self.state["tasks"]["unit"]["status"], "completed")
        self.assertEqual(self.state["remaining_checks"], ["C1", "C2", "review"])
        with self.assertRaises(Conflict):
            self.passed("C1")
        with self.assertRaises(Conflict):
            self.do("accept", task_id="unit", request_id="wrong", review="read", evidence=proof())
        self.accept()
        self.assertEqual(self.state["remaining_checks"], ["C1", "C2", "review"])
        self.do("dispatch")
        self.assertEqual(self.host.launches[-1]["task_id"], "reviewer")
        self.assertFalse(self.do("complete")["can_complete"])
        for index in (1, 2):
            self.host.finish(index)
        self.do("recover")
        self.accept("cli", 1)
        self.accept("reviewer", 2)
        self.passed()
        self.assertEqual(self.do("complete")["status"], "completed")
        self.assertEqual(len(self.host.launches), 3)

    def test_independent_parallelism_uses_minimum_of_live_and_persisted_caps(self):
        data = with_plan(worker("a", "C1", "tests/a.py"), worker("b", "C2", "test/b.js"),
                         worker("c", "C1", "tests/c.py"), parallel=3)
        data["plan"]["project"] = {"max_concurrent": 2}
        self.begin(data)
        self.host.caps["max_concurrent"] = 1
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 1)
        self.host.caps["max_concurrent"] = 3
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 2)
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 2)
        self.host.finish(0)
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 3)
        self.assertEqual(sum(r["status"] == "running" for r in self.host.runs.values()), 2)

    def test_read_write_overlap_serialized_and_independent_reader_starts(self):
        self.begin(with_plan(worker("edit", "C1", "tests/new.py"), worker("review", "C2"),
                             worker("other", "C2", read=["test"])))
        self.do("dispatch")
        self.assertEqual([b["task_id"] for b in self.host.launches], ["edit", "other"])
        self.host.finish(0)
        self.do("dispatch")
        self.assertEqual(self.host.launches[-1]["task_id"], "review")

    def test_preflight_conflict_depth_dependencies_and_policy_cannot_be_bypassed(self):
        for key, value in (("id", "other"), ("revision", "0")):
            data = with_plan()
            data["plan"]["goal"][key] = value
            with self.assertRaises(Conflict):
                self.begin(data)
        for other in (worker("b", "C2", "tests/x/a.py"), worker("b", "C2", "tests/X"),
                      worker("b", "C2", "tests/../bin"), worker("b", "C2", "bin/delegrix.js"),
                      worker("b", "C2", read=["private"]), worker("b", "C2", depends=["nonexistent"]),
                      dict(worker("b", "C2"), may_delegate=True), worker("b", "C9")):
            with self.subTest(worker=other), self.assertRaises(Conflict):
                self.begin(with_plan(worker("a", "C1", "tests/x"), other))
        for key, value in (("explicit", False), ("reference", "not granted"), ("max_concurrent", True)):
            data = with_plan()
            data["plan"]["authorization"][key] = value
            with self.assertRaises(Conflict):
                self.begin(data)
        self.assertEqual(self.host.launches, [])
        self.assertFalse(self.path.exists())

    def test_host_capabilities_authorization_and_limits_are_live(self):
        self.begin(with_plan())
        for key in ("spawn", "lookup", "isolation", "max_concurrent", "max_total_workers"):
            prior = self.host.caps.pop(key)
            self.assertEqual(self.do("dispatch")["status"], "blocked")
            self.host.caps[key] = prior
        self.host.denied.add("spawn")
        self.do("dispatch")
        self.assertEqual(self.host.launches, [])
        self.host.denied.clear()
        self.do("dispatch")
        self.host.denied.add("continue")
        self.do("recover")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "cancelled")
        self.assertEqual(self.host.controls[0][1], "cancel")
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 1)

    def test_no_host_means_no_launch_and_coordinator_can_do_the_work(self):
        self.begin(with_plan())
        self.state = persistent.apply(self.path, event(self.state, "dispatch"))
        self.assertEqual(self.state["tasks"]["unit"]["attempts"], [])
        self.assertIn("unavailable", self.state["issues"][0])
        self.do("take_over", task_id="unit", review="Primary ran and inspected the tests.", evidence=proof())
        self.do("dispatch")
        self.assertFalse(self.host.launches)
        self.passed()
        self.assertTrue(self.state["can_complete"])

    def test_duplicate_dispatch_and_recovery_reconcile_active_and_finished_attempts(self):
        self.begin(with_plan())
        request = event(self.state, "dispatch")
        self.host.timeout = "launch"
        self.do("dispatch")
        self.assertEqual(self.host.calls, ["spawn", "lookup"])
        self.assertEqual(persistent.apply(self.path, request, host=self.host), self.state)
        self.do("recover")
        self.do("dispatch")
        self.host.finish()
        self.do("recover")
        self.do("dispatch")
        self.assertEqual(len(self.host.launches), 1)
        attempt = self.state["tasks"]["unit"]["attempts"][0]
        self.assertEqual(attempt["run_id"], "run-1")
        self.assertEqual(attempt["status"], "completed")
        self.assertEqual(attempt["result"], "worker report")
        self.assertEqual(attempt["evidence"]["source"], "worker log")
        self.assertFalse(self.do("complete")["can_complete"])

    def test_unknown_outcome_holds_reservation_until_host_confirms(self):
        self.begin(with_plan(worker("unit", "C1"), worker("other", "C2")))
        self.host.timeout = "unknown"
        self.do("dispatch")
        for action in ("recover", "dispatch", "dispatch"):
            current = self.do(action)
            self.assertEqual(current["tasks"]["unit"]["status"], "unknown")
            self.assertEqual(len(self.host.launches), 1)
        with self.assertRaises(Conflict):
            self.do("take_over", task_id="unit", review="No report", evidence=proof())
        key = self.host.launches[0]["request_id"]
        self.host.runs[key] = dict(request_id=key, run_id="late-1", status="running")
        self.host.timeout = None
        self.do("dispatch")
        self.assertEqual(self.host.launches[1]["task_id"], "other")
        self.assertEqual(current["remaining_tasks"], ["unit", "other"])

    def test_hard_process_exit_between_spawn_and_local_ack(self):
        self.begin(with_plan())
        child = """
import json, os, sys
from pathlib import Path
from skills.delegrix.scripts import persistent
class Crash:
    def capabilities(self):
        return dict(spawn=True, lookup=True, isolation=True, max_total_workers=1, max_concurrent=1)
    def authorize(self, operation, request):
        return True
    def lookup(self, request_id):
        return None
    def spawn(self, brief):
        Path(sys.argv[2]).write_text(json.dumps(brief), encoding='utf-8')
        os._exit(47)
persistent.apply(sys.argv[1], json.load(sys.stdin), host=Crash())
"""
        receipt = self.path.parent / "simulated-host.json"
        dispatch = event(self.state, "dispatch")
        child_run = subprocess.run([sys.executable, "-B", "-c", child, str(self.path), str(receipt)],
                                   cwd=ROOT, input=json.dumps(dispatch), capture_output=True, text=True, check=False)
        self.assertEqual(child_run.returncode, 47, child_run.stderr)
        before = persistent.status(self.path)
        self.assertEqual(before["tasks"]["unit"]["status"], "launching")
        request_id = json.loads(receipt.read_text(encoding="utf-8"))["request_id"]
        self.host.runs[request_id] = {"request_id": request_id, "run_id": "survived", "status": "running"}
        self.state = persistent.apply(self.path, dispatch, host=self.host)
        self.assertEqual(before, self.state)
        self.do("dispatch")
        self.assertEqual(self.host.calls, ["lookup"])
        self.assertFalse(self.host.launches)
        self.assertEqual(self.state["tasks"]["unit"]["status"], "running")

    def test_conflicting_run_and_wrong_request_are_quarantined(self):
        self.begin(with_plan())
        self.do("dispatch")
        key = self.host.launches[0]["request_id"]
        original = self.host.runs[key]
        for change in ({"run_id": "unrelated"}, {"request_id": "obsolete"}, {"task_id": "other"},
                       {"goal_id": "wrong"}, {"goal_revision": "0"}, {"criterion_ids": ["C2"]}):
            self.host.runs[key] = dict(original, **change)
            self.do("dispatch")
            task = self.state["tasks"]["unit"]
            self.assertEqual(task["status"], "unknown")
            self.assertEqual(task["attempts"][0]["run_id"], "run-1")
        self.assertEqual(len(self.host.launches), 1)

    def test_pause_resume_cancel_and_unconfirmed_stop(self):
        self.begin(with_plan(worker("a", "C1"), worker("b", "C2"), parallel=1))
        self.do("dispatch")
        self.do("pause")
        self.assertEqual(self.state["tasks"]["a"]["status"], "paused")
        self.do("recover")
        with self.assertRaises(Conflict):
            self.do("dispatch")
        self.do("resume")
        self.assertEqual(self.state["tasks"]["a"]["status"], "running")
        self.host.timeout = "control"
        self.do("cancel")
        self.assertEqual(self.state["status"], "cancelled")
        self.assertIn("unconfirmed", self.state["issues"][0])
        self.do("recover")
        self.assertEqual([c[1] for c in self.host.controls], ["pause", "resume", "cancel"])
        with self.assertRaises(Conflict):
            self.do("resume")
        self.assertEqual(len(self.host.launches), 1)

    def test_handoff_requires_evidence_and_scope(self):
        self.begin(with_plan(worker("a", "C1"), worker("b", "C2", "test/b.js")))
        self.do("dispatch")
        self.host.finish(0, evidence=None)
        self.host.finish(1, changed_paths=["test/other.js"])
        self.do("recover")
        for index, name in enumerate(("a", "b")):
            self.assertEqual(self.state["tasks"][name]["status"], "rejected")
            with self.assertRaises(Conflict):
                self.accept(name, index)
        self.assertFalse(self.do("complete")["can_complete"])

    def test_scope_conflict_in_failed_run_survives_primary_takeover(self):
        self.begin(with_plan())
        self.do("dispatch")
        self.host.finish(status="failed", changed_paths=["tests/other.py"])
        self.do("recover")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "rejected")
        self.do("take_over", task_id="unit", review="Primary verified the work", evidence=proof())
        self.passed()
        state = self.do("complete")
        self.assertEqual(state["status"], "blocked")
        self.assertEqual(state["checkpoint"]["holds"][0]["kind"], "conflict")
        self.do("unblock", hold_id=state["checkpoint"]["holds"][0]["id"],
                resolution="Inspected the complete diff and reconciled ownership")
        self.assertTrue(self.state["can_complete"])

    def test_result_for_previous_contract_needs_fresh_review(self):
        self.begin(with_plan())
        self.do("dispatch")
        self.do("revise", reference="Scope clarified", recheck=["C1"])
        self.host.finish()
        self.do("recover")
        with self.assertRaises(Conflict):
            self.accept(goal_revision="2")
        self.accept(action="reverify", goal_revision="2")
        self.assertEqual(self.state["tasks"]["unit"]["status"], "accepted")
        self.assertIn("C1", self.state["remaining_checks"])
        self.assertEqual(len(self.host.launches), 1)
