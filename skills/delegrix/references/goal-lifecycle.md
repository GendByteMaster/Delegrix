# Goal lifecycle, progress and drift

Use this guidance for substantial or explicitly goal-backed work. Keep routine tasks lightweight. All states here are logical task-local concepts; do not assume a host exposes matching native statuses. The primary agent owns the assessment, not a worker or a progress counter.

## Lifecycle

| State | Meaning | Allowed next states |
| --- | --- | --- |
| defined | Outcome, scope and acceptance contract established | executing, blocked, cancelled |
| executing | Authorized work in progress | verifying, blocked, cancelled |
| verifying | Integrated result evaluated against criteria and gates | completed, needs-repair, blocked, cancelled |
| needs-repair | A failed or stale criterion can be addressed within scope | executing, blocked, cancelled |
| blocked | A required dependency, permission, evidence or risk gate is unresolved | executing, verifying, cancelled after blocker resolution or explicit cancellation |
| completed | All mandatory criteria currently pass and required gates are satisfied | terminal for this goal revision |
| cancelled | User explicitly abandons the goal or cancellation is confirmed | terminal |

Do not equate ending an agent turn with completed or cancelled. If work cannot finish, report the actual state and unresolved criteria. On resumed work, reconcile actual repository/environment state and native state before relying on prior evidence. If new information invalidates a previous completion claim, explicitly correct the report and assess a new authorized goal revision; never silently reopen or overwrite a native goal.

## Criterion states

Each criterion has a stable ID, required/optional flag, predicate and evidence method. Track independently:

- pending: not yet verified; no usable evidence.
- passed: current, relevant evidence supports the predicate and all dependencies needed by that predicate.
- failed: actual relevant verification contradicts the predicate.
- blocked: verification or delivery cannot proceed because of a named obstacle.
- stale: previous evidence is no longer applicable to the present result or criterion.

Only the primary agent can accept a criterion after inspecting evidence. A worker may propose evidence or a status. Never treat a handoff, planned test, skipped test or preflight pass as evidence of integrated behavior. A skipped required validator is pending or blocked, not passed.

## Checkpoints

Reconcile criteria after meaningful changes, integration waves, failed verification, scope changes, resumption, and immediately before completion. For each checkpoint record only useful details: criterion ID, state, evidence reference, relevant subject/revision/environment, blocker and next action. Track verified required criteria as a count (for example 3 of 5). Do not interpret the count as effort, release readiness, or a probability of success.

## Drift and invalidation

Compare the current outcome, scope, criteria, assumptions, actual changes and permissions to the agreed contract. Distinguish implementation strategy changes within scope from a change to the requested outcome or authorization.

- If relevant code, configuration, dependencies, environment, validator, input or criterion changes, invalidate affected previous evidence and mark the criterion stale until reverified. Include uncommitted changes in the subject identity; a commit SHA alone does not identify a dirty worktree.
- Preserve unaffected evidence only when its applicability can be justified; if dependency impact is uncertain, invalidate conservatively. Do not erase known failures to manufacture progress.
- A changed success predicate or required/optional designation requires explicit reconciliation with user intent and binding policies. Never silently relax or remove a required condition. Adding scope or permissions requires applicable approval.
- Unexpected edits, conflicting native goals, lost authorization or unresolved risk stop the affected work. Report the difference and choose an authorized correction or escalation.
- If native state is lost or a mutation cannot be confirmed, disclose it, retain available supporting evidence and do not invent a state transition.

## Update an existing Goal

At a checkpoint, classify the update before changing anything:

| Incoming change | Decision |
| --- | --- |
| New evidence, progress, blocker or next action | Update the current task's evidence record. Keep the same Goal and contract revision. Do not write native state just to mirror notes. |
| An explicit requirement change that keeps the outcome compatible | Revise the same active Goal's contract. Preserve IDs and classifications for unchanged criteria. Give any new or replacement predicate a fresh ID, record superseded IDs, and invalidate affected evidence. Preserve unaffected evidence only when its applicability is justified. |
| Conflicting goal, terminal native goal, or unclear change of intent | Do not overwrite, reopen or duplicate native state. Surface the conflict or ask only what is needed to reconcile it. Continue only compatible work. |

Do not silently remove or weaken a mandatory condition. Obtain any additional approval needed for expanded scope or authority before proceeding. A new task or genuinely distinct outcome is not an update to an existing native goal; apply [goal routing](goal-definition.md) before considering creation.

### Reconcile native updates

1. **Read** the actual native goal before changing it, using a supported host operation. Confirm identity, active state, compatible scope and any documented version or conditional-write token. An inconclusive read is unknown, not absence. Do not create a replacement because a read or update was uncertain.
2. **Compare** the requested change with what is already present. If it is already applied to the intended goal, do nothing. If native updates are unsupported or the desired change has no native representation, record permitted local progress. Do not pretend to change the authoritative native objective; report the native limitation and resolve any conflict before proceeding.
3. **Apply** only the intended change with the actual authorized host operation. Use its conditional-write support if available. A separate read and unconditional write are not atomic; do not retry an unconditional write to force a conflicting revision through. If a concurrent change is known or the affected state cannot be reconciled safely, preserve it and escalate.
4. **Confirm** with the mutation result or readback. After an ambiguous result, reread before any retry. If the intended state is already present, stop. Retry only when non-application is confirmed, the current goal still matches the expected state and the host supports a safe retry. Otherwise, report uncertainty without claiming success.

In explicitly enabled [Persistent Mode](persistent-mode.md), a private checkpoint preserves this supporting context. Local pause and resume control the coordinator. Confirm effects on running workers and the native Goal separately.

Use the [evidence and evaluation contract](goal-evaluation.md) before any completion decision. Targeted recovery is permitted only within existing authorization and [bounded retry rules](goal-recovery.md).
