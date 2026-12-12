"""Optional conditional updates to one pre-existing, observed host Goal."""

from __future__ import annotations

from copy import deepcopy
from uuid import uuid4

if __package__:
    from .persistent_goal import assessment
    from .persistent_store import require, text
    from .persistent_workers import authorized, call, capabilities
else:
    from persistent_goal import assessment
    from persistent_store import require, text
    from persistent_workers import authorized, call, capabilities


def _read(host, goal_id):
    if capabilities(host).get("goal_read") is not True:
        return {}
    observed = call(host, "read_goal", goal_id)
    return observed if isinstance(observed, dict) else {}


def bind(record, binding, host):
    if binding is None:
        return None
    require(isinstance(binding, dict) and set(binding) == {"objective", "version"}
            and all(text(v) for v in binding.values()), "observed native identity and version required")
    native = dict(binding, pending=None, issue=None, unsynced=False, status="active")
    readback({"checkpoint": record, "native": native, "phase": "running"}, host)
    require(not native["issue"], native["issue"])
    return native


def readback(state, host):
    """Read on restart and after *every* write, even when the call timed out."""
    native = state["native"]
    if native is None:
        return
    goal = state["checkpoint"]["goal"]
    seen = _read(host, goal["id"])
    pending = native["pending"]
    if not seen:
        native["issue"] = "Native Goal inspection unavailable. Do not create a replacement."
    elif (seen.get("id") != goal["id"] or seen.get("objective") != native["objective"]
          or not text(seen.get("version"))):
        native["issue"] = "Native Goal identity or objective conflict."
    elif pending:
        applied = (seen.get("last_request_id") == pending["request_id"]
                   and seen["version"] != pending["expected_version"]
                   and seen.get("revision", pending["goal_revision"]) == pending["goal_revision"]
                   and all(seen.get(k) == v for k, v in pending["change"].items()))
        if applied and seen.get("status") == pending["expected_status"]:
            newer_contract = pending["goal_revision"] != goal["revision"]
            native.update(version=seen["version"], status=seen["status"], pending=None,
                          issue=None, unsynced=newer_contract)
            if seen["status"] == "completed":
                if (not newer_contract and state["phase"] == "running"
                        and pending["subject"] == state["checkpoint"]["subject"]
                        and assessment(state["checkpoint"])["closure_eligible"]
                        and all(t["status"] == "accepted" for t in state["tasks"].values())):
                    state["phase"] = "completed"
                else:
                    native["issue"] = "Native completion confirmed after local state changed. Review required."
        elif (seen.get("rejected_request_id") == pending["request_id"]
              and seen["version"] == native["version"] and seen.get("status") == "active"):
            native.update(pending=None, issue="Host confirmed non-application. Reconcile before a new decision.")
        else:
            native["issue"] = "Native write unconfirmed or conflicting. Read again, never replay blindly."
    elif (seen["version"] != native["version"] or seen.get("status") != "active"
          or (not native["unsynced"] and seen.get("revision", goal["revision"]) != goal["revision"])):
        native["issue"] = "Native Goal changed or is no longer active."
    else:
        native["issue"] = None


def update(journal, host, action):
    state = journal.state
    record, native = state["checkpoint"], state["native"]
    require(native is not None and not native["pending"], "no mutable native Goal or unresolved write")
    readback(state, host)
    if native["issue"]:
        return
    request = {"goal_id": record["goal"]["id"], "goal_revision": record["goal"]["revision"],
               "request_id": uuid4().hex,
               "expected_version": native["version"], "subject": record["subject"]}
    if action == "complete":
        request.update(change={"status": "completed"}, expected_status="completed")
    else:
        # Send only contract fields. Never encode notes/repair history in the objective.
        change = {"revision": record["goal"]["revision"]}
        for name in ("criteria", "gates"):
            change[name] = [{k: c.get(k) for k in ("id", "required", "acceptance_criterion")}
                            for c in record[name]]
        request.update(change=change, expected_status="active")
    caps = capabilities(host)
    operation = "goal_" + action
    if (caps.get(operation) is not True or caps.get("conditional_goal_update") is not True
            or not callable(getattr(host, "update_goal", None))
            or not authorized(host, operation, request)):
        native["issue"] = f"Authorized conditional {operation} unavailable. No native write."
        return
    native["pending"] = request
    journal.save(relock=True)
    call(host, "update_goal", deepcopy(request))
    readback(state, host)
