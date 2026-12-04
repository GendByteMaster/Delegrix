# Criterion evidence and completion

Use with [goal definition](goal-definition.md) and [goal lifecycle](goal-lifecycle.md). This is an instruction-level evaluation contract. It does not execute tests or prove host behavior.

## Evidence mapping

For each required criterion, identify what would establish its predicate and inspect the actual result. A compact task-local record may contain:

- Criterion ID and expected predicate/threshold.
- Evidence kind and reference: executed command plus result, inspected diff or artifact, observed behavior, measured sample, or reviewed source and finding.
- Subject identity: relevant revision and dirty changes, artifact/version or exact inspected source; environment and inputs when they affect validity.
- Observed result, limitations, and status (pending, passed, failed, blocked, stale).
- Dependency or invalidation reason when relevant.

Use existing task context, host-supported state, or established repository workflow; no mandatory new database, ledger file or separate task. Avoid credentials and unrelated private data in evidence.

## Evidence hierarchy is contextual

A static check can prove static structure but not live behavior. CI results apply to the revision and environment actually tested. Runtime evidence must come from observed execution; passing a JSON plan does not prove consent or worker execution. A source citation can support research but cannot prove a code change. Independent reviewer findings must be checked against the integrated subject. If a test cannot be run, say why and report what remains unverified. Do not replace a required validator with a weaker check merely to obtain a pass.

## Completion gate

Before reporting completion:
1. Confirm current user intent, scope and applicable risk/approval gates.
2. Inspect integrated changes and re-evaluate evidence freshness and relevant dependencies.
3. Require every mandatory criterion to be passed with sufficient current evidence. Optional criteria may remain unmet and must be disclosed when relevant. No required criteria may be dropped silently. Confirmed material findings affecting mandatory criteria and required independent/specialist review remain completion gates; a passing test cannot substitute for those gates.
4. If any mandatory criterion is failed, stale, pending or blocked, do not report completed. Choose [bounded repair](goal-recovery.md) when authorized and useful, otherwise report blocked or incomplete with exact remaining conditions.
5. Primary agent owns the final decision. If native completion is supported and authorized, follow the actual host tool contract only after the gate passes; confirm the result. If native completion cannot be confirmed, distinguish the local assessment from native status.

After final integration, apply the [automatic checkpoint and completion rule](goal-automation.md#automatically-close-only-after-all-gates-pass). Automatic completion never bypasses this gate.

## Report local verification and native state separately

Use the [completion check](../assets/task-goal.md#completion-check) for substantial or explicitly goal-backed work. For each required criterion, report its ID, state, actual evidence, subject (including relevant dirty changes), environment and next action when it is not passed. A worker's report, a preflight pass, or an installation check can establish only what was actually checked. A missing runtime leaves a runtime criterion blocked even if static and installer checks passed. Do not repair implementation merely to make an unavailable check appear passed.

Before mutating a native completion state, confirm that it is the intended active goal and still matches the evaluated contract. Use the same [native reconciliation rules](goal-lifecycle.md#reconcile-native-updates), including readback for an ambiguous result and no blind overwrite on a conflict. Report the local decision independently of the observed native state. If native status is unknown or unsupported, do not claim native completion.

See [manual Goal regression scenarios](goal-regression-scenarios.md) for cases to replay on a supported host.

## Example (illustrative, not a test result)

| Criterion | Required | Evidence | State |
| --- | --- | --- | --- |
| C1: Regression fixed | yes | Integrated regression test passed on current revision | passed |
| C2: Public API compatibility | yes | Prior verification; interface subsequently changed | stale |
| C3: Optional refactor | no | Not attempted | pending |

Decision: not completed. Reverify C2 against the integrated subject. C3 is not a substitute for C2. Do not report production or release readiness without separate applicable gates.
