# M2.1 — Commit safety hardening

Version: 0.1.0-alpha.4. Historical M2.1 passed on Windows and Linux; reviewed-main integration completed.

Integrated [PR #32](https://github.com/gcapnias/git-publish/pull/32) passed [GitPublish feasibility review regression](https://github.com/gcapnias/git-publish/actions/runs/51746322153), [GitPublish Windows feasibility](https://github.com/gcapnias/git-publish/actions/runs/51746322150), [GitPublish product smoke tests](https://github.com/gcapnias/git-publish/actions/runs/51746322277) at reviewed head `6d7b280453345ba1a052ffb919e16ca62d9efb29` and merged as `cfe2dad0b715685f40f8a5695b5606e62d0f2a52`. Historical development evidence below is separate.

## Worktrees and hooks

- Initialized primary checkout and linked worktrees use Git's absolute per-worktree Git directory and shared common directory. Branches must descend from the M1 inspection starting point; pushes are limited to the currently checked-out branch and private notes. Detached HEAD only during rebase. Git's path-limited temporary commit index is retained.
- Existing native hooks remain untouched unless explicitly opted in via `git publish hooks install --chain`. Existing hook files are moved to adjacent `.gitpublish-user` files, executed before managed hooks, and restored on uninstall. The stdin stream for pre-push/post-rewrite is replayed to both. Custom core.hooksPath is still refused. V1 managed wrappers can be upgraded without replacing unrelated hooks. A shared install lock protects cooperative installations.
- Native tracking config entries added by `git push -u origin` are permitted after hook installation records approved config bytes; other config changes still block. M1 rollback refuses modified config rather than erasing new tracking settings.

## History rewriting and merge verification

Amend and rebase reclassify the resulting commit IDs; old notes may remain on unreachable commits. Missing marks can be repaired. A clean native two-parent merge receives a private note and is accepted only when its actual tree equals Git's conflict-free recomputed merge tree. Recomputation writes temporary objects into a disposable isolated directory with read-only access to the private objects, not to the corporate object store. A deferred clean two-parent merge (merge --no-ff --no-commit followed by commit) is allowed only if its staged tree exactly matches the isolated recomputation. The hook uses an owned copy of the effective index (64 MiB limit) and checks that staged entries and merge parents have not changed. Custom merge drivers, octopus merges, manually resolved or modified merge commits and baseline rewrites are blocked. Pre-commit cannot reliably infer every amend/rewrite intent; post-operation verification is the mandatory gate, and a failed post-hook cannot undo a commit.

## Notes concurrency

Notes are created as a canonical note tree and commit, then installed with Git's expected-old ref compare-and-swap. Post-commit retries on a lost race; explicit repair batches missing notes in one ref update. Incoming notes are fetched only from private origin. Divergent histories may be merged only for compatible additive canonical notes; shared-base deletions, changes and inconsistent data are rejected. The merge commit has both notes parents and can fast-forward both histories. Push guards block non-fast-forward branch/notes updates and deletion/modification of previously advertised notes. Private branch and notes should be pushed atomically.

## Secret scanning

Install a trusted Gitleaks executable separately, then configure it:

```powershell
git publish scanner configure --executable C:\Tools\gitleaks.exe
git publish verify --json
```

The executable path and SHA-256 are persisted in private Git metadata. Configuration runs clean and synthetic-positive probes. Only eligible blob text and eligible/public commit messages are sent to the local scanner via stdin; no protected paths, credentials, scanner output or findings are printed. Execution uses an empty temporary working directory, removes Gitleaks config environment overrides, ignores inline allow directives, redacts output and fails closed on nonzero/error/changed executable. Scanner configuration is optional for M2.1 experimentation, but once configured it is required. Publication readiness remains false. Gitleaks is not exhaustive; stdin does not preserve filename-dependent rules and cannot assure detection of copied/transformed confidential data. External scanner is a trusted executable; no OS sandbox is provided.

## Reviewed-main integration

The M2.1 review branch retains the M1 strict metadata, isolated public transport and confirmed bounded subprocess termination, and the M2 null-OID, staged path collision, hook executable-bit and exact note byte fixes. Stdin-based Git and scanner calls share the reviewed process runner (scanner output discarded, limits enforced); scratch data is retained if process termination cannot be confirmed. History enumeration is bounded to 1,001 commits and per-history tree inspection to 250,000 entries without retaining full history trees. The previous regression suites still run; additional coverage checks stdin round trips, blocked stdin, discarded scanner output, legacy wrapper upgrades and chained wrapper permissions.

## Historical CI evidence

[Final product CI run 51102418167](https://github.com/gcapnias/git-publish/actions/runs/51102418167) passed on Ubuntu and Windows at commit `18b4c500c3dab4e33fb152d64697549b3003798b`. Both matrix jobs passed CLI smoke, M1 initialization, packaging, prior native M2 tests, and all three hardening groups:

- Worktrees, chained hooks, amend, rebase and clean merge.
- Divergent developer notes union and deletion refusal.
- Real Gitleaks scanner and bypass detection.

The initial CI run caught an async span compiler error; the corrected implementation passed Linux and the Windows worktree group in [run 51101338937](https://github.com/gcapnias/git-publish/actions/runs/51101338937). The Windows second-developer fixture then failed because the clone inherited CRLF conversion before its local configuration was set. The final run fixes only the fixture's clone-time configuration, leaving the implementation unchanged. The local execution environment has no .NET SDK; actual compilation and product tests were executed in CI.

## Acceptance and residual limitations

`tests/product/test_hardening.py` runs native Git against disposable repositories: explicit existing-hook chain and restore, linked worktree, branch tracking, amend/rebase, clean merge, public push refusal, independent developer notes divergence / union / deletion refusal, and real scanner rejection and bypass detection. CI installs a pinned Gitleaks v8.30.1 x64 archive verified against the published SHA-256 digest. The earlier product acceptance suites still run.

The private baseline is not yet a trusted release checkpoint. Pre/post hooks are convenience guards, not a remote security boundary. Arbitrary custom hook paths, malicious hooks, arbitrary config changes, crash-safe hook installation, simultaneous external/non-cooperative edits, shallow/grafted history, unrelated branches, conflict resolutions, public imports, canonical release creation and remote provider guarantees remain outside this increment. A full branch-wide publication verification and host-side protections belong to subsequent milestones.
