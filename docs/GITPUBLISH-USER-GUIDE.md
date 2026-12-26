# GitPublish user guide — 0.1.0-alpha.8

GitPublish is an experimental .NET 10 Git subcommand. It keeps the existing private corporate `origin` and pairs a separate public object store with the client/public `upstream`. Normal commits are private development history; only explicitly approved canonical release snapshots are published.

## 1. Install the development preview

Requirements:

- .NET 10 SDK for building/installing the tool, and .NET 10 runtime to run it.
- Native Git on PATH. The validation matrix is Windows and Ubuntu, with Git 2.56.1 used in the experiments. macOS and other Git versions are not certified.
- Python 3.12 only for the test scripts; the runtime tool has no Python or third-party package dependency.
- Trusted locally installed Gitleaks for production-oriented scans; the basic scanner is not an exhaustive secret detector.
- Access to the reviewed GitPublish source.

### Build and install from the reviewed source repository (PowerShell)

```powershell
git clone --branch main https://github.com/gcapnias/git-publish.git
Set-Location git-publish
dotnet pack src/GitPublish/GitPublish.csproj -c Release -o artifacts
dotnet tool install --global --configfile tests/product/NuGet.Config --version 0.1.0-alpha.8 GitPublish
git publish --version
git publish --help
```

Build from the reviewed public main branch; verify the exact version before installing. The NuGet configuration restricts package resolution to the local artifacts directory. On Linux, run the same Git and dotnet commands from a terminal (use `cd` instead of `Set-Location`). Ensure the .NET global tools directory is on PATH (Windows: `%USERPROFILE%\.dotnet\tools`; Linux: `$HOME/.dotnet/tools`). Restart the terminal if needed. If already installed, use `dotnet tool update --global --configfile tests/product/NuGet.Config --version 0.1.0-alpha.8 GitPublish` rather than install.

Historical private CI artifacts may be retained as evidence, but preview artifact upload is disabled in the public repository. Prefer building from the reviewed source as above. If an operator has independently verified a matching trusted package for the reviewed commit, use it only after the complete CI matrix passes and the operator approves use. Extract the .nupkg into a trusted local directory; create a NuGet.Config in the same directory containing:

```xml
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <packageSources>
    <clear />
    <add key="PrivatePreview" value="." />
  </packageSources>
</configuration>
```

From that directory run `dotnet tool install --global --configfile NuGet.Config --version 0.1.0-alpha.8 GitPublish`. Use the update form for an existing installation. Historical CI artifacts have limited retention and are **not** a public NuGet feed or a stable release. Do not select an untrusted public package of the same name.

## 2. Install the built-in agent skill

```powershell
git publish skill list
git publish skill show
git publish skill install --agent codex
git publish skill install --agent claude
git publish skill status --json
```

The exact same versioned, embedded `SKILL.md` is installed in each agent's standard user-level location:

| Agent | User skill path |
|---|---|
| Codex CLI | `$HOME/.agents/skills/gitpublish/SKILL.md` |
| Claude Code | `$HOME/.claude/skills/gitpublish/SKILL.md` |

On Windows, the default is the OS user profile. `--home <existing-absolute-profile-directory>` allows a specified separate profile root (for example testing or administrator-managed installation); it does not change agent settings or guarantee discovery under custom configuration. The installer does not create per-repository skills, modify agent configuration, or touch project Git refs. Custom agent skill locations, cloud/synced agent sessions, and links/reparse-point destinations are not managed. If an agent uses a custom location, inspect the bundled skill with `show` and follow the agent's own documentation. Start a new agent session if necessary. Codex supports explicit skill selection (e.g. `$gitpublish` at its prompt); Claude Code supports `/gitpublish`. Discovery/activation depends on the agent version and settings; this is guidance, not automatic enforcement or permission to publish.

After upgrading the .NET tool, explicitly upgrade the existing managed skill:

```powershell
git publish skill upgrade --agent codex
git publish skill upgrade --agent claude
git publish skill status --json
```

