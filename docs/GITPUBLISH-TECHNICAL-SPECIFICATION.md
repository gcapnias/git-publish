# GitPublish technical specification

**Version:** 0.1 — architecture baseline  
**Status:** Selected architecture; product implementation in progress  
**Supersedes:** architectural proposals in the historical product brief and Gates A–F where inconsistent.

## 1. Purpose

Enable a development team to keep its complete corporate repository (including agent instructions, skills, commands, internal ADRs and research) while sharing an intentionally filtered product repository with a client or the public. Developers use normal Git for day-to-day development. Public publication is a deliberate release operation; public contributions can be integrated back into private. A release must have the same canonical public commit ID in both histories.

The feasibility suite is an executable reference, not production code. All 24 cases passed on Linux before the Windows portability follow-up. The first Windows run was interrupted after TC19 (18 passes, TC07 failure); TC20–TC24 had no results. See [Windows investigation](GITPUBLISH-WINDOWS-VALIDATION.md).

## 2. Binding architecture decisions

| ID | Decision |
|---|---|
| AD-01 | Existing corporate remote is `origin` (private); new client/public remote is `upstream`. Do not rename origin. |
| AD-02 | Maintain separate Git object databases for corporate and public histories. The public checkout must never use alternates or shared storage referencing the corporate database. Public Git worktrees may share only their own public database. |
| AD-03 | User explicitly publishes one canonical clean snapshot per release on public ancestry. Transfer **only public commit objects** from public to private and integrate with a private merge. Ordinary public-only development deltas on private ancestry retain their local identity but are not published as objects. |
| AD-04 | Mark private-only commits and private integration merges with Git Notes at `refs/notes/gitpublish`. Public-only deltas and canonical public commits remain unmarked. Verify independently; notes are mutable hints, never authorization. |
| AD-05 | Reject ordinary mixed protected/eligible commits. A controlled private integration merge is an exception; its origin/parents/tree must be verified. |
| AD-06 | Explicit publication, never a post-commit or pre-push side effect. A supported native private push may transfer branch and notes together; request `--atomic` where available. |
| AD-07 | Serialize release operations through a protected private state ref/branch with Git's fast-forward compare-and-swap semantics. Persist a local write-ahead journal with validated ref identities, policy fingerprints and intended tree digest. |
| AD-08 | Use C#/.NET CLI plus native Git executable, packaged as `git-publish` global tool. Python remains disposable feasibility test infrastructure, not runtime dependency. |
| AD-09 | Default publication behavior is deny on errors, unexpected remote movement, unknown classification, unsupported file modes, ambiguous paths or conflict. Never force push as routine behavior. |

```mermaid
flowchart LR
    O[Private origin] <--> D[Corporate checkout]
    D -->|Eligible tree only| P[Independent public checkout]
    P -->|Canonical commit objects only| D
    P <--> U[Public upstream]
    D <-->|Checkpoint / claim and notes| S[Private state and notes]
```

An initial public history may be independent of the private one. Adopt its existing commits only after validating their entire reachable public graph and establishing a reviewed baseline.

## 3. User workflow and CLI contract

Use one Git-discoverable subcommand family; the executable is also callable directly.

| Command | Contract |
|---|---|
| `git publish doctor [--repo PATH] [--json]` | Local read-only prerequisites; no safety certification or network requests. First product increment. |
| `git publish init [--upstream URL] [--dry-run] [--json]` | Discover existing origin and checked-out branch, ask for public URL if interactive, inspect repository identities and propose a plan. Apply only after explicit approval and validated policy. No publication. |
| `git publish status [--json]` | Report initialized state, notes/ref divergence, baseline, dirty state, incomplete journal and pending imports. Network refresh explicit. |
| `git publish verify [--json]` | Read-only classification/graph verification. A separate explicit repair operation may attach unambiguous missing private notes. |
| `git publish import [--dry-run]` | Fetch public history into isolated checkout and integrate into private review branch; preserve exact public commit identity. Stop on conflict, reserved paths or unknown public history. |
| `git publish diff` | Preview path-level release differences; avoid exposing protected data or credentials in logs. |
| `git publish release [--dry-run] [--message TEXT]` | Plan candidate release and show both destinations and changed eligible paths; confirmed execution only. An explicit `--approve PLAN-ID` is proposed for noninteractive application. |
| `git publish recover [--json]` | Inspect incomplete journal and remote refs; resume only exact expected operation. No automatic claim theft or destructive worktree reset. |
| `git publish skill show / install` | Show or install bundled versioned guidance for agents; user-level default, project-local optional and private. |
| `git publish --help / --version` | Stable offline information. |

