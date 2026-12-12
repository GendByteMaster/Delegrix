# Persistent Mode

Enable this mode only for an explicit request. Use the [normal lifecycle](goal-lifecycle.md) otherwise. Keep one logical Goal in the current task. A compatible native Goal stays authoritative. The primary agent owns the checkpoint, actual verification and all decisions to advance or close.

The coordinator is a foreground Python 3.11+ helper using the standard library and SQLite. Each invocation does bounded work and exits. A host or an active primary agent must invoke it again after a new result, restart or interruption. It installs no service, wake-up, background loop or automatic host restart. Retention of the workspace, long-running execution and worker control all depend on the host.

## Enable once

1. Observe the actual Goal and current authorization. Choose the existing Goal ID and an authorized, private path on a durable local filesystem with SQLite locking. Keep the database and its journal outside source control, managed Skill files and all worker access. Back up with a SQLite-aware backup or when quiescent. Do not put secrets in records or logs.
2. Prepare a seed like [persistent-example.json](../assets/persistent-example.json). Replace the fixture values for real use. `checkpoint` is the [v1 checkpoint](goal-checkpoint.md#snapshot-fields) including all required criteria, applicable gates, holds and complete repair history. Give independently actionable checks distinct IDs. Represent mandatory tests, reviews and approvals as required checks or gates. Record the target and allowed paths in `policy.scope`, constraints in `policy.constraints` and non-secret approval references in `policy.approvals`. This policy stays fixed. A requirement change never expands rights.
3. Call `start` once. Use the same file for every later operation. The sample uses no workers or native connection. It exercises only local state. An existing file, incomplete history, invalid record or missing checkpoint on resume fails closed. Investigate and restore the original file instead of resetting attempts.

From the checkout, try this disposable example. For an installed Codex Skill, substitute `.agents/skills/delegrix` for `skills/delegrix`.

```bash
state="$(mktemp -d)/goal.sqlite"
helper=skills/delegrix/scripts/persistent.py
python -B "$helper" start "$state" skills/delegrix/assets/persistent-example.json
python -B "$helper" status "$state"
```

The temporary path is for the walkthrough only. Keep the actual absolute path across processes. The directory must already exist. A status read is offline and leaves the logical state unchanged. After a crash, SQLite may need write access to roll back an interrupted transaction. Keep any journal files alongside the database.

## Pause, recover and resume

Use `apply STATE FILE` for one JSON event or `apply STATE -` to read it from stdin. For the fresh sample above, pause once as follows. Skip this step if you already paused in the README.

```bash
python -B "$helper" apply "$state" - <<'JSON'
{"id":"pause-1","goal_id":"delegrix-tests","revision":"1","version":0,"action":"pause"}
JSON
```

After restarting the coordinator, reopen that path and inspect `status`. Check the actual worktree including dirty changes, dependencies, validators, environment and current permissions. Use the observed subject in the following events. These values match the unchanged example only.

```bash
python -B "$helper" apply "$state" - <<'JSON'
{"id":"recover-1","goal_id":"delegrix-tests","revision":"1","version":1,"action":"recover",
 "subject":{"revision":"example-tree-1","environment":"example-linux","integrated":true,
            "description":"Delegrix checkout including local changes"}}
JSON
python -B "$helper" apply "$state" - <<'JSON'
{"id":"resume-1","goal_id":"delegrix-tests","revision":"1","version":2,"action":"resume",
 "subject":{"revision":"example-tree-1","environment":"example-linux","integrated":true,
            "description":"Delegrix checkout including local changes"}}
JSON
```

`recover` preserves a pause. Only use `resume` when resumption is authorized. Continue from `next_check` and inspect `remaining_tasks`, `issues` and `assessment.blockers`. Skip confirmed checks whose evidence still applies. Supply a host adapter on host-backed events. An unavailable adapter cannot confirm active runs or native state.

### Version and evidence rules

- `id` is a unique coordinator event ID. Keep the complete event across a delivery retry. An exact replay returns the latest checkpoint without repeating a side effect. Reusing the ID with a different payload fails.
- `goal_id` and `revision` must match the current Goal. Ordinary progress preserves the contract revision string. A requirement change increments its final number (`1` → `2`, `contract-9` → `contract-10`) or appends `.2` to an unnumbered label. `version` is the last observed integer checkpoint version. Read it from each response. A single operation can commit more than once. On conflict reread and decide again. Never relabel a stale result with a new version.
- `subject.revision` identifies the integrated code, including any dirty changes. `subject.environment` identifies relevant tools and inputs. The primary agent supplies these values and inspects evidence. The helper does not inspect Git or run arbitrary commands. On a change use `recover` before accepting new observations. Previous passes and failures become stale and accepted work requires fresh review. Recheck affected predicates when a validator or input changes.
- Only record `passed` after inspecting the actual integrated result. Each new observation uses `evidence` with a nonempty `source`, observed `result`, `goal_revision`, subject `revision` and `environment`. Imported v1 records require primary review. Worker claims, plan validation, a zero CLI exit code or a command name alone never prove success.

For example, **only if the check actually passed**, use this event shape after the walkthrough. Replace the fixture evidence with the observed result.

```json
{
  "id": "verified-C1", "goal_id": "delegrix-tests", "revision": "1", "version": 3,
  "action": "observe", "check_id": "C1", "status": "passed",
  "evidence": {
    "source": "python -m unittest discover -s tests -p test_goal_checkpoint.py",
    "result": "Example only, all checkpoint tests passed",
    "goal_revision": "1", "revision": "example-tree-1", "environment": "example-linux"
  }
}
```

## Decisions and stop conditions

Every `apply` event includes the five envelope fields above. The following fields are additional.

| Action | Payload and behavior |
| --- | --- |
| `observe` | `check_id`, `status` and `evidence` for a criterion or gate. A `failed` or `blocked` result also needs `reason` and `next_action`. A blocked check may lack evidence. |
| `revise` | Supply the authorized change `reference` and `recheck` IDs and/or `add_criteria` or `add_gates`. Each addition needs a fresh `id`, `required`, `acceptance_criterion` and optional `kind`. New predicates are additive. Keep mandatory conditions intact. The same Goal advances one revision. Recheck affected dependencies and all gates. Unaffected evidence keeps its original provenance. |
| `block` / `unblock` | Add a v1 `hold` with `id`, `kind`, `reason` and `next_action`. Remove only the specified `hold_id` with a verified `resolution`. Holds prevent dispatch, repair and closure. |
| `pause` / `cancel` | Stop new work locally. Cancellation is terminal. Verify each live run separately. `recover` may still reconcile uncertain controls after cancellation. |
| `recover` / `resume` | Include the observed `subject`. Reconcile host identity, outstanding requests and changed evidence. Resume only after resolving explicit holds. |
| `dispatch` | Include `subject`. Reconcile first, then fill one ready wave through a trusted host. Invoke again after verified handoffs. |
| `accept` / `reverify` | Supply `task_id`, `request_id`, a primary `review` and fresh primary `evidence`. Inspect the diff, enforce ownership and run relevant checks. Use `reverify` after drift. A separate `observe` records the integrated criterion decision. |
| `take_over` | Supply `task_id`, `review` and `evidence` for verified primary work on a pending, confirmed failed, rejected or cancelled assignment, or previously local work after drift. Never take over an uncertain or running attempt. Preserve any required independent review gate. |
| `complete` | Include `subject`. Recheck freshness, all required checks and gates, open repairs, holds, worker acceptance, phase and native state. Use only when the primary has verified all evidence and closure is authorized. |
| `sync` | Explicitly synchronize a revised contract when a previously unavailable conditional native operation is now supported and authorized. Changes received during a pause stay local until resumption and synchronization. Never replay an ambiguous write. |

A valid open record can exit with code 0. Malformed or conflicting input exits with 2. `assessment` is the read-only v1 evaluation. `can_complete` also checks coordinator state and handoffs. Only `status: completed` confirms local completion. Check `native` separately. Missing, blocked, stale or failed required evidence leaves work open.

Use a required `authorization` gate for permission needed **before work**. Until it passes, the coordinator suspends live runs where supported and withholds dispatch, repairs and native mutations. Use a required `review` gate for final sign-off. Any revised contract invalidates prior approvals and reviews.

### Bounded repair

Use [the existing repair policy](goal-recovery.md) and [v1 episode and attempt fields](goal-checkpoint.md#snapshot-fields). Before acting, send `start_repair` with `episode_id` and `attempt` containing `id`, `criterion_ids`, `check_ids`, `failure_signature`, `observed_failure` and `action`. A repair may name a `retry_task` for a confirmed failure or unlaunched assignment. A worker retry consumes its own launch budget too. Never rename an episode to reset a limit.

Count the attempt immediately. On interruption reconcile the same attempt instead of starting a new one. After inspecting the change and actual reruns, send `finish_repair` with `episode_id`, `attempt_id`, current `subject`, `rerun_results` and `progress` using the [v1 example](../assets/goal-checkpoint-example.json). Include every affected check. Successful repair still needs fresh criterion observations.

Default ceilings are two attempts per episode and four per Goal. Repeated failure without verified progress stops repair. Only a distinct observed diagnosis or restored prerequisite allows another bounded attempt. After a stop, `resolve_repair` takes the same result fields and requires current passing observations, verified passing reruns and `resolved` progress. It retains previous results and grants no further attempts. Stop on missing permissions or external prerequisites and report the next action.

## Host adapter

The Python API is `persistent.start(path, seed, host=adapter)`, `persistent.status(path)` and `persistent.apply(path, event, host=adapter)`. Import `persistent` from the installed `scripts` directory or `from skills.delegrix.scripts import persistent` in this checkout. The [Host protocol](../scripts/persistent_workers.py) is a contract for a **trusted integration**. No executable adapter is loaded from JSON. The standalone CLI supplies no adapter. Host names below are Delegrix interface methods, not claimed Codex tool names.

### Worker integration

Use the [v2 plan example](../assets/persistent-plan-example.json) as the optional `plan` in a seed after obtaining live, task-specific authorization. Put the actual approval reference in both `plan.authorization.reference` and `policy.approvals`. The illustration confers no permissions. Supply explicit `max_workers` and `max_concurrent`. Match the checkpoint criteria. Each worker needs stable `id`, `objective`, `verification`, `criterion_ids`, `mode` and explicit repository-relative access. Inherit all [preflight checks](goal-decomposition.md), including disjoint write paths, no nested delegation, dependency checks and applicable project/runtime limits.

1. `capabilities()` must confirm `spawn`, `lookup`, `isolation` and positive `max_concurrent` and `max_total_workers`. The adapter enforces actual isolation, including symlinks, aliases, the private checkpoint and native Goal tools. It must bound calls, enforce current platform capacity and normalize provider failures to `OSError` or `RuntimeError`. Keep the checkpoint local. Never grant a worker access to coordinator decisions.
2. `authorize(operation, request)` must return exactly `True` for current, scoped permission to `spawn`, `continue` or use a control. Revalidate on every call. Stop on revocation. The host must enforce these boundaries at execution time too.
3. `spawn(brief)` submits one non-blocking job. The brief includes Goal ID and revision, subject, task and criterion IDs, predicates, approved paths and a durable unique `request_id`. Honor that ID as an idempotency key. The coordinator commits it before submission. Concurrent work must be independent. Overlapping readers can run together. Dependent tasks wait for primary acceptance.
4. `lookup(request_id)` must recover a run even after losing the launch response. Both spawn and lookup return `request_id`, stable `run_id` and `status` of `running`, `paused`, `completed`, `failed` or `cancelled`. Completion needs a text `result`, `evidence` with `source` and `result`, and actual `changed_paths` (empty for read-only). Unknown, conflicting or absent runs retain the reservation. Reconcile the same request with the host. Never allocate another job because lookup timed out.
5. `control(run_id, action, operation_id)` requires advertised `pause`, `resume` or `cancel` support. Persist the control intent, then verify by lookup. Report unsupported and uncertain outcomes. A paused coordinator does not establish that a remote worker stopped. Unconfirmed or out-of-scope changes require a separate hold resolution after inspecting the actual diff.

### Native Goal integration

Omit `native` when there is no native integration. For an existing compatible Goal, pass the observed `native.objective` and opaque `native.version` in the seed. `goal_read` and `read_goal(goal_id)` must establish the same `id`, `objective`, `version` and active `status`. Compare `revision` when exposed. A conflicting or unreadable Goal prevents binding. The helper never creates or replaces a native Goal.

Keep ordinary progress local. A contract revision or closure requires `conditional_goal_update`, the corresponding `goal_revise` or `goal_complete` capability, live authorization, a fresh read and `update_goal(request)`. The host must atomically compare `expected_version` for the same Goal and apply only `change` under `request_id`. Readback must confirm a new token, matching `last_request_id`, expected status and intended fields. After a timeout reread first. A pending write stays blocked until confirmed or the host definitively reports `rejected_request_id` on the original version. Only then consider a new authorized decision. A status-only or unconditional host cannot be treated as supporting these conditional contract changes. Never serialize private evidence into a native objective.

### Verification boundary

The repository tests run the [coordinator](../scripts/persistent.py) on real SQLite files in separate processes and use a simulated host for worker and native calls. Inspect `worker_summary` for reservations, confirmed launches and accepted contributors. Local takeovers cannot satisfy a project minimum for meaningful workers. To verify an actual host, record its version and live permissions, examine the IDs and run counts before and after interruption, inspect the integrated work, and read back the same native Goal. Without those observations report the host gap and keep any required live gate open.
