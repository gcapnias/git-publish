# GitPublish — Product Brief

**Version:** 0.1 (working draft)  
**Status:** Proposed architecture, ready for refinement and technical validation  
**Working product name:** GitPublish

## 1. Product vision

GitPublish is a Git-native companion tool that enables companies to develop software in a private, authoritative repository while selectively publishing source-code snapshots to public or client-owned repositories and importing client contributions back into private development.

The same local development workspace contains product code and confidential corporate development context. Developers and coding agents can use both, without disclosing internal practices, skills, commands, instructions, research, or private Git history to external recipients.

The product should work locally first and expose the same functionality to CI/CD pipelines. It should feel like an extension of Git, rather than a replacement for it.

## 2. Problem and goals

Corporate projects increasingly require project-specific context for coding agents. This context is valuable corporate intellectual property but may be scattered across the existing directory structure. It must remain versioned, shared by authorized employees, and available inside the normal workspace.

Git's standard push transfers commits and their necessary history, not a configurable subset of paths. Removing private files from the latest commit does not remove them from earlier commits. Multiple remotes alone do not address this problem.

GitPublish must:

- Preserve the existing repository layout and standard Git development workflow.
- Version the entire project, including corporate context, privately.
- Publish only eligible tracked product files as release snapshots.
- Preserve the public repository's independent history and client contributions.
- Support bidirectional synchronization with explicit conflict handling.
- Work on developer workstations, with Git worktrees, and in automated pipelines.
- Provide built-in guidance that coding agents can install as a skill or discover via CLI help.

## 3. Agreed remote convention

The naming convention is a core product requirement:

| Remote | Purpose |
|---|---|
| `origin` | Existing public or client-facing repository. All GitPublish filtering applies when publishing to this remote. |
| `private` | Authoritative, non-public corporate repository holding the complete development tree and history. |

The tool must not rename an existing `origin` to `public` or require developers to use a different name for the corporate remote.

After initialization, normal corporate development branches should track the corresponding `private` branches, and default pushes should target `private`. Existing public URLs must be preserved unless explicitly changed by the user.

**Proposed safety behavior:** native `git push origin` from the private development repository is blocked by a protective hook. `git publish` is the explicit filtered publication operation targeting `origin`. A native push cannot safely be transformed into a filtered push merely by a pre-push hook.

A normal local workflow could be:

```powershell
git pull
git add .
git commit -m "Implement feature"
git push                 # private

git publish --dry-run   # origin, preview only
git publish v1.2.0      # origin, selected release
git import              # origin -> private import branch
```

The command syntax is illustrative and will be finalized in the technical specification.

## 4. Repository layout and publication policy

No source layout restructuring is required. A typical workspace is:

```text
repository/
├── .beads/          # optional
├── .claude/
│   ├── agents/
│   └── skills/
├── .conda/          # optional
├── .firecrawl/
├── .scratch/
├── .vscode/
├── .worktrees/
├── archive/
│   ├── research/
│   └── wiki/
├── docs/
│   ├── adr/
│   └── agents/
├── src/
├── tests/
├── .gitignore
└── .gitpublishignore
```

A proposed private, version-controlled publication policy:

```gitignore
/.beads/
/.claude/
/archive/
/docs/adr/
/docs/agents/
/.gitpublishignore
```

- `.gitpublishignore` is a GitPublish convention, not a native Git file.
- Existing `.gitignore` behavior is unchanged. It determines which untracked files are normally ignored; tracked files remain tracked even if an ignore pattern matches them.
- GitPublish evaluates the selected committed tree, not the dirty working directory.
- Tracked paths are eligible for publication by default unless excluded by the publication policy or mandatory safety rules.
- Optional directories need not exist.
- New folders are public by default unless explicitly excluded.
- Other paths, such as `.conda`, `.firecrawl`, `.scratch`, `.vscode` and `.worktrees`, require project-specific classification. Local-only artifacts should normally be untracked.
- The publication policy itself and private synchronization metadata must never be published, even if an exclusion is accidentally removed.
- The exclusion syntax should follow familiar Git ignore-style semantics, with documented path anchoring, globbing, negation, case handling and precedence. Unsupported or ambiguous rules must fail closed.

