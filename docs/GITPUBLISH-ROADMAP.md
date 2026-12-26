# GitPublish development roadmap and project history

This document records the feasibility investigation, implementation milestones, validation evidence and remaining development gates. It is not the installation or operating guide; see the [README](../README.md) and [complete user guide](GITPUBLISH-USER-GUIDE.md) for those.

## Development baseline

Version `0.1.0-alpha.8` is a development preview. The reviewed implementation includes M0–M6, including the synthetic multi-developer pilot. The [final implementation and history reconciliation audit](GITPUBLISH-RECONCILIATION.md) records the relationship between the reviewed implementation and the original development history. Production deployment and public package release are not certified.

### Remaining development and acceptance gates

The following are outstanding gates recorded in the existing technical and pilot reports, not a new committed schedule:

- Implement and review authenticated isolated public transport; repeat hosted GitHub acceptance and validate Azure DevOps on separate disposable repositories.
- Validate interactive Codex CLI and Claude Code workflows independently of skill installation tests.
- Validate least-privilege credential separation, atomic ref update contracts, private state protection and hosting permissions with real scoped identities.
- Strengthen historical DLP and recovery coverage, including dirty partial writes, power loss and backup-free orphan recovery.
- Complete the [production deployment checklist](GITPUBLISH-USER-GUIDE.md#7-production-deployment-gate-not-yet-certified) and obtain explicit distribution/release approval before production or public package distribution.

See the [M6 open deployment gates](GITPUBLISH-M6-RESULTS.md#open-gates) for evidence and qualifications.

## Milestone index

| Milestone | Scope | Evidence |
| --- | --- | --- |
| Feasibility Gates A–F | Reconciliation, isolated ancestry, verification and lifecycle experiments | [Feasibility plan](GITPUBLISH-TECHNICAL-FEASIBILITY.md) |
| M0 | .NET CLI foundation | [Results](GITPUBLISH-M0-RESULTS.md) |
| M1 | Initialization and policy | [Results](GITPUBLISH-M1-RESULTS.md) |
| M2 | Commit safety and Git Notes | [Results](GITPUBLISH-M2-RESULTS.md) |
| M2.1 | Worktree, hook, merge and scanner hardening | [Results](GITPUBLISH-M2.1-RESULTS.md) |
| M3 | Canonical snapshot and public import | [Results](GITPUBLISH-M3-RESULTS.md) |
| M4 | Durable publication | [Results](GITPUBLISH-M4-RESULTS.md) |
| M4.1 | Publication and recovery hardening | [Results](GITPUBLISH-M4.1-RESULTS.md) |
| M5 | Agent onboarding | [Results](GITPUBLISH-M5-RESULTS.md) |
| M6 | Synthetic multi-developer pilot | [Results](GITPUBLISH-M6-RESULTS.md) |
| Open-source readiness | Historical confidentiality review | [Review](GITPUBLISH-OPEN-SOURCE-READINESS.md) |
| Reconciliation | Reviewed implementation and original history audit | [Audit](GITPUBLISH-RECONCILIATION.md) |

## Historical feasibility and implementation notes

The notes below preserve the feasibility findings and milestone-specific implementation details previously recorded in the README. Consult the current user guide when running commands; historical evidence does not establish production readiness.

### Feasibility findings and M6 synthetic pilot

The product now includes read-only CLI diagnostics and bounded initialization preview/approved local pairing, managed commit hooks and verification, local canonical release preparation, reviewed upstream import, and explicit durable remote publication, recovery and user-level coding-agent skills. The Python experiments are **not a production tool**. The original twenty-four experimental case IDs passed on Linux with Python 3.12.16 and Git 2.56.1, including Gate A/B regressions and TC11–TC13 for bounded recovery, confidentiality and independent-developer coordination, plus TC14–TC16 for canonical public ancestry, Git Notes and mandatory verification, TC17–TC20 for native workflow, history rewrites, release policies and journaled canonical publication, and TC21–TC24 for initialization, complete release recovery, native private pushes and multi-developer operation. The merged PR #1 adds TC25–TC30 for its six review findings, which also passed during M0 review integration.

The original Gates A–C prototype uses independent disposable Git repositories and a paired synchronization checkpoint. Native Git manages both histories. Native `git merge-file` is used for non-overlapping text changes when both sides diverge. Privacy checks examine public commit trees and Git objects for synthetic confidential markers.

The investigation demonstrates paired worktrees, native merges, bounded resumable operations and a cooperative shared private Git state branch, including a simultaneous claim race. Hooks are bypassable; production permissions, cross-host orphaned-claim recovery, real crash durability, full filtering, Windows and hosting-specific behavior remain unproven. Rename-versus-edit safely stops instead of auto-merging. Do not use the experiment on real repositories.

Gate D validates an alternative: create canonical public commits on clean public ancestry, then fetch and merge their exact objects into private. Mark only private commits with Git Notes and verify the complete candidate public history before publication. Gate E adds bounded publication recovery of already-created canonical commits using the private claim branch and an atomic private branch+notes push. Normal commit routing by hooks alone is not established; a distinct release operation is recommended. One snapshot per release shares the release hash, not each intermediate development hash.

Gate F confirms the revised remote convention and bounded lifecycle from initialization to publication. It extends recovery to creation/integration of the canonical commit and validates clean two-parent branch merges. Windows and Ubuntu product acceptance was subsequently validated; production-grade hosting protections and recovery remain separate requirements.

### Repository layout
- [docs/](./) — original product brief, feasibility investigation plan and Gate A–F results.
- [tests/](../tests/) — automated experimental Git fixtures, reconciliation prototype, assertions, runner and recorded evidence.
- [src/](../src/) — .NET 10 product CLI, synchronization, recovery, and embedded agent skill.
- [requirements.txt](../requirements.txt) — Python dependencies; standard library only.

### Run the experiments

Run from the root of the GitPublish repository. Prerequisites: Python 3.12 and native Git CLI on PATH. No remote credentials or third-party Python packages are needed.

On Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tests/run_tests.py
.\.venv\Scripts\python.exe tests/run_tests.py TC21 TC22 TC23 TC24
```

On Linux/macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tests/run_tests.py
```

Each execution generates new disposable repositories, command logs, and JSON results in `tests/Results/` by default. The experiments never connect to real remote repositories. Previous runs are preserved, and generated state is ignored by Git.

### Product foundation

Build with the .NET 10 SDK: `dotnet build src/GitPublish/GitPublish.csproj`. For smoke tests: `python tests/product/test_cli.py`. For initialization tests: `python tests/product/test_init.py`. The [M0 product CI](GITPUBLISH-M0-RESULTS.md) passed build, smoke tests, packing, installation and Git subcommand invocation on Linux and Windows. The [first Windows feasibility run](GITPUBLISH-WINDOWS-VALIDATION.md) passed 18 cases, failed TC07 and timed out before TC20–TC24; the historical split rerun passed TC01–TC20 (including TC07) but TC21–TC24 failed on read-only Git pack cleanup. M0's final PR also failed TC25, TC28 and TC29 for the same cleanup issue. M1 adds a targeted disposable-checkout removal retry and retains all 30 Windows feasibility cases in PR CI; the historical M1 Gate F rerun passed TC21–TC24. Fresh integrated results must be checked independently of product tests.

### M2 commit safety (experimental)

After approved initialization, install the managed hooks explicitly:

```sh
git publish hooks install
git publish verify --json
git publish verify --repair
git push --atomic origin HEAD refs/notes/gitpublish:refs/notes/gitpublish
git publish notes fetch
git publish notes merge
```

Private-only commits receive a note in `refs/notes/gitpublish`; public-only commits remain unmarked. Mixed changes and cross-boundary renames are blocked by pre-commit. Verification independently checks all commits since initialization; note repair is explicit. No commits are published to upstream. M2.1 supports linked worktrees and explicitly opted-in native hook chaining; custom hook paths are refused. Use `git publish hooks uninstall` before initialization rollback. Compatible additive divergent notes can be merged; deletions or changes require manual review. Local hooks are bypassable; use disposable repositories only. See [M2 implementation and limits](GITPUBLISH-M2-RESULTS.md).

### M2.1 hardening

`git publish hooks install --chain` explicitly chains existing native Git hooks. Feature branches and linked worktrees descending from the initialized baseline are supported. Clean two-parent merges are independently verified, and concurrent additive private notes can be merged. Configure a trusted local scanner with `git publish scanner configure --executable <absolute-path>`.
- [M2.1 hardening report](GITPUBLISH-M2.1-RESULTS.md)

### M3 — Canonical snapshot and public import

`git publish status`, `git publish diff`, `git publish release --dry-run` and `git publish import --dry-run` inspect synchronization. Use explicit `--approve PLAN-ID` after reviewing the plan; a release prepares a local canonical public commit and integrates its exact object into corporate. Import reconciles upstream history and local product changes. M4 adds a separate reviewed publication step.
- [M3 implementation and acceptance report](GITPUBLISH-M3-RESULTS.md)

### M4 — Durable release (experimental)

After preparing a release locally:

```powershell
git publish push --dry-run
git publish push --approve PLAN-ID
git publish recover --json
git publish recover --resume
```

A private shared claim serializes publishers. The private branch, notes and state advance atomically at `origin`; then the exact canonical public commit advances `upstream` from the isolated store. An interrupted operation retains a local journal and can resume only when all actual refs match an expected stage. Never remove a journal or reset the state branch to clear a claim.

See [M4 implementation and validation status](GITPUBLISH-M4-RESULTS.md). Use disposable remotes until the acceptance gate and hosting protections are complete.

### M4.1 — Publication hardening

`git publish recover --json` and `git publish recover --resume` also support interrupted local snapshot preparation. A publication may be approved with `--backup <new-absolute-private-directory>` to create a private recovery copy before any remote push; recover from that copy if the original machine is unavailable. Publication requires the managed pre-push hook. Native pushes are blocked while a publication journal is pending; controlled private pushes are atomic, and existing chained pre-push hooks run on the actual ref stream and can veto transitions.

See [M4.1 implementation and validation status](GITPUBLISH-M4.1-RESULTS.md). A recovery copy contains private history; store it only on encrypted, access-controlled storage.


### M5 — Agent onboarding

The installed .NET tool includes a versioned skill for Codex CLI and Claude Code. Install to the user profile, outside project repositories:

```powershell
git publish skill list
git publish skill show
git publish skill install --agent codex
git publish skill install --agent claude
git publish skill status --json
```

Explicitly run `skill upgrade --agent codex` / `claude` after updating the tool. Modified or independently authored skills are preserved. See the [complete user and installation guide](GITPUBLISH-USER-GUIDE.md), [M5 implementation and validation](GITPUBLISH-M5-RESULTS.md), and [readiness checklist](GITPUBLISH-USER-GUIDE.md#7-production-deployment-gate-not-yet-certified).

Build the preview package from trusted reviewed source. Historical CI artifacts are evidence, not a public NuGet release; preview artifact upload is disabled in this public repository.

### M6 pilot

See the [real-world pilot and production validation guide](GITPUBLISH-M6-PILOT.md) for the synthetic multi-developer harness, historical hosted test evidence, current hosted-mode refusal and interactive agent acceptance rubric.

[M6 cross-platform results and remaining deployment gates](GITPUBLISH-M6-RESULTS.md).

[Final implementation and history reconciliation audit](GITPUBLISH-RECONCILIATION.md).

## Historical document index
- [M2 commit safety](GITPUBLISH-M2-RESULTS.md)
- [M1 initialization and policy](GITPUBLISH-M1-RESULTS.md)
- [PR #1 review results (TC25–TC30)](GITPUBLISH-PR1-REVIEW-RESULTS.md)
- [M0 product CLI results](GITPUBLISH-M0-RESULTS.md)
- [Revised technical specification and implementation milestones](GITPUBLISH-TECHNICAL-SPECIFICATION.md)
- [Windows validation follow-up](GITPUBLISH-WINDOWS-VALIDATION.md)
- [Product brief (initial working draft)](GITPUBLISH-PRODUCT-BRIEF.md)
- [Technical feasibility investigation](GITPUBLISH-TECHNICAL-FEASIBILITY.md)
- [Gate A execution results](GITPUBLISH-GATE-A-RESULTS.md)
- [Gate B execution results (TC07–TC10)](GITPUBLISH-GATE-B-RESULTS.md)
- [Gate C results and feasibility conclusion (TC11–TC13)](GITPUBLISH-GATE-C-RESULTS.md)
- [Gate D results: canonical public ancestry and private notes (TC14–TC16)](GITPUBLISH-GATE-D-RESULTS.md)
- [Gate E results: native workflow, release policy and recovery (TC17–TC20)](GITPUBLISH-GATE-E-RESULTS.md)
- [Gate F results: initiation and release lifecycle (TC21–TC24)](GITPUBLISH-GATE-F-RESULTS.md)

The original product brief is historical; the feasibility plan and actual experiment results reflect the revised architecture. The revised technical specification is the product architecture baseline.

See also the [historical open-source readiness checklist](GITPUBLISH-OPEN-SOURCE-READINESS.md).