Remove a managed unchanged skill if desired: `git publish skill uninstall --agent codex` (or `claude`). Install is idempotent on a matching skill; upgrade refuses missing, unmanaged, modified, conflicting, or newer files; uninstall refuses unmanaged, modified, conflicting, or newer files. The installer checks a versioned integrity footer and refuses extra files, links, empty/oversized/non-UTF-8 content and any destination within a Git repository. Structured skill command results include `schemaVersion: 1`; malformed arguments produce stderr-only usage errors. This marker is ownership/change detection, not a cryptographic signature against a malicious local user. Operations use a cooperative file lock and compare before replacement; do not edit the files concurrently. Keep legitimate custom instructions separately and manually review conflicting content. No force or overwrite-unknown option is provided. Uninstall the skill before uninstalling the CLI if it should be removed too.

Current official location specifications: [Codex skills](https://developers.openai.com/codex/skills), [Claude Code skills](https://code.claude.com/docs/en/skills).

## 3. Prepare the corporate project

Use disposable private/public repositories with local bare remotes for initial evaluation. Authenticated isolated hosted upstream transport is not certified for the current preview. A production pairing needs reviewed hosting protections. Corporate `origin` must already exist, with a clean branch and committed policy. Create `.gitpublishignore` **before initialization** and commit it privately. Example:

```text
/.beads/
/.claude/
/.agents/
/archive/
/docs/adr/
/docs/agents/
/.scratch/
/.worktrees/
/.conda/
/.firecrawl/
/.vscode/
```

This is an example, not a mandatory list. Review each path; other files become eligible by default. Anchored literal paths or directory prefixes only; no globs or negation. `.gitpublishignore` itself and `.gitpublish/` are always protected. `.gitignore` is unrelated; untracked/ignored files are not included in committed snapshots. Changing policy after initialization requires reviewed re-pairing/migration; do not silently edit the policy to satisfy a release. Scan the historical product content too.

From the corporate checkout:

```powershell
git publish doctor --json
git publish init --upstream <user-approved-public-url> --dry-run --json
git publish init --upstream <same-url> --approve <reviewed-init-plan-id> --json
git publish hooks install
git publish status --json
```

Replace angle-bracket placeholders; do not run them literally. Review each preview before its distinct approval. If there are pre-existing trusted hooks, explicitly choose `git publish hooks install --chain` instead. For a trusted installed scanner:

```powershell
git publish scanner configure --executable <absolute-path-to-gitleaks>
git publish verify --json
```

Initialization accepts absolute local bare paths or HTTPS URLs without embedded credentials; use local bare paths for this preview evaluation. Authenticated hosted upstream operation remains an open gate. For unrelated, divergent, or unsafe histories, check the initialization disposition; do not force pairing or overwrite an existing client repo.

## 4. Work as usual

Stage and commit each privacy class separately:

```powershell
git add docs/adr/decision.md
git commit -m "Private architecture decision"
git add src/feature.cs
git commit -m "Implement feature"
git publish verify --json
```

Hooks mark private-only commits with notes and refuse mixed-class commits. Verify is independent; missing notes are not evidence of eligibility. When a private push is needed and the notes ref exists:

```powershell
git push --atomic origin HEAD refs/notes/gitpublish:refs/notes/gitpublish
```

If no notes ref exists, use the allowed ordinary private branch push. Do not attempt native pushes while a local publication journal or active remote claim is pending; recover the recorded operation or wait for its owner. Use `git publish notes fetch` / `git publish notes merge` for compatible note synchronization. Use `git publish verify --repair` only after review. Worktree/feature-branch development is supported within the bounded verification rules; actual public synchronization is limited to the initialized branch. Multiple developer setups must agree on remotes and policy; do not assume any ordinary clone automatically has the local pairing metadata.

## 5. Synchronize client changes and publish snapshots

If upstream is empty, skip import and prepare the first release as described below. An empty upstream has no public commit to import and the import preview cannot produce a plan ID.

When upstream contains changes to integrate, import them on the initialized branch, with a clean tree:

```powershell
git publish import --dry-run --json
git publish import --approve <reviewed-import-plan-id> --json
```

For a release, review the product-only changes and a public-safe release message:

```powershell
git publish release --dry-run --message "Release 1" --json
git publish release --approve <reviewed-release-plan-id> --message "Release 1" --json
git publish push --dry-run --json
git publish push --approve <reviewed-push-plan-id> --backup D:\PrivateRecovery\release-1 --json
```

Prepare and publish are different approvals. The installed, intact managed pre-push hook is required before publication; only GitPublish's controlled private invocation performs the atomic publication transition, and a chained user hook can veto it. The first builds the exact canonical public commit and integrates it locally; the second atomically advances private branch/notes/state, then pushes the canonical commit from the isolated store. An accepted plan ID is bound to the reviewed state; if stale, stop and preview again. Use a new absolute backup directory outside **all** Git repositories, on trusted storage. The backup is optional, but essential for recovery if the original machine is lost; it contains private history and is not encrypted by GitPublish.

Do not directly push to upstream, bypass hooks, use force, delete the state ref, or write private content into the public store.

## 6. Recovery

```powershell
git publish status --json
git publish recover --json
git publish recover --resume --json
```

Resume only the inspected and approved interrupted operation. The tool revalidates exact objects, ref tuples and policy/destination identity. If the original workstation is unavailable, fence it and use the previously created trusted private recovery copy; the same scanner and remotes must remain accessible. Dirty partial Git writes, unexpected refs, changed configuration or an orphan claim without a usable copy need administrator review. Do not delete the journal, reset histories, or steal the shared claim. `recover --abandon` is limited to a demonstrably unacquired publication claim, not rollback of an accepted transaction. An attempted or uncertain claim (including a portable recovery copy) requires proof that an advanced append-only state tip fences its expected-old lease and excludes the claim. Do not infer safety from unchanged remote refs or a failed push. If the managed guard is damaged or missing, restore the trusted hook before resuming.

## 7. Production deployment gate (not yet certified)

- [ ] Use a private test pair on the intended actual Git hosts before any client deployment. GitHub's private synthetic ref probe passed atomic branch/notes/state updates and CAS; two actual distinct hosted repositories and Azure DevOps are not end-to-end certified.
- [ ] Protect private state branch `refs/heads/gitpublish-state` against deletion, rewrites and uncontrolled writers. Confirm branch/notes/state atomic updates with the actual publishing identity. The historical private repository's ruleset API reported a required plan upgrade; do not make a private target repository public to enable protections.
- [ ] Use separate least-privilege private and public publishing credentials; prevent direct corporate-to-public pushes by permissions. Client access must not include private refs, objects or backup copies.
- [ ] Review policy with the corporation: forbidden historical paths/blobs and metadata, copied/renamed content, unsupported binary/LFS/symlink/submodule/executable paths, normal Git operations, and independent secret scanning. The bounded scanner and exact-blob checks are not complete DLP.
- [ ] Test client advancement, claim contention, rejected atomic updates, process termination, local backup restore and operator fencing. Dirty partial checkout repair, power-loss guarantees and backup-free orphan recovery are still open.
- [ ] Keep backups encrypted and access-controlled; check restore access and retention, scanner path identity and exact remote identity. Never put backups in a public repo or cloud sync location visible to clients.
- [ ] Roll out to a pilot team with human-reviewed plan approvals and native hooks. Skills provide instructions only; they are not security controls.
- [ ] Keep the preview package version-pinned and do not distribute it as a production release until explicit distribution/release approval. No public NuGet release is available.

Official references: [Git push](https://git-scm.com/docs/git-push), [Git hooks](https://git-scm.com/docs/githooks), [GitHub rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets), [.NET tool install](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-tool-install).