A release preview must show both included and excluded paths, and identify policy changes that expand the publication scope.

## 5. Architecture

```mermaid
flowchart TD
    DEV[Developer and coding agents] --> LOCAL[Local private development repository]
    LOCAL <-->|Normal Git push and pull| PRIV[private: authoritative corporate repository]
    LOCAL --> ENGINE[GitPublish synchronization engine]
    ENGINE -->|Filtered release snapshot| ISO[Isolated public repository checkout]
    ISO <-->|Public commits and client changes| ORIGIN[origin: public or client repository]
    ORIGIN -->|Import changes| ENGINE
    ENGINE -->|Reviewed import branch| LOCAL
    CI[Azure Pipelines or other CI] --> ENGINE
```

The synchronization engine uses ordinary Git operations and a separate, isolated Git repository for publication. It must never push a private commit, tag, branch, or object graph directly to the public repository.

The isolated public repository retains the existing public history. A new snapshot is committed as a descendant of the verified public tip; private parent commits, private commit messages, private refs and private tags are not carried over.

A snapshot may contain product changes originating from multiple private commits. Public clients retain their own contribution history between releases. There is no requirement to preserve full private development history publicly.

## 6. Publication workflow

1. Select an explicit private committed revision, release tag or other approved release reference.
2. Resolve and verify `origin`, `private`, the target branches, and the publication policy from that selected revision.
3. Fetch the latest public branch tip into an isolated repository.
4. Check the last synchronized baseline. Stop if pending client changes must be imported.
5. Construct a clean public tree from eligible tracked files. Preserve only supported Git file modes and content; do not copy the worktree, Git metadata or unrelated files.
6. Compare the candidate snapshot with the current public tree. Show additions, modifications, deletions, and changes in publication scope.
7. Validate exclusions, scan for sensitive content, detect unsafe paths and apply explicit checks for symlinks, submodules, Git LFS and other special objects.
8. Produce a new public snapshot commit with deliberately sanitized release metadata. If the tree is unchanged, report a no-op rather than generating an unnecessary commit.
9. Push using normal fast-forward protection. Reject unexpected public branch changes; never overwrite a client contribution with a force push.
10. Record the successful synchronization mapping privately and return a clear outcome.

Dry run must not modify either destination repository, publish files or advance synchronization state. Fetching read-only information or building a disposable local preview is acceptable.

## 7. Import workflow

Client contributions can occur in the public repository at any time.

1. Fetch the public branch and resolve the last successfully synchronized public commit.
2. Identify new client changes against the recorded baseline, including additions, edits, renames and deletions.
3. Reject or quarantine changes involving protected paths or attempts to modify publication metadata or corporate context.
4. Apply the public change set to a dedicated private import branch.
5. Use the shared baseline to detect conflicting private and public modifications. Do not silently choose one side or overwrite unrelated private files.
6. Produce a reviewable commit or series of commits, with traceability to the public change set.
7. Allow standard Git review and merge, and optionally create an Azure DevOps or GitHub pull request when integration is configured.
8. Mark the public contribution as integrated only after the private change has been reviewed and merged or explicitly resolved.
9. Permit the next publication only when the pending client changes are accounted for.

Import must not update the public repository. Private-only files must remain intact. Conflicts or rejected changes require explicit review; repeated imports must not duplicate already integrated changes.

## 8. Synchronization state

A durable private synchronization ledger is required. Local state alone is insufficient because different developers and CI runners may publish or import.

A synchronization record should identify:

- Repository/project identity and destination identity.
- Private source revision and corresponding public snapshot revision.
- Public target branch and publication-policy fingerprint.
- Last observed and last integrated public revision.
- Release identifier, operation status and timestamps.

The exact storage mechanism is an implementation decision. A dedicated private Git reference or branch is a candidate; versioned state must be shared through `private`, not through `origin`.

Use optimistic concurrency or equivalent serialization to prevent two publishers from racing. Design for interrupted operations, retries, and recovery when the public push succeeds but the private ledger update fails. A recovery operation must reconcile actual remote state and must never guess that a release succeeded.

The first synchronization must explicitly establish a public/private baseline. Adopting an existing public repository must preserve its history and identify outstanding differences before publishing.

