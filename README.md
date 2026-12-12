# Delegrix

**Give subagents clear ownership and verify their work before integrating it.**

Delegrix is an Agent Skill for coding agents. It helps the primary agent decide when to delegate, split independent work into non-overlapping scopes, and check the combined diff and test results before accepting the work.

The default workflow remains instruction-only. This checkout also includes an opt-in [Persistent Mode](#persistent-mode) for resuming one Goal. The host controls execution, isolation and permissions.

## Quick Start: Codex

Requires Node.js 18+, Git, and a Codex client that supports Agent Skills. From the project where you want to use Delegrix, install the latest published release (v0.4.0):

```bash
npx --yes "github:GendByteMaster/Delegrix#v0.4.0" install --client codex
npx --yes "github:GendByteMaster/Delegrix#v0.4.0" status --client codex
```

These commands install into `.agents/skills/delegrix/` in the current project. Check that `status` reports `installed v0.4.0`, restart Codex, then invoke `$delegrix`.

If npm blocks Git-sourced packages (for example, npm 12 reports `EALLOWGIT`), use [Git + Node.js installation](#git-checkout-installation-when-npm-rejects-git-dependencies). You don't need to change your npm security policy.

## First task: document and test a CLI behavior

To try the example as written, run the Quick Start in a local checkout of Delegrix. The example changes only documentation and one test file.

```text
Use $delegrix to document how the Delegrix CLI status command behaves with and
without the Skill installed, and add a test for the missing case.

I authorize up to two subagents for this task only. Inspect the repository first.
If the work is independent and the host supports delegation:
- Worker 1 owns README.md only. Document status for an installed and missing Skill.
- Worker 2 owns test/cli.test.js only. Test status in a project with no Skill installed.

Do not change the CLI implementation. If delegation is unavailable or the work
turns out to be coupled, do it sequentially. If you reuse this prompt without
the authorization sentence, complete the work without spawning subagents.

As the primary agent, review the combined diff, run npm test, and report which
files changed, why you delegated or worked sequentially, and what the tests verified.
```

## Compatibility

Delegrix is designed for Codex and other Agent Skills-capable clients. The installer targets Codex, Claude Code, and Cursor; installing a Skill is not proof of runtime compatibility. CI covers packaging, the installer CLI, and structural preflight checks. Live acceptance in Codex, Claude Code, and Cursor remains open in [issue #2](https://github.com/GendByteMaster/Delegrix/issues/2). See the [v0.4.0 release notes](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.4.0) for verified scope and limitations.

## Optional integrations

Delegrix works on its own. Companion Skills are optional.

- **[ForgeGuard](https://github.com/GendByteMaster/ForgeGuard)**: engineering guardrails, user authorization, risk gates, applicable goal policy, verification policy and delegation decision policy, when installed.
- **[ForgeScope](https://github.com/GendByteMaster/ForgeScope)**: broad engineering reviews, issue prioritization and evidence-based findings; Delegrix can help partition authorized specialist review work.
- **[EngSense](https://github.com/GendByteMaster/EngSense)**: optional engineering judgment for material strategy, decomposition and repair decisions.
- **Delegrix**: measurable goals, criterion-linked delegation, evidence tracking, bounded recovery, and integration checks.
- **Project `AGENTS.md`**: local instructions and any stricter team-size, security or verification rules. Repository instructions never themselves authorize subagent spawning.

**Automatic startup:** when invoked, Delegrix proactively activates installed ForgeGuard first, defines/reuses a measurable Goal in the CURRENT task, then activates installed ForgeScope for proportionate review. If no host-native Skill invocation exists, it loads installed Skill instructions rather than inventing process execution. ForgeGuard and ForgeScope remain optional and are attempted by default. EngSense is consulted conditionally; missing companions never grant permissions or satisfy mandatory gates.

See [Goal contract](skills/delegrix/assets/task-goal.md) and [integration workflows](skills/delegrix/references/integration-workflows.md) for behavior with ForgeGuard alone, ForgeScope alone, both together, or neither. These are **instruction-level integrations**: no hidden API calls, dependency on their CLI installers, or automatic modification of their state.

## Goal Intelligence v2

Use a single logical goal within the current task. Native goal creation requires explicit goal-backed intent, confirmed absence of a compatible active goal and supported host tools. Routine work uses concise local criteria. No extra task, thread, goal database or automatic worker launch is required.

- [Goal definition and routing](skills/delegrix/references/goal-definition.md)
- [Lifecycle, evidence freshness and drift](skills/delegrix/references/goal-lifecycle.md)
- [Criterion-linked decomposition](skills/delegrix/references/goal-decomposition.md)
- [Evaluation and completion gate](skills/delegrix/references/goal-evaluation.md)
- [EngSense integration](skills/delegrix/references/engsense-interop.md)
- [Bounded recovery](skills/delegrix/references/goal-recovery.md)

A worker contributes to criteria; the primary agent verifies the integrated result. All mandatory criteria and applicable review/approval gates must pass. Default repair limits are two attempts per episode and four per goal, with stricter policies taking precedence.

### Automatic mode (v0.3.0)

In an active session, Delegrix reconciles the Goal after integrated work, observed tests or reviews, meaningful changes and blockers, and when work resumes. It updates affected evidence without silently changing requirements, starting another task, or granting permissions.

Completion is assessed after final integration. Every required criterion needs current evidence, and all applicable review and approval gates must pass. If a native Goal operation is supported and authorized, the agent can close the active Goal without a separate completion prompt and confirms the result. Otherwise it reports only its local assessment. A conflict, unclear write result, blocker, or user hold prevents an unverified close.

See the [automatic workflow](skills/delegrix/references/goal-automation.md) and [v0.3.0 release notes](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.3.0) for checkout-based installation and verification limits.

### Goal checkpoints and repair history (v0.4.0)

The checkpoint report shows which required criteria are passed, failed, pending, blocked or stale, along with the next action and bounded repair history. The optional evaluator reads the task record without changing it or calling Codex. The host's native Goal remains authoritative; a local eligibility decision never proves that the native Goal was closed.

Try the read-only example before using it on a live Goal (Python 3.11+):

```bash
python skills/delegrix/scripts/check_goal.py skills/delegrix/assets/goal-checkpoint-example.json
```

The sample shows a passing export check after repair and a blocked staging check. It prints `closure_eligible: false`, links the blocker to `C2`, and tells you to restore the staging fixture before rerunning the test. For a live task, ask Codex to show the required checks, why each unfinished check is open, and which observed reruns followed each repair. No separate native Goal is created for the report.

## Persistent Mode

Use this **unreleased checkout** for Persistent Mode. The published v0.4.0 installation above predates this feature. Installing the Skill, invoking `$delegrix`, and running the existing checkers leave persistence off.

With Python 3.11+ and SQLite support, try a local example in a private directory outside the checkout.

```bash
state="$(mktemp -d)/goal.sqlite"
helper=skills/delegrix/scripts/persistent.py
python -B "$helper" start "$state" skills/delegrix/assets/persistent-example.json
python -B "$helper" apply "$state" - <<'JSON'
{"id":"pause-1","goal_id":"delegrix-tests","revision":"1","version":0,"action":"pause"}
JSON
python -B "$helper" status "$state"
```

Keep the path and use [the resume example](skills/delegrix/references/persistent-mode.md#pause-recover-and-resume) to continue from the first unfinished check. Choose durable, coordinator-only storage for real work. A temporary directory can disappear.

The [Persistent Mode guide](skills/delegrix/references/persistent-mode.md) covers approval gates, evidence, bounded repairs, cancellation and the Python host adapter. A trusted adapter can submit dependency-ready work after checking live authorization and host support. The standalone command has no native host connection. It cannot restart Codex, keep a machine alive or guarantee multi-day execution.

## Repository layout

```
skills/delegrix/
├── SKILL.md
├── agents/openai.yaml
├── assets/
│   ├── worker-brief.md
│   ├── task-goal.md
│   ├── goal-checkpoint-example.json
│   ├── persistent-example.json
│   ├── persistent-plan-example.json
│   ├── handoff.md
│   ├── preflight-example.json
│   └── goal-preflight-example.json
├── references/
│   ├── integration-workflows.md
│   ├── decision.md
│   ├── dispatch-integration.md
│   ├── forgeguard-interop.md
│   ├── engsense-interop.md
│   ├── goal-architecture.md
│   ├── goal-definition.md
│   ├── goal-lifecycle.md
│   ├── goal-decomposition.md
│   ├── goal-evaluation.md
│   ├── goal-recovery.md
│   ├── goal-automation.md
│   ├── goal-checkpoint.md
│   ├── persistent-mode.md
│   ├── goal-regression-scenarios.md
│   ├── scenarios.md
│   └── worker-contract.md
└── scripts/
    ├── validate.py
    ├── persistent.py
    ├── persistent_goal.py
    ├── persistent_native.py
    ├── persistent_store.py
    ├── persistent_workers.py
    ├── check_goal.py
    └── check_plan.py
tests/
├── fixtures/preflight_cases.json
├── test_preflight.py
├── test_goal_checkpoint.py
├── test_persistent.py
├── test_persistent_native.py
├── test_persistent_workers.py
├── persistent_support.py
└── test_packaging.py
.github/workflows/ci.yml
```

## Validation and CI

Run the offline checks (Python standard library only):

```bash
python skills/delegrix/scripts/validate.py
python -m unittest discover -s tests -p "test_*.py" -v
```

For the optional v0.4.0 checkpoint evaluator, see the [worked example](#goal-checkpoints-and-repair-history-v040). Local eligibility is not evidence that the native Goal was closed.

GitHub Actions runs these checks on Linux and Windows with Python 3.11 and 3.13 for pushes and pull requests. The tests cover static skill packaging and **20+ deterministic preflight scenarios**: worker authorization declarations, overlapping writes, dependency cycles, project and runtime caps, replacement budgets, and ForgeScope read-only mode.

Optionally validate a proposed worker plan before delegating:

```bash
python skills/delegrix/scripts/check_plan.py skills/delegrix/assets/preflight-example.json
python skills/delegrix/scripts/check_plan.py skills/delegrix/assets/goal-preflight-example.json
```

Schema v1 remains supported. Schema v2 adds goal criterion coverage; it does not prove evidence or completion.

The JSON flag `authorization.explicit` is only an *assertion* written in the plan: the primary agent must still verify live, scope-specific permission in the current conversation. A passing preflight checks structure, not worker behavior or actual consent. See the [interoperability guide](skills/delegrix/references/integration-workflows.md) for ForgeGuard and ForgeScope rules.

Persistent tests exercise real local process exits, SQLite recovery and competing writes. The worker and native Goal tests use a **simulated host** for launches, authorization, control and conditional updates. Real Codex/runtime smoke testing remains a separate acceptance gate.

## Status

- **v0.4.0**: latest release, with visible blockers and bounded repair history; see the [release notes](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.4.0).
- **v0.3.0**: previous release, with automatic Goal checkpoints and completion; see the [release notes](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.3.0).
- **v0.2.0**: release with documented runtime limitations for [issue #2](https://github.com/GendByteMaster/Delegrix/issues/2); see [release notes](docs/releases/v0.2.0.md). Full runtime acceptance remains open.
- **v0.1.0**: previous released baseline.
- Compatibility intent: Codex and Agent Skills-capable hosts; exact features depend on host support.
- The pre-promotion candidate passed automated CI and two user-reported Copilot smoke scenarios, including a controlled recovery and independent review. Codex, Claude Code, Cursor and negative recovery acceptance remain open. No general production-readiness claim is made.

## Other installation options

Use a global installation only when you want the Skill in all projects. The installer does not configure the subagent runtime or grant authorization. Install directly from GitHub without requiring npm registry publication:

```bash
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.4.0" install --client codex --global
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.4.0" status --client codex --global
```

For a project install, omit `--global`. To use Claude Code or Cursor, select `--client claude` or `--client cursor`. `--client all` installs all clients, deduplicating shared project paths. `--dry-run` previews changes, `--force` refreshes managed files, and `uninstall` removes Delegrix files while leaving unrelated files alone. The CLI does not manage Codex subagent runtime configuration, approvals or ForgeGuard/ForgeScope workspaces.

For the previous published baseline, install reproducibly:

```bash
npx --yes --allow-git=all github:GendByteMaster/Delegrix#v0.1.0 install --client codex --global
```

Pin `github:GendByteMaster/Delegrix#v0.4.0` for a reproducible installation.

After optional npm publication: `npx @gendbytemaster/delegrix install --client codex --global`.

## Git checkout installation (when npm rejects Git dependencies)

If npm reports `EALLOWGIT`, leave its policy unchanged. Clone the released tag to a separate source directory and run the bundled CLI directly from the intended target project:

```powershell
$src = Join-Path $env:TEMP ("delegrix-src-" + [guid]::NewGuid().ToString("N"))
git clone --branch v0.4.0 --depth 1 https://github.com/GendByteMaster/Delegrix.git $src
# Review the checkout and record the source commit before installing.
git -C $src rev-parse HEAD
node "$src/bin/delegrix.js" install --client codex
node "$src/bin/delegrix.js" status --client codex
```

For an existing managed project installation, use `node "$src/bin/delegrix.js" update --client codex --dry-run` and then `node "$src/bin/delegrix.js" update --client codex`. Add `--global` only for a deliberate user-wide installation or update. Pin a reviewed commit with `git -C $src checkout --detach <commit-sha>` when reproducibility matters.

## Updating Delegrix

Use the `update` command to refresh an **existing** Delegrix Skill from the source package currently invoked:

```powershell
# Update from the published v0.4.0 tag:
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.4.0" update --client codex --global

# Preview file changes without writing:
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.4.0" update --client codex --global --dry-run

# Verify the installed Skill version:
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.4.0" status --client codex --global
```

`update` verifies that the installation belongs to Delegrix, compares shipped files, refreshes changed managed files and leaves unrelated files in the Skill directory untouched. It refuses missing or unmanaged installations (use `install` for first-time setup), and refuses symbolic-link traversal. `--dry-run` previews the operation. Restart the coding-agent session after updating.

**Source semantics:** the CLI does not poll GitHub or self-upgrade a permanently installed npm executable. To fetch newer source, invoke `npx --yes --allow-git=all github:GendByteMaster/Delegrix ...`, optionally pinning a branch/tag. Using `delegrix update` with a globally installed CLI only reapplies the version already packaged with that CLI. Updates may overwrite user edits to shipped Skill files; keep custom policy in the repository's own instructions, not inside managed Skill files.

## Manual installation

Copy the complete `skills/delegrix/` directory into `<repo>/.agents/skills/delegrix/` (project-local) or `$HOME/.agents/skills/delegrix/` (user-wide). Confirm that `SKILL.md` exists there and restart your Codex session.

## Release process

Before merging PR, verify Python checks, Node CLI tests and Windows/Linux GitHub Actions. Document outstanding runtime validation explicitly; release with unresolved runtime checks requires maintainer approval and must not claim full interoperability. On `main`, run **Create GitHub Release** (Actions → workflow_dispatch) with the tag matching approved package metadata and versioned release notes; it validates the artifact and publishes the tag and GitHub Release. A GitHub Release never triggers this repository's npm workflow. If registry publication is intended, explicitly run **Publish npm** (Actions → workflow_dispatch) with the published tag. The workflow retains its validation and requires the repository's configured npm credentials. [v0.4.0 release](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.4.0) · [v0.3.0 release](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.3.0) · [v0.2.0 release notes](docs/releases/v0.2.0.md) · [v0.1.0 release notes](docs/releases/v0.1.0.md).

## npm 12 compatibility (EALLOWGIT)

npm 12 denies Git-sourced packages by default. The examples use `--allow-git=all` before the package argument to opt in for one invocation only, without changing persistent configuration. It permits all Git dependencies in that invocation; use only trusted, reviewed sources. On older npm versions that do not recognize this option, omit it if Git fetching is permitted. See [npm configuration](https://docs.npmjs.com/cli/using-npm/config/#allow-git).

```bash
# Install
npx --yes --allow-git=all github:GendByteMaster/Delegrix#v0.4.0 install --client codex --global
# Upgrade existing installation
npx --yes --allow-git=all github:GendByteMaster/Delegrix#v0.4.0 update --client codex --global
# Verify installed Skill
npx --yes --allow-git=all github:GendByteMaster/Delegrix#v0.4.0 status --client codex --global
```

Use update only for existing managed installations. Omit `--global` for project scope; restart the agent after updating.

If npm cannot fetch Git-sourced packages, use Git and Node.js directly (from the intended target project, with a separate source checkout):

```powershell
$src = Join-Path $env:TEMP ("delegrix-" + [guid]::NewGuid().ToString("N"))
git clone --branch v0.4.0 --depth 1 https://github.com/GendByteMaster/Delegrix.git $src
node "$src/bin/delegrix.js" install --client codex --global
# For an existing installation, use instead:
# node "$src/bin/delegrix.js" update --client codex --global
node "$src/bin/delegrix.js" status --client codex --global
```

The npm 12 option follows npm's documented configuration; live npm 12 execution is not yet verified here.
