# Automatic in-session Goal updates and completion

At each material checkpoint, present the criterion and gate report and reconcile any repair history using [Goal checkpoints](goal-checkpoint.md).

Use this guidance for a defined substantial or explicitly goal-backed task while Delegrix is active. Reconcile progress and assess completion automatically at the checkpoints below. Respect a user request for manual closure, a hold, or cancellation. This is a rule for the primary agent's active turn, not a background worker, timer, or polling loop. It does not create a Goal or grant any authority.

## Update at meaningful checkpoints

Run a checkpoint after accepting an integrated change, observing a validator or review result, finding or resolving a blocker, receiving a material requirement change, resuming the task, and before the completion report. Do not update for every edit, an unverified worker handoff, a planned test, or elapsed time alone.

1. Reconcile the current Goal identity, scope, revision (if available) and integrated subject. Under [Goal updates and lifecycle](goal-lifecycle.md#update-an-existing-goal), distinguish a progress update from a user-authorized change to the Goal contract. Do not weaken required criteria, change authority, or silently change the target.
2. Update only affected criterion states, actual evidence, blockers and next actions. Mark evidence stale when its subject, relevant inputs, validator or environment change. Keep unaffected evidence only when its applicability is justified. A worker claim or preflight result is not integrated verification.
3. For an authorized native update, follow [native reconciliation](goal-lifecycle.md#reconcile-native-updates). If the desired state is already present, do nothing. On ambiguous writes reread before retrying; on a conflicting revision stop and reconcile. If no supported operation is available, retain the allowed local record and describe native state separately.

## Automatically close only after all gates pass

Evaluate closure at the final checkpoint, after the remaining in-scope work has been integrated and verified. Do not close while a relevant integration or required check is pending. Apply the [completion gate](goal-evaluation.md#completion-gate): every mandatory criterion must have current passing evidence on the integrated subject, and all applicable independent review, validation, approval and policy gates must pass. No unresolved blocker, conflict, hold, cancellation, or relevant uncertain outcome may remain. If the user requests manual closure, report readiness and leave the Goal open.

When these conditions hold, record local completion and report the evidence. For an existing native goal, close it only through a supported, authorized operation after confirming the currently observed goal is the intended active goal and still matches the evaluated contract. Use conditional updates when supported and confirm the result. If readback shows it already closed as intended, do not write again. If the native state is unsupported, inaccessible or uncertain, report only the local assessment and the actual native limitation. Do not treat local completion as proof of native closure.

Automatic checkpointing cannot authorize new subagents, additional scope, merges, releases, deployments, destructive actions, or external changes. Do not start another task or schedule work to keep a Goal alive.

## Manual acceptance scenarios

These are expected decisions, not observed native-host results. Capture the host, integrated subject, actual tool calls, results and readback. The package checks do not execute this workflow.

| Scenario | Expected decision |
| --- | --- |
| All work is integrated, mandatory criteria and applicable gates pass on current evidence, and the intended active native goal supports authorized closure. | Close the Goal once; confirm and report local and native completion separately. |
| An integrated change makes a required criterion stale, or required review is missing. | Update the affected status; do not close, even if a worker or a previous run reported a pass. |
| Everything passes locally, but the host does not support native Goal access or closure. | Report local completion and the native limitation; make no native write. |
| A closure attempt times out, and readback shows completion already applied to the intended goal and contract. | Confirm it by readback and do not write again. If instead readback is inconclusive or shows a conflict, do not blindly retry. |
| The user asks to hold or to close manually. | Honor that instruction; leave the Goal open even when all other checks pass. |
