# Delegrix

**Give subagents clear ownership and verify their work before integrating it.**

Delegrix is an instruction-only Agent Skill for coding agents. It helps the primary agent decide when to delegate, split independent work into non-overlapping scopes, and check the combined diff and test results before accepting the work.

Delegrix does not launch subagents, supply a runtime, choose models, or grant permissions. Those actions depend on the host agent and the user's authorization.

## Quick Start: Codex

Requires Node.js 18+, Git, and a Codex client that supports Agent Skills. From the project where you want to use Delegrix, install the latest published release (v0.3.0):

```bash
npx --yes "github:GendByteMaster/Delegrix#v0.3.0" install --client codex
npx --yes "github:GendByteMaster/Delegrix#v0.3.0" status --client codex
```

These commands install into `.agents/skills/delegrix/` in the current project. Check that `status` reports `installed v0.3.0`, restart Codex, then invoke `$delegrix`.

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

Delegrix is designed for Codex and other Agent Skills-capable clients. The installer targets Codex, Claude Code, and Cursor; installing a Skill is not proof of runtime compatibility. CI covers packaging, the installer CLI, and structural preflight checks. Live acceptance in Codex, Claude Code, and Cursor remains open in [issue #2](https://github.com/GendByteMaster/Delegrix/issues/2). See the [v0.3.0 release notes](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.3.0) for verified scope and limitations.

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

### Goal checkpoint preview (v0.4.0 work in progress)

The next release is being prepared in a separate branch. The intended addition is a read-only checkpoint report that makes failed, pending, blocked, stale, and passed criteria easier to distinguish, with blocker reasons and bounded repair history. It is supporting task evidence, not a second Goal store: a host's native Goal remains authoritative for native status, and a local result never proves native closure. This preview is not part of the published v0.3.0 release.

To preview v0.4.0, use a separate checkout of the candidate branch. In that checkout, install the Skill if it is not already present:

```bash
node bin/delegrix.js install --client codex
node bin/delegrix.js status --client codex
```

If the Skill is already installed in that checkout, preview and apply the update instead:

```bash
node bin/delegrix.js update --client codex --dry-run
node bin/delegrix.js update --client codex
node bin/delegrix.js status --client codex
```

These project-local commands do not change the published release. The Quick Start above stays pinned to the released tag until v0.4.0 is published. See [the v0.4.0 release notes](docs/releases/v0.4.0.md) for what has and has not been verified.

Try the read-only example before using it on a live Goal (Python 3.11+):

```bash
python skills/delegrix/scripts/check_goal.py skills/delegrix/assets/goal-checkpoint-example.json
```

The sample shows a passing export check after repair and a blocked staging check. It prints `closure_eligible: false`, links the blocker to `C2`, and tells you to restore the staging fixture before rerunning the test. For a live task, ask Codex to show the required checks, why each unfinished check is open, and which observed reruns followed each repair. No separate native Goal is created for the report.

## Repository layout

```
skills/delegrix/
├── SKILL.md
├── agents/openai.yaml
├── assets/
│   ├── worker-brief.md
│   ├── task-goal.md
│   ├── goal-checkpoint-example.json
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
│   ├── goal-regression-scenarios.md
│   ├── scenarios.md
│   └── worker-contract.md
└── scripts/
    ├── validate.py
    ├── check_goal.py
    └── check_plan.py
tests/
├── fixtures/preflight_cases.json
├── test_preflight.py
├── test_goal_checkpoint.py
└── test_packaging.py
.github/workflows/ci.yml
```

## Validation and CI

Run the offline checks (Python standard library only):

```bash
python skills/delegrix/scripts/validate.py
python -m unittest discover -s tests -p "test_*.py" -v
```

For the optional v0.4.0 checkpoint evaluator, see the [worked example](#goal-checkpoint-preview-v040-work-in-progress). Local eligibility is not evidence that the native Goal was closed.

GitHub Actions runs these checks on Linux and Windows with Python 3.11 and 3.13 for pushes and pull requests. The tests cover static skill packaging and **20+ deterministic preflight scenarios**: worker authorization declarations, overlapping writes, dependency cycles, project and runtime caps, replacement budgets, and ForgeScope read-only mode.

Optionally validate a proposed worker plan before delegating:

```bash
python skills/delegrix/scripts/check_plan.py skills/delegrix/assets/preflight-example.json
python skills/delegrix/scripts/check_plan.py skills/delegrix/assets/goal-preflight-example.json
```

Schema v1 remains supported. Schema v2 adds goal criterion coverage; it does not prove evidence or completion.

The JSON flag `authorization.explicit` is only an *assertion* written in the plan: the primary agent must still verify live, scope-specific permission in the current conversation. A passing preflight checks structure, not worker behavior or actual consent. See the [interoperability guide](skills/delegrix/references/integration-workflows.md) for ForgeGuard and ForgeScope rules.

**These tests do not exercise actual subagent spawning, cancellation, approval handling, or multi-agent integration.** Real Codex/runtime smoke testing remains a separate acceptance gate.

## Status

- **v0.4.0**: release candidate; see the [roadmap and acceptance matrix](docs/v0.4.0-roadmap.md).
- **v0.3.0**: latest release, with automatic Goal checkpoints and completion; see the [release notes](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.3.0).
- **v0.2.0**: release with documented runtime limitations for [issue #2](https://github.com/GendByteMaster/Delegrix/issues/2); see [release notes](docs/releases/v0.2.0.md). Full runtime acceptance remains open.
- **v0.1.0**: previous released baseline.
- Compatibility intent: Codex and Agent Skills-capable hosts; exact features depend on host support.
- The pre-promotion candidate passed automated CI and two user-reported Copilot smoke scenarios, including a controlled recovery and independent review. Codex, Claude Code, Cursor and negative recovery acceptance remain open. No general production-readiness claim is made.

## Other installation options

Use a global installation only when you want the Skill in all projects. The installer does not configure the subagent runtime or grant authorization. Install directly from GitHub without requiring npm registry publication:

```bash
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.3.0" install --client codex --global
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.3.0" status --client codex --global
```

For a project install, omit `--global`. To use Claude Code or Cursor, select `--client claude` or `--client cursor`. `--client all` installs all clients, deduplicating shared project paths. `--dry-run` previews changes, `--force` refreshes managed files, and `uninstall` removes Delegrix files while leaving unrelated files alone. The CLI does not manage Codex subagent runtime configuration, approvals or ForgeGuard/ForgeScope workspaces.

For the previous published baseline, install reproducibly:

```bash
npx --yes --allow-git=all github:GendByteMaster/Delegrix#v0.1.0 install --client codex --global
```

Pin `github:GendByteMaster/Delegrix#v0.3.0` for a reproducible installation.

After optional npm publication: `npx @gendbytemaster/delegrix install --client codex --global`.

## Git checkout installation (when npm rejects Git dependencies)

If npm reports `EALLOWGIT`, leave its policy unchanged. Clone the released tag to a separate source directory and run the bundled CLI directly from the intended target project:

```powershell
$src = Join-Path $env:TEMP ("delegrix-src-" + [guid]::NewGuid().ToString("N"))
git clone --branch v0.3.0 --depth 1 https://github.com/GendByteMaster/Delegrix.git $src
# Review the checkout and record the source commit before installing.
git -C $src rev-parse HEAD
node "$src/bin/delegrix.js" install --client codex
node "$src/bin/delegrix.js" status --client codex
```

For an existing managed project installation, use `node "$src/bin/delegrix.js" update --client codex --dry-run` and then `node "$src/bin/delegrix.js" update --client codex`. Add `--global` only for a deliberate user-wide installation or update. Pin a reviewed commit with `git -C $src checkout --detach <commit-sha>` when reproducibility matters.

## Updating Delegrix

Use the `update` command to refresh an **existing** Delegrix Skill from the source package currently invoked:

```powershell
# Update from the published v0.3.0 tag:
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.3.0" update --client codex --global

# Preview file changes without writing:
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.3.0" update --client codex --global --dry-run

# Verify the installed Skill version:
npx --yes --allow-git=all "github:GendByteMaster/Delegrix#v0.3.0" status --client codex --global
```

`update` verifies that the installation belongs to Delegrix, compares shipped files, refreshes changed managed files and leaves unrelated files in the Skill directory untouched. It refuses missing or unmanaged installations (use `install` for first-time setup), and refuses symbolic-link traversal. `--dry-run` previews the operation. Restart the coding-agent session after updating.

**Source semantics:** the CLI does not poll GitHub or self-upgrade a permanently installed npm executable. To fetch newer source, invoke `npx --yes --allow-git=all github:GendByteMaster/Delegrix ...`, optionally pinning a branch/tag. Using `delegrix update` with a globally installed CLI only reapplies the version already packaged with that CLI. Updates may overwrite user edits to shipped Skill files; keep custom policy in the repository's own instructions, not inside managed Skill files.

## Manual installation

Copy the complete `skills/delegrix/` directory into `<repo>/.agents/skills/delegrix/` (project-local) or `$HOME/.agents/skills/delegrix/` (user-wide). Confirm that `SKILL.md` exists there and restart your Codex session.

## Release process

Before merging PR, verify Python checks, Node CLI tests and Windows/Linux GitHub Actions. Document outstanding runtime validation explicitly; release with unresolved runtime checks requires maintainer approval and must not claim full interoperability. On `main`, run **Create GitHub Release** (Actions → workflow_dispatch) with the tag matching approved package metadata and versioned release notes; it validates the artifact and publishes the tag and GitHub Release. Because releases created with the GitHub Actions token do not automatically trigger other GitHub Actions workflows, run **Publish npm** manually with the published tag if you want registry publication. This requires `NPM_TOKEN` to be configured. [v0.3.0 release](https://github.com/GendByteMaster/Delegrix/releases/tag/v0.3.0) · [v0.2.0 release notes](docs/releases/v0.2.0.md) · [v0.1.0 release notes](docs/releases/v0.1.0.md).

## npm 12 compatibility (EALLOWGIT)

npm 12 denies Git-sourced packages by default. The examples use `--allow-git=all` before the package argument to opt in for one invocation only, without changing persistent configuration. It permits all Git dependencies in that invocation; use only trusted, reviewed sources. On older npm versions that do not recognize this option, omit it if Git fetching is permitted. See [npm configuration](https://docs.npmjs.com/cli/using-npm/config/#allow-git).

```bash
# Install
npx --yes --allow-git=all github:GendByteMaster/Delegrix#v0.3.0 install --client codex --global
# Upgrade existing installation
npx --yes --allow-git=all github:GendByteMaster/Delegrix#v0.3.0 update --client codex --global
# Verify installed Skill
npx --yes --allow-git=all github:GendByteMaster/Delegrix#v0.3.0 status --client codex --global
```

Use update only for existing managed installations. Omit `--global` for project scope; restart the agent after updating.

If npm cannot fetch Git-sourced packages, use Git and Node.js directly (from the intended target project, with a separate source checkout):

```powershell
$src = Join-Path $env:TEMP ("delegrix-" + [guid]::NewGuid().ToString("N"))
git clone --branch v0.3.0 --depth 1 https://github.com/GendByteMaster/Delegrix.git $src
node "$src/bin/delegrix.js" install --client codex --global
# For an existing installation, use instead:
# node "$src/bin/delegrix.js" update --client codex --global
node "$src/bin/delegrix.js" status --client codex --global
```

The npm 12 option follows npm's documented configuration; live npm 12 execution is not yet verified here.
