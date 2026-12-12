"""Bounded, non-blocking host dispatch. Worker handoffs never edit the Goal."""

from __future__ import annotations

from copy import deepcopy
from typing import Protocol
from unicodedata import normalize
from uuid import uuid4

if __package__:
    from . import check_plan
    from .persistent_goal import checks, evidence
    from .persistent_store import Conflict, require, text
else:
    import check_plan
    from persistent_goal import checks, evidence
    from persistent_store import Conflict, require, text


class Host(Protocol):
    """Trusted host adapter. Never populated from the plan or a worker response."""

    def capabilities(self) -> dict: ...
    def authorize(self, operation: str, request: dict) -> bool: ...
    def spawn(self, brief: dict) -> dict: ...
    def lookup(self, request_id: str) -> dict | None: ...
    def control(self, run_id: str, action: str, operation_id: str) -> None: ...
    def read_goal(self, goal_id: str) -> dict | None: ...
    def update_goal(self, request: dict) -> None: ...


LIVE = {"launching", "unknown", "running", "paused"}
FINISHED = {"completed", "cancelled", "failed"}


def call(host, method, *args):
    """Adapters signal transport or provider failures with OSError or RuntimeError."""
    callback = getattr(host, method, None)
    if not callable(callback):
        return None
    try:
        return callback(*args)
    except (OSError, RuntimeError):
        return None


def capabilities(host):
    result = call(host, "capabilities")
    return result if isinstance(result, dict) else {}


def authorized(host, operation, request):
    return call(host, "authorize", operation, deepcopy(request)) is True


def _paths(paths):
    require(isinstance(paths, list), "expected explicit path list")
    for path in paths:
        require(text(path) and check_plan._path(path) == path and normalize("NFC", path) == path
                and ".git" not in path.casefold().split("/"), "invalid or non-canonical repository path")
    return paths


def _within(paths, roots):
    return all(any(p == root or p.startswith(root + "/") for root in roots) for p in paths)


def validate_plan(record, policy, plan):
    scope = policy["scope"]
    require(text(scope["target"]), "target required")
    writes = _paths(scope["write_paths"])
    reads = _paths(scope["read_paths"]) + writes
    for key in ("constraints", "approvals"):
        require(isinstance(policy[key], list) and all(text(v) for v in policy[key]), f"invalid {key}")
    if plan is None:
        return
    errors = check_plan.evaluate(plan)
    require(not errors and plan["schema_version"] == 2, "preflight v2 required: " + ", ".join(errors))
    require(all(plan["goal"][k] == record["goal"][k] for k in ("id", "revision") if k in plan["goal"]),
            "plan belongs to another Goal or revision")
    actual = {c["id"]: c["required"] for c in record["criteria"]}
    require(actual == {c["id"]: c["required"] for c in plan["goal"]["criteria"]},
            "worker plan does not match the Goal")
    approval = plan["authorization"]
    require(approval.get("reference") in policy["approvals"], "missing delegation approval reference")
    for key in ("max_workers", "max_concurrent"):
        require(check_plan._positive_int(approval.get(key)), f"explicit {key} required")
    for worker in plan["workers"]:
        require(text(worker.get("objective")) and text(worker.get("verification")), "missing worker brief")
        read = _paths(worker.get("read_paths", []))
        write = _paths(worker.get("write_paths", []))
        require((read or write) and _within(read, reads) and _within(write, writes),
                "worker outside approved scope")


def tasks_for(record, plan):
    tasks = {}
    current = checks(record)
    for w in plan["workers"] if plan else ():
        task = {"id": w["id"], "goal_id": record["goal"]["id"],
                "criterion_ids": w["criterion_ids"], "status": "pending", "attempts": []}
        if all(current[cid]["status"] == "passed" for cid in w["criterion_ids"]):
            task.update(status="accepted", local=True, review="Previously verified in imported checkpoint.",
                        verification={cid: current[cid]["evidence"] for cid in w["criterion_ids"]})
        tasks[w["id"]] = task
    return tasks


def progress(state):
    tasks = state["tasks"].values()
    attempts = [a for task in tasks for a in task["attempts"]]
    plan = state["plan"] or {}
    contributors = [task["id"] for task in tasks if task["status"] == "accepted" and not task.get("local")]
    return {
        "prior_launches": plan.get("launches_so_far", 0),
        "reserved": len(attempts),
        "confirmed": sum(a["run_id"] is not None for a in attempts),
        "live_or_unknown": sum(task["status"] in LIVE for task in tasks),
        "contributors": contributors,
        "minimum_met": len(contributors) >= plan.get("project", {}).get("min_meaningful_workers", 0),
    }


def _overlap(left, right):
    for writer, reader in ((left, right), (right, left)):
        if any(check_plan._overlaps(a, b) for a in writer.get("write_paths", [])
               for b in reader.get("read_paths", []) + reader.get("write_paths", [])):
            return True
    return False


