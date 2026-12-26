# GitPublish

**Develop privately. Share only the product.**

GitPublish is a .NET command-line tool that helps teams maintain a private Git repository and synchronize selected product content with a separate client-facing or public repository.

Keep your source code alongside internal documentation, architecture decisions, coding-agent instructions, skills and research in your normal development repository. Publish reviewed product snapshots without exporting the private repository's commit history, and import changes made by clients or public contributors.

> **Development preview (`0.1.0-alpha.8`) — not production-ready.** Evaluate only with disposable, synthetic repositories and local bare Git remotes. The current isolated transport is not certified for authenticated hosted upstreams. GitPublish is not a complete data-loss prevention or confidentiality boundary.

## How it works

- `origin` remains your existing private development remote.
- `upstream` is the separate client or public remote that you explicitly select.
- A committed `.gitpublishignore` policy defines protected paths; other committed paths are eligible by default.
- GitPublish uses an isolated public Git object database. It creates one canonical public commit per approved release with eligible changes and integrates that same commit into the private history. It does not publish ordinary development commits or their private ancestry.
- Public changes can be reviewed and imported back into the private repository. Normal development continues with native Git.

```mermaid
flowchart LR
    O[Private origin] <--> D[Developer checkout]
    D <-->|Reviewed snapshots and imports| P[Isolated public checkout]
    P <--> U[Public or client upstream]
```

### What you can do

- Preview repository pairing, inspect the synchronization status and compare eligible changes.
- Install managed Git hooks to classify private-only commits with Git Notes and block mixed private/public commits. Independently verify commits before synchronization.
- Review and explicitly approve incoming changes, local release preparation and remote publication as separate operations.
- Inspect and resume interrupted operations using a durable journal; optionally create a private recovery copy before publishing.
- Install bundled user-level guidance for Codex CLI and Claude Code.

## Installation

### Requirements

- .NET 10 SDK to build and install the tool; .NET 10 runtime to run it.
- Native Git on `PATH`. Windows and Ubuntu have passed synthetic product validation; macOS and other Git versions are not certified.
- Python 3.12 is only needed to run the test suites.
- A trusted local Gitleaks executable is recommended for additional secret scanning; it is not a complete DLP solution.

Build and install the preview from reviewed source. There is no public NuGet release; do not install an unrelated package with the same name.

```sh
git clone --branch main https://github.com/gcapnias/git-publish.git
cd git-publish
dotnet pack src/GitPublish/GitPublish.csproj -c Release -o artifacts
dotnet tool install --global --configfile tests/product/NuGet.Config --version 0.1.0-alpha.8 GitPublish
git publish --version
git publish --help
```

These commands work in PowerShell and a Linux shell. The repository's NuGet configuration restricts package resolution to the locally built artifacts. Ensure the global .NET tools directory is on `PATH`: `%USERPROFILE%\.dotnet\tools` on Windows or `$HOME/.dotnet/tools` on Linux. For an existing installation, use `dotnet tool update` with the same options instead.

## Quick start

The following example assumes a disposable corporate checkout with a clean branch, an existing local bare `origin` and a separate disposable local bare repository for `upstream`. Run the synchronization commands in the corporate checkout, not the GitPublish source checkout. Replace angle-bracket placeholders with actual paths or plan IDs; review every dry-run result before running its corresponding approval command.

### 1. Define what stays private

Create `.gitpublishignore` in the root of your corporate checkout. For example:

```gitignore
/.beads/
/.claude/
/.agents/
/archive/
/docs/adr/
/docs/agents/
/.scratch/
/.worktrees/
/.vscode/
```

Only anchored literal paths and directory prefixes are supported; no globs or negation. The policy itself and `.gitpublish/` are always protected. This is separate from `.gitignore`: untracked files are not included in committed snapshots. Review all eligible content and history, not just these examples.

```sh
git add .gitpublishignore
git commit -m "Define private publication policy"
```

### 2. Initialize the pairing

```sh
git publish doctor --json
git publish init --upstream "<absolute-path-to-public-bare-repo>" --dry-run --json
git publish init --upstream "<absolute-path-to-public-bare-repo>" --approve "<init-plan-id>" --json
git publish hooks install
git publish status --json
```

Initialization does not publish anything. If you have existing trusted native hooks, use `git publish hooks install --chain` instead. For a trusted installed Gitleaks scanner, use `git publish scanner configure --executable "<absolute-path-to-gitleaks>"` and run `git publish verify --json`.

### 3. Work with Git as usual

After creating or editing the example files in your disposable checkout, keep protected and eligible changes in separate commits:

```sh
git add docs/adr/decision.md
git commit -m "Private architecture decision"
git add src/feature.cs
git commit -m "Implement feature"
git publish verify --json
```

Managed hooks mark private-only commits with notes in `refs/notes/gitpublish`. Public-only commits are unmarked; mixed commits are blocked. Notes are not authorization for publication. When pushing private changes, if the notes ref exists, use:

```sh
git push --atomic origin HEAD refs/notes/gitpublish:refs/notes/gitpublish
```

If no notes ref exists, use the allowed ordinary private branch push. Use `git publish notes fetch` and `git publish notes merge` when coordinating notes across developers. Never bypass the managed hooks.

### 4. Import upstream changes

If your upstream is empty (for example, a newly created bare repository), skip this step and proceed to **Prepare and publish a release**. There is no public commit to import, so the import preview will not produce a plan ID.

If upstream already contains changes to integrate, use a clean tree on the initialized branch to review and approve them:

```sh
git publish import --dry-run --json
git publish import --approve "<import-plan-id>" --json
```

Conflicts, unexpected histories or unsafe content must be reviewed rather than overwritten.

### 5. Prepare and publish a release

```sh
git publish status --json
git publish release --dry-run --message "Release 1" --json
git publish release --approve "<release-plan-id>" --message "Release 1" --json
git publish push --dry-run --json
git publish push --approve "<push-plan-id>" --json
```

Release preparation creates the canonical public commit locally and integrates it into the private history. Publication is a separate approved step that advances private state and then the public remote. The same canonical release commit is present in both histories; ordinary private development commits are not exported. Review the release message too, and preview again if a plan becomes stale.

Optionally add `--backup "<new-absolute-private-directory>"` to the approved push for recovery if the original machine becomes unavailable. Store this unencrypted recovery copy on encrypted, access-controlled storage outside all Git repositories. The intact managed pre-push hook is required.

### 6. Inspect and recover interrupted operations

```sh
git publish status --json
git publish recover --json
```

After inspecting the recorded operation and confirming that it is the one you intend to resume:

```sh
git publish recover --resume --json
```

Do not push directly to `upstream`, force-push, remove journals, reset the state branch or steal a shared claim. Unexpected state requires operator review. See the [recovery instructions](docs/GITPUBLISH-USER-GUIDE.md#6-recovery).

## Coding-agent integration

The CLI includes a versioned skill for Codex CLI and Claude Code. Install for the agents you use:

```sh
git publish skill show
git publish skill install --agent codex
git publish skill install --agent claude
git publish skill status --json
```

The installer writes user-level skills outside project repositories and preserves modified or independently authored skills. After a tool upgrade, explicitly run `git publish skill upgrade --agent codex` or `--agent claude` as applicable. Skills provide workflow guidance, not automatic safety enforcement or permission to publish.

## Command reference

| Command | Purpose |
| --- | --- |
| `git publish doctor` | Check local prerequisites. |
| `git publish init` | Preview or approve a local pairing; supported rollback. |
| `git publish hooks` | Manage commit and push hooks. |
| `git publish verify` | Verify commit classification and history; explicit note repair. |
| `git publish notes` | Fetch or merge private Git Notes. |
| `git publish scanner` | Configure a trusted local scanner. |
| `git publish status` / `diff` | Inspect the local checkpoint or preview release changes. |
| `git publish import` | Preview and approve incoming public changes. |
| `git publish release` | Preview and approve local canonical snapshot preparation. |
| `git publish push` | Preview and approve remote publication. |
| `git publish recover` | Inspect or resume an interrupted operation. |
| `git publish skill` | Inspect, install, upgrade or remove bundled agent skills. |

## Limitations and production readiness

- This preview has passed synthetic workflows on Windows and Ubuntu. Authenticated isolated hosted transport, fresh end-to-end GitHub and Azure DevOps acceptance, and interactive agent trials remain open.
- Actual public synchronization is limited to the initialized branch. Feature branches and linked worktrees are supported within bounded verification rules; independent clones require their own local pairing.
- Protected-path filtering, Git Notes, managed hooks and secret scanning are not complete DLP. Hooks can be bypassed; unsupported content, unsafe histories and policy changes require review.
- Production hosting protections, separate least-privilege credentials, historical data review, and additional failure/recovery testing are required before real deployment. See the [production deployment checklist](docs/GITPUBLISH-USER-GUIDE.md#7-production-deployment-gate-not-yet-certified).

## Documentation

- [Complete user guide](docs/GITPUBLISH-USER-GUIDE.md) — installation, commands, agent setup and recovery.
- [Development roadmap and project history](docs/GITPUBLISH-ROADMAP.md) — milestones, feasibility experiments, validation evidence and remaining development gates.
- [Technical specification](docs/GITPUBLISH-TECHNICAL-SPECIFICATION.md) — architecture and design decisions.
- [GitHub issues](https://github.com/gcapnias/git-publish/issues) — report reproducible problems or suggest improvements.

## License

GitPublish is licensed under the [MIT License](LICENSE). The license does not imply production readiness or guarantee confidentiality, security or fitness for a particular purpose.
