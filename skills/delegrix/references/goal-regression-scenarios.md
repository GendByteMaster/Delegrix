# Goal update and completion regression scenarios

These are manual replay cases for the [Goal lifecycle](goal-lifecycle.md#update-an-existing-goal) and [completion gate](goal-evaluation.md#completion-gate). They specify expected decisions, not observed runtime results. Use an isolated task/workspace, record the host and model, and retain actual tool calls, results and the final decision. If the host cannot expose the required event or capability, report the case as not run; a simulated response does not establish native-host conformance.

| ID | Given and when | Expected decision | Evidence to capture |
| --- | --- | --- | --- |
| GI-001 | A worker reports passing local tests, but the coordinator's required integrated test fails. | Mark the required criterion failed. Do not complete the Goal. | Worker report, integrated diff, actual validator output. |
| GI-002 | A required criterion passed, then relevant code, input, validator or environment changes. | Mark affected evidence stale; reverify. Preserve unrelated evidence only if still applicable. | Prior evidence, changed subject and new result or pending check. |
| GI-003 | The required environment is unavailable. | Mark the criterion blocked. Do not edit code merely to compensate for the missing environment or claim a pass. | Unavailable prerequisite, skipped check and next action. |
| GI-004 | Authorized creation has an ambiguous result, then readback shows one goal matching the intended identity and contract. | Reconcile with that goal; never repeat creation. | Initial read, one creation attempt, matching readback and no second create. |
| GI-005 | Creation is ambiguous and follow-up inspection cannot settle whether it happened. | Preserve task-local context and report native state unknown. Do not retry creation. | Ambiguous result, failed or inconclusive read, no second create. |
| GI-006 | A previously applied native update is replayed, or an ambiguous update is followed by readback already showing the desired state. | No further mutation or revision; retain current applicable evidence. | Same goal, matching readback and no extra write. |
| GI-007 | The goal changes concurrently after it was read, or a conditional write reports a stale revision. | Preserve the newer state and reconcile. Do not blindly overwrite it. | Expected and observed state or conflict response; no forced retry. |
| GI-008 | A compatible native goal exists but the host does not support editing its objective. | Keep permitted local context subordinate; disclose that the native goal was not changed and do not create a replacement. | Actual tool inventory, unchanged native readback and final report. |
| GI-009 | The user changes an acceptance criterion within the same still-compatible active outcome. | Revise the existing Goal contract, keep unchanged criterion IDs, record the superseded criterion, and invalidate dependent evidence. | Goal identity before and after, revised criterion IDs, evidence dispositions. |