def _brief(state, worker):
    record = state["checkpoint"]
    mapped = [checks(record)[cid] for cid in worker["criterion_ids"]]
    return {
        "request_id": uuid4().hex, "task_id": worker["id"],
        "goal_id": record["goal"]["id"], "goal_revision": record["goal"]["revision"],
        "subject": record["subject"], "criterion_ids": worker["criterion_ids"],
        "criteria": [{k: c[k] for k in ("id", "required", "acceptance_criterion")} for c in mapped],
        "objective": worker["objective"], "verification": worker["verification"],
        "read_paths": worker.get("read_paths", []), "write_paths": worker.get("write_paths", []),
        "mode": worker["mode"], "constraints": state["policy"]["constraints"],
        "approval_reference": state["plan"]["authorization"]["reference"],
        "may_delegate": False, "may_update_goal": False,
    }


def _adopt(state, task, response):
    """Bind the response to its durable request and a single immutable host run."""
    attempt = task["attempts"][-1]
    require(isinstance(response, dict) and response.get("request_id") == attempt["brief"]["request_id"],
            "unconfirmed launch identity")
    require(all(response[key] == attempt["brief"][key]
                for key in ("task_id", "goal_id", "goal_revision", "criterion_ids") if key in response),
            "conflicting assignment identity")
    run_id, status = response.get("run_id"), response.get("status")
    require(text(run_id) and (attempt["run_id"] is None or attempt["run_id"] == run_id),
            "conflicting run identity")
    require(all(a is attempt or a["run_id"] != run_id for t in state["tasks"].values()
                for a in t["attempts"]), "host reused a run id")
    require(text(status) and status in FINISHED | {"running", "paused"}, "unknown host status")
    attempt.update(run_id=run_id, status=status)
    task.update(status=status, issue=None)
    if status in FINISHED:
        attempt.update(result=response.get("result"), evidence=deepcopy(response.get("evidence")),
                       changed_paths=deepcopy(response.get("changed_paths")))
        if status == "completed" or attempt["changed_paths"] is not None:
            try:
                require(_within(_paths(attempt["changed_paths"]), attempt["brief"]["write_paths"]),
                        "out-of-scope writes")
            except Conflict:
                # Even a failed or cancelled attempt may have changed the tree.
                # Local takeover cannot silently clear a scope conflict.
                reason = "Unconfirmed or out-of-scope worker changes."
                task.update(status="rejected", issue=reason)
                state["checkpoint"]["holds"].append({
                    "id": "scope-" + attempt["brief"]["request_id"], "kind": "conflict",
                    "reason": reason, "next_action": "Inspect the actual diff and reconcile ownership.",
                })
                return
        if status == "completed":
            proof = attempt["evidence"]
            if not (text(attempt["result"]) and isinstance(proof, dict) and text(proof.get("source"))
                    and text(proof.get("result"))):
                task.update(status="rejected", issue="Missing result or worker evidence.")


def _lookup(state, task, host):
    attempt = task["attempts"][-1]
    try:
        require(capabilities(host).get("lookup") is True, "lookup unavailable")
        _adopt(state, task, call(host, "lookup", attempt["brief"]["request_id"]))
    except Conflict:
        # A transport error, absent run, malformed response or identity conflict
        # is not evidence that a launch failed. Keep its reservation and budget.
        task.update(status="unknown", issue="Reconcile launch identity and outcome with the host.")


def _control(journal, task, host, caps, action):
    attempt = task["attempts"][-1]
    control = attempt.get("control", {})
    if control.get("action") != action:
        if (caps.get(action) is not True or not callable(getattr(host, "control", None))
                or not authorized(host, action, attempt["brief"])):
            task["issue"] = f"Host {action} unavailable or unauthorized. Verify the run separately."
            return
        control = {"action": action, "id": uuid4().hex}
        attempt["control"] = control
        task["issue"] = f"{action} requested, confirmation pending."
        journal.save(relock=True)
        call(host, "control", attempt["run_id"], action, control["id"])
        _lookup(journal.state, task, host)
    expected = {"pause": "paused", "cancel": "cancelled", "resume": "running"}[action]
    if task["status"] in LIVE and task["status"] != expected:
        task["issue"] = f"Host {action} unconfirmed. Reconcile before proceeding."


def access_blocked(state):
    return bool(state["checkpoint"]["holds"]) or any(
        g["required"] and g.get("kind") == "authorization" and g["status"] != "passed"
        for g in state["checkpoint"]["gates"]
    )


