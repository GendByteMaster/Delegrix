#!/usr/bin/env python3
"""Read-only evaluator for a Delegrix Goal checkpoint record.

This utility checks record structure and evidence metadata consistency only. It
does not verify that a command was actually run, call a host Goal API, write a
record, or close a Goal. The primary agent must inspect cited evidence and
current subject before using ``closure_eligible`` as an input to Native Goal.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
STATUSES = {"pending", "passed", "failed", "blocked", "stale"}
KINDS = {
    "implementation", "external", "tool", "environment", "review", "test",
    "build", "dependency", "requirement", "conflict", "authorization", "unknown",
}
REPAIRABLE_KINDS = {"implementation", "test", "build"}
PROGRESS_KINDS = {"none", "diagnosis", "prerequisite", "resolved"}
REPAIR_EPISODE_STATES = {"active", "resolved", "blocked", "superseded"}
MAX_ITEMS = 256
MAX_LIMIT = 32


class RecordError(ValueError):
    """The snapshot is malformed or incomplete enough that closure must fail."""


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _identifier(value: Any) -> bool:
    return isinstance(value, str) and bool(IDENTIFIER.fullmatch(value))


def _mapping(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RecordError(f"{path} must be an object")
    return value


def _list(value: Any, path: str, *, allow_empty: bool = True) -> list[Any]:
    if not isinstance(value, list) or len(value) > MAX_ITEMS or (not allow_empty and not value):
        raise RecordError(f"{path} must be a {'non-empty ' if not allow_empty else ''}array (max {MAX_ITEMS})")
    return value


def _required_text(obj: dict[str, Any], key: str, path: str) -> str:
    value = obj.get(key)
    if not _text(value):
        raise RecordError(f"{path}.{key} must be a non-empty string")
    return value.strip()


def _check_evidence(evidence: Any, path: str, subject: dict[str, Any]) -> tuple[bool, str | None]:
    """Validate evidence shape and report whether it matches the current subject."""
    if not isinstance(evidence, dict):
        return False, "Evidence reference and observed result are missing."
    for key in ("source", "result", "revision", "environment"):
        if not _text(evidence.get(key)):
            return False, f"Evidence field '{key}' is missing."
    if evidence["revision"].strip() != subject["revision"].strip():
        return False, "Evidence belongs to a different subject revision."
    if evidence["environment"].strip() != subject["environment"].strip():
        return False, "Evidence belongs to a different environment."
    return True, None


def _validate_check_items(items: Any, path: str, subject: dict[str, Any], known_ids: set[str] | None = None) -> list[dict[str, Any]]:
    values = _list(items, path)
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(values):
        p = f"{path}[{index}]"
        item = _mapping(raw, p)
        identifier = item.get("id")
        if not _identifier(identifier):
            raise RecordError(f"{p}.id must be a stable identifier")
        if identifier in seen:
            raise RecordError(f"{p}.id duplicates '{identifier}'")
        if known_ids is not None and identifier not in known_ids:
            raise RecordError(f"{p}.id references unknown criterion '{identifier}'")
        seen.add(identifier)
        if type(item.get("required")) is not bool:
            raise RecordError(f"{p}.required must be boolean")
        status = item.get("status")
        if not isinstance(status, str) or status not in STATUSES:
            raise RecordError(f"{p}.status must be one of {sorted(STATUSES)}")
        acceptance = item.get("acceptance_criterion")
        if path == "criteria" and not _text(acceptance):
            raise RecordError(f"{p}.acceptance_criterion must describe the criterion")

        reason = item.get("reason", "")
        next_action = item.get("next_action", "")
        kind = item.get("kind", "unknown")
        if not isinstance(kind, str) or kind not in KINDS:
            raise RecordError(f"{p}.kind must be one of {sorted(KINDS)}")
        if status != "passed" and item["required"]:
            if not _text(reason):
                raise RecordError(f"{p}.reason is required for a non-passing required check")
            if not _text(next_action):
                raise RecordError(f"{p}.next_action is required for a non-passing required check")

        evidence_current = False
        evidence_problem: str | None = None
        if status == "passed":
            evidence_current, evidence_problem = _check_evidence(item.get("evidence"), f"{p}.evidence", subject)
        elif item.get("evidence") is not None:
            # A stale/failed result can retain evidence, but it is never promoted to a pass.
            evidence_current, evidence_problem = _check_evidence(item.get("evidence"), f"{p}.evidence", subject)

        effective = status
        if status == "passed" and not evidence_current:
            effective = "stale" if item.get("evidence") else "pending"
            evidence_problem = evidence_problem or "Passing status has no current evidence."
        effective_reason = str(reason).strip() if _text(reason) else None
        effective_next_action = str(next_action).strip() if _text(next_action) else None
        if status == "passed" and effective != "passed":
            effective_reason = evidence_problem
            effective_next_action = "Rerun this check and record evidence for the current subject revision and environment."
        normalized.append({
            "id": identifier,
            "required": item["required"],
            "acceptance_criterion": acceptance if isinstance(acceptance, str) else None,
            "status": effective,
            "declared_status": status,
            "kind": kind,
            "reason": effective_reason or evidence_problem,
            "next_action": effective_next_action,
            "evidence_current": evidence_current,
            "evidence_source": item.get("evidence", {}).get("source") if isinstance(item.get("evidence"), dict) else None,
            "evidence": item.get("evidence") if isinstance(item.get("evidence"), dict) else None,
        })
    return normalized


def _validate_repairs(history: Any, criterion_ids: set[str], superseded_criterion_ids: set[str],
                      repairable_criterion_ids: set[str]) -> dict[str, Any]:
    history = _mapping(history, "repair_history")
    if history.get("complete") is not True:
        raise RecordError("repair_history.complete must be true; prior attempts cannot be reconciled")
    per_episode = history.get("per_episode_limit", 2)
    per_goal = history.get("per_goal_limit", 4)
    if type(per_episode) is not int or not 1 <= per_episode <= MAX_LIMIT:
        raise RecordError(f"repair_history.per_episode_limit must be an integer from 1 to {MAX_LIMIT}")
    if type(per_goal) is not int or not 1 <= per_goal <= MAX_LIMIT:
        raise RecordError(f"repair_history.per_goal_limit must be an integer from 1 to {MAX_LIMIT}")
    if per_episode > 2 or per_goal > 4:
        if history.get("limit_override_authorized") is not True or not _text(history.get("limit_override_reference")):
            raise RecordError("repair limits above defaults require explicit authorization and its evidence reference")
    episodes_raw = _list(history.get("episodes"), "repair_history.episodes")
    episode_ids: set[str] = set()
    attempt_ids: set[str] = set()
    episode_attempts: dict[str, list[dict[str, Any]]] = {}
    episode_states: dict[str, str] = {}
    episode_resolution: dict[str, dict[str, str]] = {}
    episode_details: dict[str, dict[str, Any]] = {}
    episode_stop_reasons: dict[str, list[str]] = {}
    total = 0

    for ei, raw_episode in enumerate(episodes_raw):
        ep_path = f"repair_history.episodes[{ei}]"
        episode = _mapping(raw_episode, ep_path)
        episode_id = episode.get("id")
        if not _identifier(episode_id) or episode_id in episode_ids:
            raise RecordError(f"{ep_path}.id must be a unique stable identifier")
        episode_ids.add(episode_id)
        state = episode.get("status")
        if not isinstance(state, str) or state not in REPAIR_EPISODE_STATES:
            raise RecordError(f"{ep_path}.status must be one of {sorted(REPAIR_EPISODE_STATES)}")
        attempts_raw = _list(episode.get("attempts"), f"{ep_path}.attempts")
        attempts: list[dict[str, Any]] = []
        for ai, raw_attempt in enumerate(attempts_raw):
            a_path = f"{ep_path}.attempts[{ai}]"
            attempt = _mapping(raw_attempt, a_path)
            attempt_id = attempt.get("id")
            if not _identifier(attempt_id) or attempt_id in attempt_ids:
                raise RecordError(f"{a_path}.id must be a unique stable identifier")
            attempt_ids.add(attempt_id)
            criteria = _list(attempt.get("criterion_ids"), f"{a_path}.criterion_ids", allow_empty=False)
            if any(not _identifier(cid) or cid not in criterion_ids | superseded_criterion_ids for cid in criteria):
                raise RecordError(f"{a_path}.criterion_ids contains an invalid, unknown, or undeclared superseded criterion")
            if len(set(criteria)) != len(criteria):
                raise RecordError(f"{a_path}.criterion_ids contains duplicates")
            checks = _list(attempt.get("check_ids"), f"{a_path}.check_ids", allow_empty=False)
            if any(not _identifier(cid) for cid in checks) or len(set(checks)) != len(checks):
                raise RecordError(f"{a_path}.check_ids must contain unique stable identifiers")
            signature = _required_text(attempt, "failure_signature", a_path)
            _required_text(attempt, "observed_failure", a_path)
            _required_text(attempt, "action", a_path)
            progress = attempt.get("progress")
            if not isinstance(progress, dict) or not isinstance(progress.get("kind"), str) or progress.get("kind") not in PROGRESS_KINDS:
                raise RecordError(f"{a_path}.progress.kind must be one of {sorted(PROGRESS_KINDS)}")
            progress_kind = progress["kind"]
            progress_ref = progress.get("reference")
            progress_result = progress.get("result")
            if progress_kind == "none":
                if progress_ref or progress_result:
                    raise RecordError(f"{a_path}.progress must not claim evidence when kind is 'none'")
            elif not _text(progress_ref) or not _text(progress_result):
                raise RecordError(f"{a_path}.progress requires an observed evidence reference and result")
            reruns = _list(attempt.get("rerun_results"), f"{a_path}.rerun_results")
            rerun_ids: set[str] = set()
            for ri, raw_rerun in enumerate(reruns):
                rerun_path = f"{a_path}.rerun_results[{ri}]"
                rerun = _mapping(raw_rerun, rerun_path)
                check_id = rerun.get("check_id")
                if check_id not in checks or check_id in rerun_ids:
                    raise RecordError(f"{rerun_path}.check_id must reference a unique attempted check")
                rerun_ids.add(check_id)
                if not isinstance(rerun.get("status"), str) or rerun.get("status") not in STATUSES:
                    raise RecordError(f"{rerun_path}.status is invalid")
                if not _text(rerun.get("reference")) or not _text(rerun.get("result")):
                    raise RecordError(f"{rerun_path} requires an observed reference and result")
            attempts.append({
                "id": attempt_id,
                "criterion_ids": list(criteria),
                "check_ids": list(checks),
                "signature": signature,
                "observed_failure": attempt["observed_failure"].strip(),
                "action": attempt["action"].strip(),
                "progress_kind": progress_kind,
                "progress_evidence": ({"reference": progress_ref.strip(), "result": progress_result.strip()}
                                       if _text(progress_ref) and _text(progress_result) else None),
                "reruns": [{"check_id": r["check_id"], "status": r["status"],
                            "reference": r["reference"].strip(), "result": r["result"].strip()}
                           for r in reruns],
            })
            total += 1
        if state == "resolved":
            if not _text(episode.get("resolution_reference")) or not _text(episode.get("resolution_result")):
                raise RecordError(f"{ep_path} resolution requires an evidence reference and result")
            latest_reruns: dict[str, dict[str, Any]] = {}
            attempted_checks: set[str] = set()
            for attempt_item in attempts:
                attempted_checks.update(attempt_item["check_ids"])
                # Starting a new attempt on a check invalidates its previous rerun
                # result until the new attempt actually records a fresh rerun.
                for check_id in attempt_item["check_ids"]:
                    latest_reruns[check_id] = None
                for rerun in attempt_item["reruns"]:
                    latest_reruns[rerun["check_id"]] = rerun
            if not attempted_checks or attempted_checks - latest_reruns.keys():
                raise RecordError(f"{ep_path} is marked resolved without rerunning every affected check")
            if any(latest_reruns[check_id] is None or latest_reruns[check_id]["status"] != "passed"
                   for check_id in attempted_checks):
                raise RecordError(f"{ep_path} is marked resolved but the latest observed rerun for an affected check did not pass")
            episode_resolution[episode_id] = {
                "reference": episode["resolution_reference"].strip(),
                "result": episode["resolution_result"].strip(),
            }
        elif state == "blocked":
            _required_text(episode, "reason", ep_path)
            _required_text(episode, "next_action", ep_path)
            kind = episode.get("kind")
            if not isinstance(kind, str) or kind not in KINDS:
                raise RecordError(f"{ep_path}.kind must classify the blocker")
        else:
            kind = episode.get("kind")
            if kind is not None and (not isinstance(kind, str) or kind not in KINDS):
                raise RecordError(f"{ep_path}.kind must be one of {sorted(KINDS)}")
            for key in ("reason", "next_action"):
                if key in episode and not _text(episode[key]):
                    raise RecordError(f"{ep_path}.{key} must be a non-empty string when supplied")
        episode_attempts[episode_id] = attempts
        referenced_criteria = {cid for attempt in attempts for cid in attempt["criterion_ids"]}
        effective_state = state
        if (state != "resolved" and referenced_criteria
                and referenced_criteria <= superseded_criterion_ids):
            # Keep the attempts/count in the audit history, but don't let a retired
            # criterion's still-open episode block the revised current contract.
            effective_state = "superseded"
        elif state == "superseded" and not (referenced_criteria and referenced_criteria <= superseded_criterion_ids):
            raise RecordError(f"{ep_path} can be superseded only when all linked criteria are explicitly retired")
        episode_states[episode_id] = effective_state
        episode_details[episode_id] = {
            "reason": episode.get("reason"),
            "kind": episode.get("kind"),
            "next_action": episode.get("next_action"),
        }

    stop_reasons: list[str] = []
    exhausted_episodes: list[str] = []
    has_repairable_blocker = bool(repairable_criterion_ids)
    if has_repairable_blocker and total >= per_goal:
        stop_reasons.append("GOAL_REPAIR_LIMIT_EXCEEDED")
    for episode_id, attempts in episode_attempts.items():
        episode_criteria = {cid for attempt in attempts for cid in attempt["criterion_ids"]}
        affects_repairable = bool(episode_criteria & repairable_criterion_ids)
        episode_reasons: list[str] = []
        if len(attempts) >= per_episode:
            exhausted_episodes.append(episode_id)
            if has_repairable_blocker and affects_repairable and episode_states[episode_id] == "active":
                episode_reasons.append("EPISODE_REPAIR_LIMIT_EXCEEDED")
        if has_repairable_blocker and affects_repairable and episode_states[episode_id] == "active":
            # Detect A -> B -> A as well as adjacent repeats. A documented, observed
            # progress event advances the episode's evidence epoch and permits a new try.
            progress_epoch = 0
            last_seen: dict[str, int] = {}
            for attempt in attempts:
                if not set(attempt["criterion_ids"]) & repairable_criterion_ids:
                    continue
                prior_epoch = last_seen.get(attempt["signature"])
                if prior_epoch is not None and prior_epoch == progress_epoch and attempt["progress_kind"] == "none":
                    episode_reasons.append("REPEATED_FAILURE_WITHOUT_PROGRESS")
                if attempt["progress_kind"] != "none" and attempt["progress_evidence"]:
                    progress_epoch += 1
                last_seen[attempt["signature"]] = progress_epoch
        if episode_reasons:
            stop_reasons.extend(episode_reasons)
        episode_stop_reasons[episode_id] = sorted(set(episode_reasons))

    # Historical exhaustion is diagnostic, not a closure veto when current checks pass.
    return {
        "complete": True,
        "attempt_count": total,
        "per_episode_limit": per_episode,
        "per_goal_limit": per_goal,
        "episode_count": len(episodes_raw),
        "active_episodes": [episode_id for episode_id, state in episode_states.items() if state == "active"],
        "blocked_episodes": [episode_id for episode_id, state in episode_states.items() if state == "blocked"],
        "exhausted_episodes": exhausted_episodes,
        "stop_reasons": sorted(set(stop_reasons)),
        "repair_eligible_criterion_ids": sorted(repairable_criterion_ids),
        "repair_allowed": bool(repairable_criterion_ids and not stop_reasons),
        "repair_applicable": has_repairable_blocker,
        "episodes": [{
            "id": raw_episode["id"],
            "status": episode_states[raw_episode["id"]],
            "resolution_evidence": episode_resolution.get(raw_episode["id"]),
            "reason": episode_details[raw_episode["id"]]["reason"],
            "kind": episode_details[raw_episode["id"]]["kind"],
            "next_action": episode_details[raw_episode["id"]]["next_action"],
            "stop_reasons": episode_stop_reasons[raw_episode["id"]],
            "attempts": episode_attempts[raw_episode["id"]],
        } for raw_episode in episodes_raw],
    }


def _assess(record: Any) -> dict[str, Any]:
    record = _mapping(record, "record")
    if type(record.get("schema_version")) is not int or record["schema_version"] != SCHEMA_VERSION:
        raise RecordError(f"schema_version must equal {SCHEMA_VERSION}")
    goal = _mapping(record.get("goal"), "goal")
    goal_id = _required_text(goal, "id", "goal")
    revision = _required_text(goal, "revision", "goal")
    subject = _mapping(record.get("subject"), "subject")
    subject_revision = _required_text(subject, "revision", "subject")
    environment = _required_text(subject, "environment", "subject")
    if subject.get("integrated") is not True:
        raise RecordError("subject.integrated must be true for completion assessment")
    if not _text(subject.get("description")):
        raise RecordError("subject.description must identify the integrated result")
    if subject_revision != revision:
        # A Goal revision may be a contract revision, not a code revision, so don't require equality.
        pass

    criteria_raw = _list(record.get("criteria"), "criteria", allow_empty=False)
    criteria = _validate_check_items(criteria_raw, "criteria", subject)
    if not any(item["required"] for item in criteria):
        raise RecordError("at least one required acceptance criterion is required")
    criteria_ids = {item["id"] for item in criteria}
    superseded_raw = _list(record.get("superseded_criterion_ids", []), "superseded_criterion_ids")
    if any(not _identifier(cid) for cid in superseded_raw) or len(set(superseded_raw)) != len(superseded_raw):
        raise RecordError("superseded_criterion_ids must contain unique stable identifiers")
    superseded_ids = set(superseded_raw)
    if criteria_ids & superseded_ids:
        raise RecordError("superseded_criterion_ids must be disjoint from current criteria")
    gates = _validate_check_items(record.get("gates"), "gates", subject)
    holds_raw = _list(record.get("holds"), "holds")
    holds: list[dict[str, str]] = []
    hold_ids: set[str] = set()
    for index, raw in enumerate(holds_raw):
        path = f"holds[{index}]"
        hold = _mapping(raw, path)
        hold_id = hold.get("id")
        if not _identifier(hold_id) or hold_id in hold_ids:
            raise RecordError(f"{path}.id must be a unique stable identifier")
        hold_ids.add(hold_id)
        kind = hold.get("kind")
        if not isinstance(kind, str) or kind not in KINDS:
            raise RecordError(f"{path}.kind must be one of {sorted(KINDS)}")
        holds.append({"id": hold_id, "kind": kind,
                      "reason": _required_text(hold, "reason", path),
                      "next_action": _required_text(hold, "next_action", path)})

    blockers: list[dict[str, Any]] = []
    required_actions: list[str] = []
    for check_type, checks in (("criterion", criteria), ("gate", gates)):
        for check in checks:
            if check["required"] and check["status"] != "passed":
                blockers.append({
                    "check_type": check_type,
                    "check_id": check["id"],
                    "acceptance_criterion": check.get("acceptance_criterion"),
                    "status": check["status"],
                    "kind": check["kind"],
                    "reason": check["reason"] or "Required check has no current passing evidence.",
                    "next_action": check["next_action"] or "Run or restore the required check and record current evidence.",
                })
                required_actions.append(check["next_action"] or "Run or restore the required check and record current evidence.")
    for hold in holds:
        blockers.append({"check_type": "hold", "check_id": hold["id"],
                         "acceptance_criterion": None, "status": "blocked", "kind": hold["kind"],
                         "reason": hold["reason"], "next_action": hold["next_action"]})
        required_actions.append(hold["next_action"])

    # Only implementation-facing required criteria are eligible for automatic repair.
    # Tool, external, environment, authority, requirement and conflict blockers need
    # their own explicit next step; a direct hold suppresses all repair recommendations.
    repair_eligible_ids = {
        blocker["check_id"] for blocker in blockers
        if (blocker["check_type"] == "criterion"
            and blocker["kind"] in REPAIRABLE_KINDS
            and blocker["status"] == "failed")
    }
    if holds:
        repair_eligible_ids.clear()
    repair = _validate_repairs(record.get("repair_history"), criteria_ids, superseded_ids, repair_eligible_ids)
    # Valid historical exhaustion does not veto closure after all current evidence passes.
    current_required = {item["id"]: item for item in criteria if item["required"]}
    unresolved_episode_ids = set(repair["active_episodes"] + repair["blocked_episodes"])
    for episode in repair["episodes"]:
        if episode["id"] not in unresolved_episode_ids:
            continue
        linked_criteria = sorted({
            criterion_id
            for attempt in episode["attempts"]
            for criterion_id in attempt["criterion_ids"]
            if criterion_id in current_required
        })
        linked_kinds = {current_required[cid]["kind"] for cid in linked_criteria}
        kind = episode["kind"] or (next(iter(linked_kinds)) if len(linked_kinds) == 1 else "unknown")
        latest_attempt = episode["attempts"][-1] if episode["attempts"] else None
        reason = episode["reason"] or (
            latest_attempt["observed_failure"] if latest_attempt
            else "Repair episode remains unresolved and prevents Goal closure."
        )
        if episode["next_action"]:
            next_action = episode["next_action"]
        elif episode["stop_reasons"] or repair["stop_reasons"]:
            next_action = "Stop automatic repair; summarize attempts and request an explicit new plan or decision."
        else:
            next_action = "Reconcile the recorded attempt, rerun linked checks, and resolve this episode only with observed evidence."
        blockers.append({
            "check_type": "repair_episode",
            "check_id": episode["id"],
            "criterion_ids": linked_criteria,
            "acceptance_criterion": (current_required[linked_criteria[0]]["acceptance_criterion"]
                                     if len(linked_criteria) == 1 else None),
            "status": "blocked",
            "kind": kind,
            "reason": reason,
            "next_action": next_action,
        })
        required_actions.append(next_action)
    closure_eligible = not blockers

    if repair["stop_reasons"] and blockers:
        for reason in repair["stop_reasons"]:
            blockers.append({"check_type": "repair_budget", "check_id": reason,
                             "acceptance_criterion": None, "status": "blocked", "kind": "implementation",
                             "reason": f"Bounded repair history stopped further attempts: {reason}.",
                             "next_action": "Stop automatic repair; summarize attempts and request an explicit new plan or decision."})
            required_actions.append(blockers[-1]["next_action"])
        closure_eligible = False

    # The evaluator is advisory: current evidence claims still require primary-agent inspection.
    return {
        "schema_version": SCHEMA_VERSION,
        "goal_id": goal_id,
        "goal_revision": revision,
        "superseded_criterion_ids": sorted(superseded_ids),
        "subject": {"revision": subject_revision, "environment": environment, "integrated": True},
        "assessment": "eligible_to_close" if closure_eligible else "blocked",
        "closure_eligible": closure_eligible,
        "native_goal_action": "not_performed",
        "evidence_independently_verified": False,
        "summary": (
            "All required criteria and gates have current evidence; primary agent must inspect sources before any supported Native Goal closure."
            if closure_eligible else "Goal remains open; required checks, gates, repair state, or holds are unresolved."
        ),
        "criteria": criteria,
        "gates": gates,
        "holds": holds,
        "blockers": blockers,
        "required_actions": list(dict.fromkeys(action for action in required_actions if _text(action))),
        "repair_history": repair,
    }


def evaluate(record: Any) -> dict[str, Any]:
    """Return a JSON-ready status summary; malformed records fail closed."""
    try:
        return _assess(record)
    except RecordError as exc:
        return {
            "schema_version": SCHEMA_VERSION,
            "assessment": "invalid_record",
            "closure_eligible": False,
            "native_goal_action": "not_performed",
            "evidence_independently_verified": False,
            "summary": "Goal cannot close because its checkpoint record is invalid or incomplete.",
            "errors": [str(exc)],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="read-only checkpoint JSON file")
    args = parser.parse_args(argv)
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(json.dumps({
            "assessment": "invalid_record",
            "closure_eligible": False,
            "native_goal_action": "not_performed",
            "evidence_independently_verified": False,
            "summary": "Goal cannot close because the checkpoint record could not be read as JSON.",
            "errors": [str(exc)],
        }, ensure_ascii=True, indent=2))
        return 2
    result = evaluate(record)
    # Keep console output portable on Windows code pages, including Cyrillic reports.
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["assessment"] != "invalid_record" else 2


if __name__ == "__main__":
    raise SystemExit(main())