## 9. Product interface

GitPublish should be a cross-platform C#/.NET CLI, preferably distributed as a .NET global tool. Executables or shims named `git-publish*` should give users Git-style command discovery; exact packaging and command namespace are to be validated.

| Proposed command | Responsibility |
|---|---|
| `git publish-init` | Set up or validate remotes, private branch tracking, hooks, policy and baseline. |
| `git publish-status` | Report private/public state, pending imports and readiness to publish. |
| `git publish --dry-run` | Preview a candidate release without publishing. |
| `git publish <revision>` | Publish an approved, filtered committed snapshot to origin. |
| `git import` | Import public client changes into a private review branch. |
| `git publish-diff` | Compare the candidate public tree with the current public branch. |
| `git publish-verify` | Validate policy, repository isolation and synchronization integrity. |
| `git publish-recover` | Reconcile interrupted synchronization operations. |
| `git publish-skill install` | Install the bundled coding-agent skill for a supported agent. |
| `git publish-skill show` | Display/export instructions for manual installation. |
| `git publish --help` | Explain commands, remote semantics and safety requirements. |

Non-interactive execution, stable exit codes, machine-readable output (e.g. JSON), and human-friendly diagnostics are essential. Command naming and collision checks are part of technical design, especially the generic `git import` name.

## 10. Git hooks

Git hooks are safeguards, not the synchronization engine.

- A pre-push hook guards against direct pushes of private history to `origin`.
- A pre-commit hook may validate the publication policy.
- Optional notification hooks may report synchronization readiness, but must never publish automatically as a side effect of ordinary commits or merges.
- Hooks must coexist with existing repository hooks; installation and removal must be explicit, idempotent and reversible.
- Worktree-aware installation must respect the common Git directory and existing hook settings.
- A hook must not be the only confidentiality boundary. Hooks can be bypassed and cannot guarantee that external pushes are safe.

Git has no native client-side post-push hook. The tool should execute the complete publication workflow explicitly; a future opt-in wrapper may combine private push and publication, but must report partial failures accurately.

Where stronger confidentiality guarantees are required, restrict writes to the public branch to authorized publishing identities and apply server-side controls and review in addition to local protection.

## 11. Coding-agent integration

A first-class requirement is that coding agents understand how to use GitPublish and avoid dangerous native Git operations.

The tool ships its own versioned skill and documentation, matching its installed CLI version. The installation workflow should support at least Codex and Claude Code initially, with other agents added through adapters. The default installation scope should be the agent's user-level skill location, when supported, rather than publishing instructions into a client repository. Project-scope installation is optional and must be excluded from publication when used for private guidance.

The skill should teach the agent:

- `origin` is the public destination; `private` is the corporate source of truth.
- Normal commits and private pushes remain standard Git operations.
- Never push private development branches, objects or history directly to origin.
- Use GitPublish status and dry-run before publication.
- Never bypass hooks, force-push, publish an unreviewed tree, modify the exclusion policy to circumvent safeguards, or resolve conflicts without authorization.
- Import client changes using the sanctioned workflow and request human review for conflicts or protected paths.
- Do not publish simply because code changes are complete; publish only when the user has authorized the release.
- Use non-interactive CLI output where appropriate and distinguish preview, operation success and partial failure.

Skill installation must be explicit, show the target path and version, avoid overwriting user-authored files without approval, and support update, inspection and removal. CLI help must remain sufficient even when no skill is installed.

## 12. Local and CI/CD operation

The same synchronization engine and CLI should run on Windows first, with Linux/macOS compatibility as a design goal.

- Local operation uses the developer's existing Git authentication and permissions.
- CI operation uses appropriately scoped service identities and credentials supplied by the runner, not stored in publication files.
- Azure Pipelines integration should publish on approved private release references and optionally handle public changes through scheduled checks or event triggers.
- The tool must not prompt in CI; ambiguous or unsafe operations return a failure and actionable diagnostics.
- The implementation should be worktree-aware and compatible with the user's existing Git workflow and coding agents.
- Publication and import may be run independently; they must consult shared synchronization state.

## 13. Security and confidentiality

The tool must adopt a fail-closed posture for publication.

