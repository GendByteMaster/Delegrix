# Delegrix — task-local Goal

Define or reuse this contract after ForgeGuard startup and before ForgeScope review and subagent dispatch. Keep it within the CURRENT task.

```text
Goal:
- Outcome: observable final state
- Target: module, artifact, behavior or environment
- Success criteria: binary or meaningful quantitative acceptance threshold
- Evidence: actual tests, diffs, build, reviews or observations
- In scope: authorized changes
- Out of scope: prohibited/unrelated changes
- Stop / escalate: permission limits, failed validator, important risks or blocked dependencies
```

- Check for a compatible existing goal in the current task before generating another.
- For routine work, use concise local criteria without creating native goal state.
- Follow the [goal architecture contract](../references/goal-architecture.md) and installed ForgeGuard policy when applicable. Create native goal state only for explicit goal-backed intent after inspecting existing state and confirming host support. Never invent `create_goal` or similar APIs.
- Never create a separate task, chat, thread, worktree or worker solely for goal definition/storage.
- A Goal does not grant permission to launch subagents, bypass risks, merge, release or deploy.
- For substantial or explicit goal-backed work, use [goal definition](../references/goal-definition.md), [lifecycle](../references/goal-lifecycle.md) and [evaluation](../references/goal-evaluation.md). Keep the expanded record in the current task.
- Reconcile the actual end state against the Goal and report unmet success conditions. Update the existing Goal at meaningful checkpoints using [Goal updates and lifecycle](../references/goal-lifecycle.md#update-an-existing-goal).

## Expanded criterion record (when justified)

```text
Criterion: C1
Required: yes/no
Predicate and threshold:
Evidence method:
Status: pending / passed / failed / blocked / stale
Observed evidence and result:
Subject revision / dirty changes / relevant environment:
Limitations / next action:
```

Use stable IDs. Do not silently downgrade required criteria. The record supports the authoritative goal; it is not a second persistent goal.

## Completion check

For substantial or explicitly goal-backed work, keep this compact report in the current task. A preflight pass and a worker handoff are inputs, not final evidence. Update it at [automatic checkpoints](../references/goal-automation.md) and use the latest evidence at closure.

- Goal identity and current contract revision (if tracked):
- Local decision: completed / incomplete / blocked / cancelled
- Native state: confirmed / unchanged / unsupported / unknown, with observed state if available
- Applicable approval and review gates: passed / unmet

| Criterion ID | Required? | State | Observed evidence | Subject and environment | Blocking reason / kind | Next action |
| --- | --- | --- | --- | --- | --- | --- |
| C1 | yes | pending | None yet | Current integrated revision or exact diff, relevant inputs and environment | Verification not run | Run the criterion validator |

Every required criterion needs current evidence on the integrated subject. Mark invalidated evidence stale; keep missing prerequisites blocked. Say which checks were not run and why. Use the actual host's response or readback when describing native state; a local decision is not evidence of a native update.

Show all unresolved required checks and gates together. When an agent attempts a repair, retain the original result, scoped change, checks actually rerun and observed outcomes; link the attempts by criterion and check IDs. See [the checkpoint guide](../references/goal-checkpoint.md).
