# M4.1 — Publication hardening

Version: 0.1.0-alpha.7. Integrated onto the reviewed M4 main baseline in PR #56. All four fresh CI workflows passed at `91b1012d91d140f525056c9a58c8dea6cfddcad0`, including Windows and Ubuntu M4/M4.1 acceptance in [product run 51929761712](https://github.com/gcapnias/git-publish/actions/runs/51929761712). PR #56 merged as `f11cafbce44ed163e3edb28ca136614e1f5f96b3`. Historical development-branch evidence is retained below; production hosting and backup-free orphan recovery remain open.

## Local preparation recovery

The M3 release/import preparation now creates and pins the exact canonical, integration and notes objects before changing working refs. The flushed local journal records the original checkpoint, expected and target OIDs, configuration, policy, scanner and remote identities. Recovery observes the actual ref tuple, validates the canonical graph, integration receipt and notes preservation, and resumes the next step.

`git publish recover --json` inspects a pending local preparation; `git publish recover --resume` continues a clean matching transition. It can recover from an interruption before integration, after integration, after notes, after paired public ref update, or after checkpoint recording. A dirty or unexpected ref/index state is preserved and refused. An interrupted native checkout that leaves a dirty tree, physical power loss and pre-alpha.7 preparation journals require reviewed recovery; no destructive reset is automatic.

## Recovery from a different workstation

When approving publication, request a private recovery copy **before any remote push**:

```powershell
git publish push --dry-run
git publish push --approve PLAN-ID --backup D:\PrivateRecovery\release-42
```

The path must be a new absolute directory outside all Git repositories, from a standalone corporate checkout, on private storage under the operator's control. The copy contains the private Git object database and metadata, exact pinned publication state, separate public Git object database, notes, hooks and checked-out tracked files. It does not copy untracked/ignored working files. The copy is sensitive: use an encrypted, access-controlled storage location; do not put it in a client-visible or public location. Windows storage inherits the parent ACL; GitPublish does not provision ACLs or encryption. Local bare remote paths and configured scanner executables must be accessible at the same identity/path on the recovery workstation. Linked worktrees, alternates, active Git locks and custom worktree configuration are refused.

If the original workstation is unavailable, fence it (stop its publisher / revoke its credentials as appropriate), restore the copy to a private location and run `git publish recover --json` then `git publish recover --resume`. This is the *same* journal and claim, not a new owner or automatic takeover. Remote CAS still prevents divergent publication. If the remote has unexpected refs, recovery refuses. A failed copy before its recovery journal is finalized does not grant permission to push. The original journal is marked attempted/uncertain before the copied journal becomes usable, because either workstation may later submit the same claim. Both retain the marker; abandonment follows the M4 append-only fencing rule. If a copy fails before this marker and the original tuple is unchanged, abandon the explicitly unattempted journal or retry recovery with a new backup destination. Backup retention is the operator's responsibility. The copy may retain private history and local configuration; never send it upstream.

Without a usable recovery copy, an orphaned claim still requires administrative review and fencing. No timeout or automatic stealing is introduced.

## Native pre-push hooks

An intact installed GitPublish pre-push hook is required before publication. Ordinary native pushes are refused while a publication journal is pending: the pre-push ref stream cannot distinguish atomic from non-atomic pushes. GitPublish's controlled private invocation verifies the persisted journal, pinned completion, exact state records and parents, current ref tuple and fast-forward leases, then always invokes Git with `--atomic`. It selects a fresh private, one-invocation hook directory (no persistent config changes); the generated pre-push hook compares actual refs and expected old OIDs, passes the original stream and arguments to the existing chained user hook, and checks journal bytes and local HEAD/notes again. User veto stops the entire transition. The temporary hook directory does not install an alternative native authorization path. Other hooks in the ordinary directory are not invoked by this controlled push; server-side hooks and protections remain in effect. If a managed hook is damaged or missing during recovery, restore the trusted hook before resuming; never bypass it.

Public publication still uses a fresh template-free clone, without inheriting paired-store hooks, credentials, or transport configuration. Local integration's controlled fast-forward still bypasses native merge hooks and explicitly verifies afterward. Custom configured hook paths remain unsupported. Hooks and local journals are cooperative safeguards, not a security boundary against a caller who intentionally disables or replaces them; enforce hosting permissions and append-only state rules.

## Provider validation

The dedicated GitHub Actions provider probe uses synthetic root commits and unique private test refs in the existing **private** GitPublish repository; no application branch or customer repository is changed. It tests atomic branch/state/notes pushes, stale explicit lease rejection and fast-forward CAS, then deletes only its own synthetic refs using their expected hashes. The token is scoped to the isolated job. No actual public repository or cross-provider pairing is configured. The full product protocol still uses disposable local bare pairs for acceptance.