The initial implementation supports only help, version and doctor. Unimplemented commands exit nonzero and do not write. The remaining signatures are planned contracts, subject to CLI UX review.

Ordinary development is native Git. Keep private-only and public-only modifications in separate commits; a mixed staged set is blocked by the managed hook. For configured notes refspecs, `git push --atomic` is recommended; plain push can update branch and notes non-atomically. Non-fast-forward notes divergence requires explicit merge/review. Normal pull/fetch may update branches while a notes update is rejected; report partial state.

Proposed exit code contract: 0 success, 2 usage, 3 configuration/identity/policy error, 4 blocked prerequisites or unsafe state, 5 conflict, 6 interrupted/recovery required, 7 Git/network failure, 8 user declined. JSON output must be versioned and not reveal credentials or protected bytes. Current doctor uses 0/2/4 only.

The M0 `doctor --json` contract uses the integer `schemaVersion` field, initially `1`, in every structured result (exit codes 0 and 4). Usage errors (exit code 2) remain stderr-only. Schema versions are independent of binary/package versions: consumers must check the version and tolerate additive compatible fields; incompatible changes to existing field types, names, or meanings require a new version.

## 4. Initialization

Preflight is read-only against the corporate checkout; remote probing must not advertise private refs to upstream. Validate Git version, branch, remote fetch/push identities, existing hooks/refspecs, worktree ownership, config and permissions. Reject ambiguous URLs, multiple push URLs, same destinations, dirty/unfinished operations, duplicate or conflicting initialization. Do not silently rewrite remotes or hooks.

- Existing corresponding public graph: adopt exact public tip; integrate into corporate only if eligible tree matches.
- Existing unrelated history with matching eligible tree: explicit review/approval; merge public object history only into corporate.
- Different public/private eligible trees: show path-level differences, require reconciliation and reviewed baseline. Never overwrite either history based on a guess.
- Empty public repository: preview reports empty; explicit first-release approval builds an independent public root from eligible private tree. Init alone never updates public refs.
- Historical private commits before baseline: treat as explicitly reviewed, not automatically classified or exported. Initial baseline/notes must be established consistently across clones.
- Installation transaction must journal local changes, be rerunnable after failure and support rollback of only GitPublish-owned configuration; these capabilities were not demonstrated by the prototype.

Corporate upstream is fetch-only by workflow policy; the isolated public repo has only upstream and dedicated publishing access. Default private push is origin, never upstream. Preserve native tracking and existing compatible config. Store state and checkout references in private Git metadata or an explicit private directory outside the source tree. No absolute paths in remote-shared state; local paths and stable repo/branch IDs are separate.

## 5. Policy and confidentiality model

Private, tracked `.gitpublishignore` defines protected paths. Proposed MVP subset: anchored literal paths and directory prefixes, blank/comment lines; explicit UTF-8, no negations or ambiguous glob expansion until semantics are tested. Always protect the policy itself, tool journals/state, and agent guidance configured as private. Typical private paths are:

```text
/.beads/
/.claude/
/archive/
/docs/adr/
/docs/agents/
/.gitpublishignore
```

Other directories are eligible by default; review new paths and the policy fingerprint before publication. Use committed tree objects, not raw working directory copies or untracked/ignored files. Compare normalized Git paths and preserve actual case. Reject colliding case folds, Windows-invalid names, ambiguous encodings, symlink parents and unsupported modes. In MVP restrict to regular text files (explicitly reject LFS pointers, symlinks, gitlinks, executable modes and unknown binary types until supported). Content moves/copies from protected paths require review. Check all candidate eligible tree bytes and metadata against configured secret scan and protected-content checks before writing objects into the isolated public database. Exact-copy and synthetic markers are not a complete secret scanner.

Threats: accidental push from private; incorrect note; wrong remote; protected bytes in a public commit/metadata; unexpected incoming path; hook bypass; stale/competing operation; symlink/case collision; journal tampering; credential leakage. Trust boundary: private repo/config/state/journal and publishing identity; public files and commits untrusted inputs; no running arbitrary repo hooks/scripts/filters during object construction unless explicitly trusted. Use separate credentials/permission controls and protected public branches; hooks or URL guards alone cannot prevent deliberate direct pushes. Audit both reachable public graph and candidate objects; never transfer private objects to upstream. No claim that published data can be recalled.

