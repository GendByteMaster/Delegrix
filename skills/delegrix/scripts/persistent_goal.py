"""Primary-agent decisions on the existing v1 Goal checkpoint and repair history."""

from __future__ import annotations

import re
from copy import deepcopy

if __package__:
    from . import check_goal
    from .persistent_store import require, text
else:
    import check_goal
    from persistent_store import require, text


def checks(record):
    return {item["id"]: item for item in record["criteria"] + record["gates"]}


def assessment(record):
    result = check_goal.evaluate(record)
    require(result["assessment"] != "invalid_record", ", ".join(result.get("errors", ())))
    require(len(checks(record)) == len(record["criteria"]) + len(record["gates"]),
            "criterion and gate ids must be disjoint")
    return result


def checked_record(checkpoint):
    record = deepcopy(checkpoint)
    report = assessment(record)
    revision = report["goal_revision"]
    for item in report["criteria"] + report["gates"]:
        if (item["status"] == "passed" and
                (item["evidence"].get("goal_revision", revision) != revision
                 or item["evidence"].get("goal_id", report["goal_id"]) != report["goal_id"])):
            checks(record)[item["id"]].update(status="stale", reason="Imported evidence for another contract.",
                                             next_action="Reverify the current requirement.")
        elif item["status"] != item["declared_status"]:
            checks(record)[item["id"]].update(status=item["status"], reason=item["reason"],
                                               next_action=item["next_action"])
    return record


def evidence(record, observation):
    require(isinstance(observation, dict) and text(observation.get("source"))
            and text(observation.get("result")), "observed evidence source and result required")
    require(observation.get("goal_id", record["goal"]["id"]) == record["goal"]["id"]
            and observation.get("goal_revision") == record["goal"]["revision"]
            and all(observation.get(k) == record["subject"][k] for k in ("revision", "environment")),
            "stale evidence for Goal, integrated subject or environment")
    return deepcopy(observation)


def _invalidate(state, affected, reason):
    record = state["checkpoint"]
    # Dependency impact propagates through accepted work even if a downstream
    # deliverable has different criterion IDs. Never redispatch a finished job.
    impacted = set()
    if state["plan"]:
        changed = True
        while changed:
            changed = False
            for worker in state["plan"]["workers"]:
                if worker["id"] in impacted:
                    continue
                if (affected.intersection(worker["criterion_ids"])
                        or impacted.intersection(worker.get("depends_on", []))):
                    impacted.add(worker["id"])
                    affected.update(worker["criterion_ids"])
                    changed = True
    current = checks(record)
    for cid in affected:
        check = current[cid]
        if check["status"] in ("passed", "failed"):
            check.update(status="stale", reason=reason, next_action="Reverify against the current contract and subject.")
    for task in state["tasks"].values():
        if task["status"] == "accepted" and affected.intersection(task["criterion_ids"]):
            task["status"] = "review"


def refresh_subject(state, subject):
    record = state["checkpoint"]
    require(isinstance(subject, dict) and subject.get("integrated") is True
            and all(text(subject.get(k)) for k in ("revision", "environment", "description")),
            "supply the integrated subject including dirty changes and environment")
    changed = any(subject[k] != record["subject"][k] for k in ("revision", "environment"))
    if changed:
        _invalidate(state, set(checks(record)), "Integrated subject or environment changed.")
    record["subject"] = deepcopy(subject)
    return changed


def observe(state, event):
    record = state["checkpoint"]
    cid, status = event["check_id"], event["status"]
    current = checks(record)
    require(cid in current and status in ("passed", "failed", "blocked"),
            "unknown check or unsupported observation")
    check = current[cid]
    if status == "passed":
        require(all(t["status"] == "accepted" or cid not in t["criterion_ids"]
                    for t in state["tasks"].values()), "review the linked task first")
        check.update(reason="", next_action="")
    else:
        require(text(event.get("reason")) and text(event.get("next_action")), "reason and next action required")
        check.update(reason=event["reason"], next_action=event["next_action"])
    if status != "blocked" or "evidence" in event:
        check["evidence"] = evidence(record, event["evidence"])
    check["status"] = status


def revise(state, event):
    """Monotone changes only. A new predicate gets a new ID, never an in-place edit."""
    record = state["checkpoint"]
    require(text(event.get("reference")), "reference to the authorized requirement change required")
    known = checks(record)
    affected = event.get("recheck", [])
    require(isinstance(affected, list) and all(cid in known for cid in affected),
            "unknown recheck id")
    additions = 0
    for collection in ("criteria", "gates"):
        added = event.get("add_" + collection, [])
        require(isinstance(added, list), "expected an array of new checks")
        for item in added:
            require(isinstance(item, dict) and set(item) <= {"id", "required", "acceptance_criterion", "kind"}
                    and text(item.get("acceptance_criterion")) and item.get("id") not in known,
                    "use a fresh id and predicate, never replace or downgrade an existing check")
            record[collection].append(dict(item, status="pending", reason="New requirement.",
                                           next_action="Verify this requirement."))
            additions += 1
    require(additions or affected, "empty requirement change")
    # v1 accepts labels such as "contract-1" as well as decimal strings.
    previous = record["goal"]["revision"]
    counter = re.search(r"[0-9]+\Z", previous)
    record["goal"]["revision"] = (previous[:counter.start()] + str(int(counter.group()) + 1)
                                   if counter else previous + ".2")
    # A review or approval for the old contract cannot authorize the revised one.
    _invalidate(state, set(affected) | {g["id"] for g in record["gates"]}, "Requirements changed.")
    if state["plan"]:
        plan_goal = state["plan"]["goal"]
        if "revision" in plan_goal:
            plan_goal["revision"] = record["goal"]["revision"]
        for item in event.get("add_criteria", []):
            plan_goal["criteria"].append({"id": item["id"], "required": item["required"]})
            plan_goal["coordinator_criteria"].append(item["id"])
    assessment(record)