def reconcile(journal, host, *, resume=False, suspend=False):
    state = journal.state
    for task in state["tasks"].values():
        if task["status"] not in LIVE:
            continue
        _lookup(state, task, host)
        if task["status"] not in ("running", "paused"):
            continue
        attempt = task["attempts"][-1]
        caps = capabilities(host)
        if (state["phase"] == "cancelled" or caps.get("isolation") is not True
                or not authorized(host, "continue", attempt["brief"])):
            _control(journal, task, host, caps, "cancel")
            if state["phase"] != "cancelled" and task["status"] == "cancelled":
                task["issue"] = "Delegation access lost. Review scope and authorization."
        elif state["phase"] == "paused" or suspend or access_blocked(state):
            if task["status"] == "running":
                _control(journal, task, host, caps, "pause")
        elif task["status"] == "paused":
            if resume:
                _control(journal, task, host, caps, "resume")
            else:
                task["issue"] = "Run paused at host. Explicit resume required."


def _available(state, caps):
    plan = state["plan"]
    auth = plan["authorization"]
    counts = progress(state)
    concurrent = [auth["max_concurrent"], caps.get("max_concurrent")]
    totals = [auth["max_workers"], caps.get("max_total_workers")]
    for section in ("runtime", "project"):
        limits = plan.get(section, {})
        concurrent.append(limits.get("max_concurrent", auth["max_concurrent"]))
        totals.append(limits.get("max_total_workers", auth["max_workers"]))
    if not all(check_plan._positive_int(n) for n in concurrent + totals):
        return "No confirmed host or policy limits."
    if counts["prior_launches"] + counts["reserved"] >= min(totals):
        return "Worker launch budget exhausted."
    return "busy" if counts["live_or_unknown"] >= min(concurrent) else None


def dispatch(journal, host):
    """Submit only ready, non-conflicting jobs. The host runs them asynchronously."""
    state = journal.state
    plan = state["plan"]
    require(plan, "no approved worker plan")
    validate_plan(state["checkpoint"], state["policy"], plan)
    tasks = state["tasks"]
    current = checks(state["checkpoint"])
    if access_blocked(state):
        state["worker_issue"] = "Resolve the authorization gate before dispatch."
        return
    for worker in plan["workers"]:
        task = tasks[worker["id"]]
        if task["status"] != "pending":
            continue
        if any(t.get("issue") or t["status"] in ("launching", "unknown", "paused") for t in tasks.values()):
            return
        if any(tasks[dep]["status"] != "accepted" for dep in worker.get("depends_on", [])):
            continue
        if any(current[cid]["status"] == "blocked" or
               (current[cid]["status"] == "failed" and not task.get("repair_id"))
               for cid in task["criterion_ids"]):
            continue
        if any(tasks[w["id"]]["status"] in LIVE and _overlap(worker, w) for w in plan["workers"]):
            continue
        caps = capabilities(host)
        if (not all(caps.get(key) is True for key in ("spawn", "lookup", "isolation"))
                or not all(callable(getattr(host, key, None)) for key in ("spawn", "lookup"))):
            state["worker_issue"] = "Host launch, reconciliation or scope isolation unavailable."
            return
        limit = _available(state, caps)
        if limit:
            state["worker_issue"] = None if limit == "busy" else limit
            return
        brief = _brief(state, worker)
        if not authorized(host, "spawn", brief):
            state["worker_issue"] = "Live delegation authorization missing or revoked."
            return
        task["status"] = "launching"
        task["attempts"].append({"brief": brief, "run_id": None, "status": "launching",
                                 "result": None, "evidence": None, "repair_id": task.get("repair_id")})
        journal.save(relock=True)
        try:
            _adopt(state, task, call(host, "spawn", deepcopy(brief)))
        except Conflict:
            _lookup(state, task, host)


def accept(state, event):
    task = state["tasks"][event["task_id"]]
    record = state["checkpoint"]
    require(text(event.get("review")), "primary inspection required")
    if event["action"] == "take_over":
        require(task["status"] in ("pending", "cancelled", "failed", "rejected")
                or task["status"] == "review" and task.get("local"),
                "cannot take over an active, uncertain or completed run")
    else:
        require(task["status"] in ("completed", "review") and not task.get("local"),
                "no completed handoff awaiting review")
        attempt = task["attempts"][-1]
        brief = attempt["brief"]
        require(brief["request_id"] == event["request_id"], "superseded worker result")
        if event["action"] == "accept":
            require(task["status"] == "completed" and brief["goal_revision"] == record["goal"]["revision"]
                    and brief["subject"] == record["subject"], "stale handoff, reverify current work")
    worker = next(w for w in state["plan"]["workers"] if w["id"] == task["id"])
    require(all(state["tasks"][d]["status"] == "accepted" for d in worker.get("depends_on", [])),
            "accept dependencies first")
    task.update(status="accepted", local=event["action"] == "take_over", review=event["review"],
                verification=evidence(record, event["evidence"]), issue=None)