- Never publish private Git object graphs, refs, raw history or internal commit messages.
- Do not copy ignored/untracked local files merely because they exist on disk.
- Treat publication exclusions as a path filter, not a secret detector: sensitive text can still appear in otherwise eligible files. Add content scanning and review.
- Treat initial setup, changes to publication scope and unexpected remote identity changes as sensitive operations.
- Reject ambiguous branch selection, changed destination identity, incomplete baseline, unsupported object types, stale public state and unexpected divergence unless explicitly reconciled.
- Avoid exposing private paths, private repository URLs, private hashes or diagnostic data in public commits, public configuration, release messages and CI logs visible to clients.
- Never force-push public history as part of routine synchronization.
- Default to no publication from a dirty working tree or unresolved private merge; selected revisions must be unambiguous and verified.
- A client change cannot override the corporate publication policy.
- Existing historic leaks are not repaired merely by enabling GitPublish; remediation is a separate process.

The default-public policy is intentional: new tracked product files are published unless excluded. The company accepts the need to review new directories, changes to the exclusion policy and sensitive content before release.

## 14. MVP and acceptance criteria

MVP scope:

1. Initialize an existing project with origin and private remotes without restructuring the repository.
2. Implement policy evaluation, status, diff and dry run.
3. Generate and publish sanitized release snapshots through an isolated Git repository.
4. Import downstream client changes into a reviewable private branch using a durable baseline.
5. Persist synchronization state and handle conflicts, retries and concurrent publication safely.
6. Install protective Git hooks and provide agent skill/help documentation.
7. Support local and non-interactive CI execution.

Acceptance scenarios:

| Scenario | Expected result |
|---|---|
| A release contains src, tests, docs/adr, docs/agents, archive and .claude | Only eligible product paths reach origin; private folders remain in private. |
| A new tracked folder appears and is not excluded | Included in the preview and eligible for publication. |
| An ignored, untracked scratch file exists | Never included. |
| A private file existed in earlier private commits | Its private objects/history are not transferred through publication. |
| A client adds, modifies or deletes a product file | Import captures the change for review without altering protected private paths. |
| Both repositories modify the same product content | Conflict is detected; publication stops until reconciled. |
| A client edits a reserved private path | Import is rejected or quarantined for review. |
| Public branch advances during publication | Non-fast-forward update is rejected; no client history is lost. |
| A publication is retried or interrupted | State is reconciled; no duplicate snapshot or lost client contribution. |
| A developer or agent attempts a native push to origin | Installed hook blocks the operation and explains the safe alternative. |
| A second developer runs the tool from another clone or worktree | Shared synchronization state prevents duplicate or conflicting operations. |
| An agent installs or reads the bundled skill | It learns the commands and authorization boundaries without adding private guidance to the public snapshot. |

Tests should use disposable local repositories to verify complete end-to-end flows, including inspection of public reachable history, not only the current public tree.

## 15. Out of scope for the first release

- Full replication of private commit history into the public repository.
- Arbitrary multi-destination publishing, independent per-client filtering and branch fan-out.
- Automatic conflict resolution or autonomous release approval.
- Replacement of Git, Git hosting platforms or coding agents.
- Distribution of production artifacts or secret-management services.
- Automatic repair of already disclosed information.

## 16. Open design decisions

These are deliberately not fixed in the product brief:

- Final product name, command names and .NET packaging/shim strategy.
- Exact publication pattern format and matching implementation.
- Private ledger format, location, locking and crash recovery protocol.
- First-time onboarding and source-of-truth reconciliation for existing repositories.
- Branch/tag selection and public release tag naming.
- Treatment of Git LFS, submodules, symlinks, executable permissions and unusual paths.
- Secret-scanning integration and approval UX.
- Supported Git/.NET versions and operating systems.
- Agent adapters, supported skill locations and upgrade strategy.
- Azure Pipelines reference templates and optional PR integrations.

## 17. Recommended next step

Convert this brief into a technical specification with a threat model, Git object-isolation strategy, synchronization-state model, concrete CLI contracts and integration tests. Then build a local proof of concept using two disposable Git remotes before connecting any real corporate or client repository.

The essential product promise is simple: **one familiar development workspace, two independently governed remotes, controlled publication and reviewed client contributions.**