def _episodes(record):
    return {ep["id"]: ep for ep in record["repair_history"]["episodes"]}


def _in_flight(episode):
    return (episode["status"] == "active" and episode["attempts"]
            and not episode["attempts"][-1]["rerun_results"])


def start_repair(state, event):
    """Charge once *before* work. An interruption never refunds an attempt."""
    record = state["checkpoint"]
    report = assessment(record)["repair_history"]
    history = record["repair_history"]
    episodes = _episodes(record)
    episode_id = event["episode_id"]
    attempt = {k: deepcopy(event["attempt"][k]) for k in (
        "id", "criterion_ids", "check_ids", "failure_signature", "observed_failure", "action"
    )}
    affected = set(attempt["criterion_ids"])
    require(report["repair_allowed"] and affected <= set(report["repair_eligible_criterion_ids"]),
            "no repairable failure or repair budget exhausted")
    for existing in episodes.values():
        if existing["status"] not in ("blocked", "active"):
            continue
        require(not _in_flight(existing), "reconcile the interrupted attempt before starting another")
        if any(affected.intersection(a["criterion_ids"]) or
               a["failure_signature"].strip() == attempt["failure_signature"].strip()
               for a in existing["attempts"]):
            require(existing["id"] == episode_id, "reuse the existing repair episode")
    if episode_id not in episodes:
        episode = {"id": episode_id, "status": "active", "attempts": []}
        history["episodes"].append(episode)
    else:
        episode = episodes[episode_id]
    require(episode["status"] == "active" and len(episode["attempts"]) < report["per_episode_limit"],
            "repair episode stopped")
    if episode["attempts"]:
        require(episode["attempts"][-1]["progress"]["kind"] in ("diagnosis", "prerequisite"),
                "no progress since the previous repair")
        outstanding = {r["check_id"] for a in episode["attempts"]
                       for r in a["rerun_results"] if r["status"] != "passed"}
        require(outstanding <= set(attempt["check_ids"]), "retry must include outstanding checks")
    attempt.update(progress={"kind": "none"}, rerun_results=[])
    episode["attempts"].append(attempt)
    assessment(record)
    if "retry_task" in event:
        task = state["tasks"][event["retry_task"]]
        require((task["status"] == "failed" or task["status"] == "pending" and not task["attempts"])
                and set(task["criterion_ids"]) <= affected,
                "only an unlaunched or confirmed failed task can be assigned to a repair")
        task.update(status="pending", repair_id=attempt["id"])


def finish_repair(state, event):
    record = state["checkpoint"]
    episode = _episodes(record)[event["episode_id"]]
    resolving = event["action"] == "resolve_repair"
    if resolving:
        require(episode["status"] in ("blocked", "active") and episode["attempts"]
                and not _in_flight(episode), "no stopped repair to reverify")
        require(event["progress"]["kind"] == "resolved" and all(
            checks(record)[cid]["status"] == "passed"
            for a in episode["attempts"] for cid in a["criterion_ids"]
        ), "fresh verification of all repaired criteria required")
    else:
        require(_in_flight(episode), "attempt already reconciled or not active")
    attempt = episode["attempts"][-1]
    require(event["attempt_id"] == attempt["id"] and event["subject"] == record["subject"],
            "wrong attempt or stale rerun subject")
    require(all(t.get("repair_id") != attempt["id"] or t["status"] in ("accepted", "failed")
                for t in state["tasks"].values()), "worker repair not yet verified")
    reruns, progress = event["rerun_results"], event["progress"]
    require(isinstance(progress, dict) and set(progress) <= {"kind", "reference", "result"},
            "unexpected progress fields")
    require({r["check_id"] for r in reruns} == set(attempt["check_ids"]), "record every affected rerun")
    require(progress.get("kind") == "none" or all(
        progress != prior["progress"] for prior in episode["attempts"][:-1]
    ), "reused progress evidence")
    if resolving:
        # Preserve the previous observation alongside a later verification.
        # This neither edits code nor authorizes another repair attempt.
        attempt["before_recheck"] = {k: attempt.get(k) for k in ("progress", "rerun_results", "subject")}
    attempt.update(rerun_results=deepcopy(reruns), progress=deepcopy(progress),
                   subject=deepcopy(record["subject"]))
    if progress["kind"] == "resolved":
        for key in ("reason", "next_action"):
            episode.pop(key, None)
        episode.update(status="resolved", resolution_reference=progress["reference"],
                       resolution_result=progress["result"])
    elif progress["kind"] == "none":
        episode.update(status="blocked", kind="implementation", reason="No verified progress.",
                       next_action="Stop repair and reconcile the failure with the primary agent.")
    assessment(record)
