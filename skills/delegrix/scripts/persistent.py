#!/usr/bin/env python3
"""Opt-in, foreground Delegrix coordinator. Start once, then apply explicit events."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from copy import deepcopy
from pathlib import Path

if __package__:
    from . import persistent_goal as goal
    from . import persistent_native as native
    from . import persistent_store as store
    from . import persistent_workers as workers
    from .persistent_store import require, text
else:
    import persistent_goal as goal
    import persistent_native as native
    import persistent_store as store
    import persistent_workers as workers
    from persistent_store import require, text


# Events are trusted coordinator decisions. A worker receives only its bounded
# brief and can return a handoff only through the adapter, never this interface.
ENVELOPE = {"id", "goal_id", "revision", "version", "action"}
FIELDS = {
    "pause": set(), "cancel": set(), "block": {"hold"}, "unblock": {"hold_id", "resolution"},
    "recover": {"subject"}, "resume": {"subject"}, "dispatch": {"subject"}, "complete": {"subject"},
    "observe": {"check_id", "status", "reason", "next_action", "evidence"},
    "revise": {"reference", "recheck", "add_criteria", "add_gates"},
    "sync": set(),
    "accept": {"task_id", "request_id", "review", "evidence"},
    "reverify": {"task_id", "request_id", "review", "evidence"},
    "take_over": {"task_id", "review", "evidence"},
    "start_repair": {"episode_id", "attempt", "retry_task"},
    "finish_repair": {"episode_id", "attempt_id", "subject", "rerun_results", "progress"},
    "resolve_repair": {"episode_id", "attempt_id", "subject", "rerun_results", "progress"},
}


def start(path, seed, *, host: workers.Host | None = None):
    """Create a new private checkpoint, never overwriting or implicitly reopening one."""
    require(isinstance(seed, dict) and set(seed) <= {"checkpoint", "policy", "plan", "native"},
            "invalid start record")
    record = goal.checked_record(seed["checkpoint"])
    policy, plan = deepcopy(seed["policy"]), deepcopy(seed.get("plan"))
    workers.validate_plan(record, policy, plan)
    state = {"schema": 1, "version": 0, "phase": "running",
             "checkpoint": record, "policy": policy, "plan": plan,
             "tasks": workers.tasks_for(record, plan), "worker_issue": None,
             "native": native.bind(record, seed.get("native"), host)}
    store.create(path, state)
    return status(path)


def _native_blocked(state):
    binding = state["native"]
    return bool(binding and (binding["issue"] or binding["pending"] or binding["unsynced"]))


def _eligible(state, report):
    return (state["phase"] == "running" and report["closure_eligible"]
            and not _native_blocked(state) and workers.progress(state)["minimum_met"]
            and all(t["status"] == "accepted" for t in state["tasks"].values()))


def status(path):
    """Read-only presentation. Never poll a host, resume, or dispatch on inspection."""
    state = store.read(path)
    report = goal.assessment(state["checkpoint"])
    planned = state["plan"]["workers"] if state["plan"] else []
    remaining = [w["id"] for w in planned if state["tasks"][w["id"]]["status"] != "accepted"]
    counts = workers.progress(state)
    issues = [t["issue"] for t in state["tasks"].values() if t.get("issue")]
    if not remaining and not counts["minimum_met"]:
        issues.append("Required number of verified worker contributions not reached.")
    if state["worker_issue"]:
        issues.append(state["worker_issue"])
    if _native_blocked(state):
        issues.append(state["native"]["issue"] or "Reconcile the native Goal before proceeding.")
    required = [c for c in report["criteria"] + report["gates"] if c["required"]]
    unfinished = [c["id"] for c in required if c["status"] != "passed"]
    phase = state["phase"]
    if phase == "running" and (issues or workers.access_blocked(state) or report["repair_history"]["stop_reasons"]
                               or report["repair_history"]["blocked_episodes"]
                               or any(c["status"] == "blocked" for c in required)):
        phase = "blocked"
    return dict(state, status=phase, issues=issues, assessment=report, can_complete=_eligible(state, report),
                worker_summary=counts,
                remaining_tasks=remaining, remaining_checks=unfinished,
                next_check=unfinished[0] if unfinished and phase == "running" else None)


def _decide(journal, event, host):
    state = journal.state
    action = event["action"]
    require(action in FIELDS and set(event) <= ENVELOPE | FIELDS[action], "unknown action or field")
    record = state["checkpoint"]
    require(state["phase"] != "completed", "completed Goal is terminal")
    require(state["phase"] != "cancelled" or action == "recover", "cancelled Goal is terminal")
    require(state["phase"] != "paused" or action in ("recover", "resume", "cancel", "block", "unblock", "revise"),
            "resume explicitly before continuing")
    if action in ("pause", "cancel", "block"):
        if action == "block":
            record["holds"].append(deepcopy(event["hold"]))
            goal.assessment(record)
        else:
            state["phase"] = "paused" if action == "pause" else "cancelled"
        journal.save(relock=True)
        workers.reconcile(journal, host)
        return
    if action == "unblock":
        require(text(event["resolution"]), "resolution evidence required")
        hold = next((h for h in record["holds"] if h["id"] == event["hold_id"]), None)
        require(hold, "unknown hold")
        record["holds"].remove(hold)
        return
    if action in ("recover", "resume", "dispatch", "complete"):
        if state["phase"] != "cancelled":
            goal.refresh_subject(state, event["subject"])
        if state["phase"] != "cancelled" or state["native"] and state["native"]["pending"]:
            native.readback(state, host)
        if state["phase"] == "completed":
            return
        if action == "resume":
            require(not record["holds"], "resolve explicit holds before resuming")
            state["phase"] = "running"
        state["worker_issue"] = None
        workers.reconcile(journal, host, resume=action == "resume", suspend=_native_blocked(state))
        if action in ("recover", "resume") or _native_blocked(state):
            return
        report = goal.assessment(record)
        if action == "dispatch":
            # A final already-charged repair can still execute. The ceiling
            # prevents starting *another* attempt in start_repair.
            if not record["holds"]:
                workers.dispatch(journal, host)
        elif _eligible(state, report):
            if state["native"] is None:
                state["phase"] = "completed"
            else:
                native.update(journal, host, "complete")
        return
    if action == "observe":
        goal.observe(state, event)
        if workers.access_blocked(state):
            workers.reconcile(journal, host)
    elif action == "revise":
        goal.revise(state, event)
        workers.validate_plan(record, state["policy"], state["plan"])
        if state["native"]:
            state["native"]["unsynced"] = True
            # Keep a later user requirement even if the previous native write
            # is still ambiguous. Never let its late receipt close this revision.
            if state["native"]["pending"]:
                native.readback(state, host)
            elif state["phase"] == "running" and not workers.access_blocked(state):
                native.update(journal, host, "revise")
        if _native_blocked(state) or workers.access_blocked(state):
            workers.reconcile(journal, host, suspend=True)
    elif action == "sync":
        require(state["native"] and state["native"]["unsynced"], "no outstanding native contract change")
        require(not workers.access_blocked(state), "resolve access holds before synchronization")
        native.update(journal, host, "revise")
    elif action in ("accept", "reverify", "take_over"):
        workers.accept(state, event)
        state["worker_issue"] = None
    elif action == "start_repair":
        require(not _native_blocked(state) and not workers.access_blocked(state), "resolve blockers before repair")
        goal.start_repair(state, event)
    elif action in ("finish_repair", "resolve_repair"):
        goal.finish_repair(state, event)


def apply(path, event, *, host: workers.Host | None = None):
    """Apply one versioned primary-agent decision, or return the latest state on replay."""
    with store.edit(path, event) as journal:
        if journal is not None:
            _decide(journal, event, host)
            goal.assessment(journal.state["checkpoint"])
    return status(path)


def _load(path):
    if path == "-":
        return json.load(sys.stdin)
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("start", "status", "apply"):
        command = actions.add_parser(name)
        command.add_argument("state", type=Path, help="private coordinator SQLite file")
        if name != "status":
            command.add_argument("input", help="JSON file or - for stdin")
    args = parser.parse_args(argv)
    try:
        if args.action == "status":
            result = status(args.state)
        elif args.action == "start":
            result = start(args.state, _load(args.input))
        else:
            result = apply(args.state, _load(args.input))
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc), "can_complete": False}), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