## 6. Verification and canonical history

The trusted baseline is a paired private SHA, public SHA, branch pair and policy digest. Examine all new reachable corporate commits and every reachable candidate public commit. For each corporate commit classify changed paths against policy (including both sides of rename). Private-only + valid note accepted privately; missing note blocks, explicit repair only if unambiguous; unmarked public-only delta eligible for filtered snapshot but not direct object export; mixed/inconsistent notes fail. Controlled public integration merges must have expected public second parent; clean private two-parent merges may be accepted only if recomputed native merge tree exactly matches, with each new ancestor verified. Arbitrary resolved merges require explicit review or are blocked. Rewritten published public commits rejected. No force push default.

A canonical release is made from the validated eligible tree on the current upstream branch. It references only clean public ancestry, contains only allowed metadata, and is fetched into corporate. Verify same object SHA and equal eligible tree after private integration; private context unchanged. Do not rewrite ordinary private commits or public history. A second release with no eligible changes does not create an empty commit by default.

## 7. State and recovery

Proposed shared private `gitpublish-state` ref contains schema version, repository/branch identities, reviewed policy digest, last synchronized private/public object IDs, last operation receipt and per-branch claim. Git ref updates are fast-forward/CAS, no force. Local journal outside publishable tree records operation ID, owner, claim SHA, expected refs, branches, policy, canonical message, intended digest, stage receipts and schema version. Store privately with restrictive OS permissions, avoid logging bytes/credentials, validate on read. Bind operation to actual remote identity, not just alias; journal never authorizes a different target.

```mermaid
flowchart TD
    A[Validate plan and claim] --> B[Persist journal]
    B --> C[Create canonical object]
    C --> D[Fetch and integrate in corporate]
    D --> E[Verify graph and note]
    E --> F[Atomic origin branch and notes push]
    F --> G[Fast-forward upstream push]
    G --> H[Check both remote tips]
    H --> I[Update private checkpoint and release claim]
```

Recovery verifies journal and claim and re-observes actual remote refs before continuing. Recognize expected canonical commit by exact recorded SHA or expected parent/tree/message when receipt missing. Recognize merge by both parents and full private tree. A dirty partial write remains untouched for reviewed recovery. A client/other developer advance stops operation; preserve commits and explicitly replan. No distributed transaction across remotes. A private atomic push can fail if server does not support it; safe refusal or explicitly reviewed alternative. Actual fsync/power-loss and orphan-owner recovery require implementation and tests. No lease expiry based only on wall-clock time; need fencing/recovery protocol.

## 8. Production architecture and milestones

| Milestone | Scope and acceptance gate |
|---|---|
| M0 — Foundation | Packageable .NET CLI, safe argument execution, local doctor JSON, offline help/version, CI smoke on Linux and Windows. No writes. |
| M1 — Initialization and policy | Strict parsed filter, repository identity model, isolated public checkout, read-only init preview then reversible init apply; test no public changes, dirty/empty/divergent/incorrect inputs, rollback. |
| M2 — Commit safety | Worktree-aware composable hooks, notes classification/rewrite/fetch/merge, verification engine and secret scanning integration. Fail-closed tests, existing hooks intact. |
| M3 — Snapshot and import | Build canonical eligible tree before push, shared canonical object identity, native client merge, preview and approval; no private data reachable or transferred to upstream. |
| M4 — Durable release | Claim/journal and recovery, notes atomic origin push, explicit upstream push, race/fault injection, real termination and restart, cross-host recovery policy. |
| M5 — Agent and readiness | Versioned built-in skill for Codex and Claude Code, installation/show, Windows/Linux packaging, documented hosting protections and end-to-end acceptance. |

Code lives under `src/`; product integration and unit tests under `tests/product/`; existing feasibility suite remains separate. Tech target .NET 10 chosen for initial implementation, native Git version floor to be set from validated platform matrix (experiments use Git 2.56.1). No third-party runtime dependency in M0. Test Windows with Git for Windows and Linux first; macOS not certified. Versioning and package publication will be a separate explicit decision.

## 9. Definition of ready for real corporate use

All relevant disposable feasibility and product tests pass on supported platforms, with verified no private objects in public candidate history; real provider contract tests for notes/atomic branch pushes and branch protection; reviewed threat model, policy behavior and scoped publisher permissions; init rollback and crash recovery tested; user confirms release-only and no force push; full diagnostic/agent guidance. Never deploy the Python lab or M0 CLI as a publishing tool.