Provider deployment checklist:
- Private origin must restrict deletion and non-fast-forward rewriting of the state branch; limit writers, including bypass roles. Use GitHub branch rulesets where available (https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).
- Confirm atomic updates of corporate branch, notes and state using the actual publishing identity. If the server refuses atomic push, stop; do not fall back to separate pushes.
- Require public fast-forward publication and use separate least-privilege credentials. Forbid direct corporate-to-public pushes by policy/permissions; local hooks are not a security boundary.
- Configure server protections for both hosting providers before using real client data. No repository rules or default branches are changed by the probe.
- See native Git push and hook semantics: https://git-scm.com/docs/git-push and https://git-scm.com/docs/githooks.

## Acceptance

New Python suite `tests/product/test_recovery.py` tests interrupted notes and paired-ref transitions, dirty/tampered journal refusal, exact SHA replay, user pre-push veto and recovery from an independently copied repository after the original is removed. New integration assertions prevent a native push from submitting an unattempted journal claim and verify both copies carry the durable attempt marker. CI also reruns all prior product regressions and M4 remote durability. The .NET SDK is unavailable in the local workspace; actual compilation and product tests run in GitHub Actions.

Remaining: power-loss and dirty partial Git checkout repair, backup-free orphan recovery, separate actual public/other-provider end-to-end testing and production protections.

### Historical GitHub provider results (development branch)

[Private provider probe 51118859924](https://github.com/gcapnias/git-publish/actions/runs/51118859924) succeeded against GitHub on candidate `f99ac8ab01caa165096a8cfa0c284dca1dc6f721`: atomic state/branch/notes update, stale explicit lease rejection without partial updates, subsequent fast-forward CAS, and complete synthetic-ref cleanup.

Read-only ruleset API inspection of this private repository returned HTTP 403 with a plan-upgrade requirement. The repository remains private; no plan, visibility or ruleset change was made. This demonstrates provider primitive compatibility, but not enforcement of production server-side protections on this account.

### Reviewed integration safeguards

Retain M3 scan ceilings, note capacity/metadata verification, merge-policy and ignored-path preflight; local recovery uses only isolated upstream probes and controlled fast-forward with the same LFS and hook restrictions. Retain the M4 caller-termination and native active-claim guard regressions (#54/#55). Fresh CI runs the existing regression matrix and the new M4.1 recovery suite on Ubuntu and Windows. The provider probe remains a separately scoped private-repository workflow; no new write-token probe or deployment-rule change is triggered by this PR.

### Historical product CI evidence (development branch)

- Initial implementation `f99ac8ab01caa165096a8cfa0c284dca1dc6f721`: [run 51118859805](https://github.com/gcapnias/git-publish/actions/runs/51118859805). Both Ubuntu and Windows passed all preceding regression groups, including M4 durability with native hooks enabled. Local integrated-stage recovery passed on both OSes; the paired-stage fixture initially failed because a template-free clone has no hooks directory.
- Fixture correction `76c4bbfcb5e9824c6ed25d2032cdfa3a1977dd03`: [run 51119309104](https://github.com/gcapnias/git-publish/actions/runs/51119309104). All three M4.1 recovery groups passed in Ubuntu job 157860354757 and Windows job 157860354819. No product implementation change was required for the fixture correction.
- Final destination safeguard `3a4ff01dfee8e9081a8f96037527431de064a630`: [run 51119857373](https://github.com/gcapnias/git-publish/actions/runs/51119857373). Ubuntu M4.1 (157862287618), M4 durability (157862287664) and prior regressions (157862287750) passed. Windows M4.1 job 157862287198 passed all groups, including rejection of a recovery destination inside the public bare Git repository. The final Windows smoke/M4 durability reruns were still running when this report was recorded; the initial implementation run already passed those same suites on Windows, before the backup-only destination safeguard was added.


### Historical acceptance disposition (development branch)

All new M4.1 recovery cases passed on Windows and Linux, including exact notes and paired-ref recovery, dirty and tampered journal refusal, native chained pre-push veto, separate recovery copy after original checkout removal, and refusal to create a private backup within the public repository. All GitHub provider primitives passed and test refs were removed. The practical recovery path uses a pre-created trusted copy; an orphaned claim without one is not automatically recoverable. This is a safe-use experimental milestone, not a production certification. M5 can proceed with coding-agent onboarding and a readiness checklist.


### PR #56 first review corrections

- #59: Validate the persisted publication journal, pinned completion and exact state records/parents on every controlled transition; reject substituted claim or private-pushed state commits.
- #58: Refuse all pending-journal native pushes and require the intact managed guard. Only the controlled GitPublish path selects the one-invocation pre-push hook and always uses atomic Git. The real pre-push stream must match the approved expected-old refspecs; existing chained hooks can veto. Test non-atomic native push against a per-ref server update hook and controlled atomic recovery.
- #57: Interrupt a three-way import after notes but before paired-public ref update, and resume the exact pinned reconciled integration and notes. Confirm both remote refs remain unchanged, the paired store contains only the canonical client snapshot, and private objects remain isolated.

The earlier PR #56 candidate (1085d0e) passed all four CI workflows. The revised candidate `91b1012` also passed all four fresh CI workflows, including both M4 and M4.1 acceptance jobs on both operating systems. Historical and earlier evidence remains separately identified.
