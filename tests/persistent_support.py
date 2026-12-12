"""Real on-disk recovery and a simulated host. No native tools or network."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from skills.delegrix.scripts import persistent

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/delegrix"
SCRIPT = SKILL / "scripts/persistent.py"


def sample():
    return json.loads((SKILL / "assets/persistent-example.json").read_text(encoding="utf-8"))


def worker(identifier, criterion, write=None, *, read=None, depends=None):
    return {"id": identifier, "mode": "write" if write else "read",
            "objective": f"Check {criterion} for the Delegrix suite.",
            "verification": "Inspect and report actual test output.",
            "criterion_ids": [criterion], "depends_on": depends or [],
            "read_paths": read or ([] if write else ["tests"]),
            "write_paths": [write] if write else []}


def with_plan(*workers, parallel=2, total=4):
    data = sample()
    data["policy"]["approvals"] = ["test-only grant"]
    data["policy"]["scope"]["write_paths"] = ["tests", "test"]
    data["policy"]["constraints"] = ["Local test files only."]
    data["plan"] = {
        "schema_version": 2, "authorization": {"explicit": True, "max_workers": total,
                                              "max_concurrent": parallel, "reference": "test-only grant"},
        "goal": {"criteria": [{"id": c["id"], "required": True} for c in data["checkpoint"]["criteria"]],
                 "coordinator_criteria": ["C1", "C2"]},
        "workers": list(workers or [worker("unit", "C1")]),
    }
    return data


def proof(revision="example-tree-1", environment="example-linux", goal_revision="1"):
    return {"source": "inspected test log", "result": "passed", "revision": revision,
            "environment": environment, "goal_revision": goal_revision}


def event(state, action, **params):
    goal = state["checkpoint"]["goal"]
    if action in ("recover", "dispatch", "resume", "complete", "finish_repair", "resolve_repair"):
        params.setdefault("subject", state["checkpoint"]["subject"])
    return {"id": f'{action}-{state["version"]}', "version": state["version"],
            "goal_id": goal["id"], "revision": goal["revision"], "action": action, **params}


class SimulatedHost:
    """Controllable launch/lookup, live permission checks and conditional Goal writes."""

    def __init__(self):
        self.caps = dict(spawn=True, lookup=True, isolation=True, pause=True, resume=True, cancel=True,
                         max_concurrent=3, max_total_workers=6, goal_read=True, goal_complete=True,
                         goal_revise=True, conditional_goal_update=True)
        self.denied = set()
        self.launches = []
        self.runs = {}
        self.controls = []
        self.calls = []
        self.goal = dict(id="delegrix-tests", objective="Verify Delegrix tests", status="active",
                         version="v1", revision="1")
        self.timeout = None

    def capabilities(self):
        return self.caps

    def authorize(self, operation, request):
        return operation not in self.denied

    def spawn(self, brief):
        self.calls.append("spawn")
        self.launches.append(brief)
        if self.timeout == "unknown":
            raise TimeoutError
        reply = {"request_id": brief["request_id"], "run_id": f"run-{len(self.launches)}", "status": "running"}
        self.runs[brief["request_id"]] = reply
        if self.timeout == "launch":
            raise TimeoutError
        return reply

    def lookup(self, request_id):
        self.calls.append("lookup")
        return self.runs.get(request_id)

    def finish(self, index=0, status="completed", **changes):
        brief = self.launches[index]
        reply = self.runs[brief["request_id"]]
        reply.update(status=status, result="worker report", changed_paths=brief["write_paths"],
                     evidence={"source": "worker log", "result": status})
        reply.update(changes)

    def control(self, run_id, action, operation_id):
        self.controls.append((run_id, action, operation_id))
        if self.timeout == "control":
            raise TimeoutError
        run = next(r for r in self.runs.values() if r["run_id"] == run_id)
        run["status"] = dict(pause="paused", resume="running", cancel="cancelled")[action]

    def read_goal(self, goal_id):
        self.calls.append("read_goal")
        return copy.deepcopy(self.goal)

    def update_goal(self, request):
        self.calls.append("update_goal")
        assert request["goal_id"] == self.goal["id"]
        assert request["expected_version"] == self.goal["version"]
        if self.timeout == "before":
            raise TimeoutError
        self.goal.update(request["change"])
        self.goal.update(version="v" + str(int(self.goal["version"][1:]) + 1),
                         last_request_id=request["request_id"])
        if self.timeout == "after":
            raise TimeoutError


class Scenario(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "goal.sqlite"
        self.host = SimulatedHost()

    def begin(self, data=None, *, native=False):
        data = data or sample()
        if native:
            data["native"] = dict(version="v1", objective=self.host.goal["objective"])
        self.state = persistent.start(self.path, data, host=self.host)
        return self.state

    def do(self, action, **params):
        self.state = persistent.apply(self.path, event(self.state, action, **params), host=self.host)
        return self.state

    def passed(self, *ids):
        for cid in ids or ("C1", "C2", "review"):
            self.do("observe", check_id=cid, status="passed", evidence=proof())

    def cli(self, operation, data=None, code=0):
        args = [sys.executable, "-B", str(SCRIPT), operation, str(self.path)]
        if data is not None:
            args.append("-")
        proc = subprocess.run(args, input=json.dumps(data), cwd=self.path.parent, text=True,
                              capture_output=True, check=False)
        self.assertEqual(proc.returncode, code, proc.stderr + proc.stdout)
        return json.loads(proc.stdout if not code else proc.stderr)

    def accept(self, task_id="unit", index=0, action="accept", **kwargs):
        return self.do(action, task_id=task_id, request_id=self.host.launches[index]["request_id"],
                       review="Inspected the integrated test changes and reran the check.",
                       evidence=proof(**kwargs))
