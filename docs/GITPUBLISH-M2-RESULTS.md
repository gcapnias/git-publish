# M2 — Commit safety (bounded implementation)

Version: 0.1.0-alpha.3. Status: bounded implementation acceptance passed on Windows and Linux; not production-ready.

## Commands and invariants

- `git publish hooks install|uninstall`: explicit, idempotent installation/removal of four managed native Git hooks. Refuse existing hooks or custom hooksPath and linked worktrees instead of replacing existing automation. Installation changes no Git config. Rollback requires uninstall first.
- Pre-commit uses the actual staged index, including Git's alternate index for path-limited commits. No rename detection: deletion and addition both count. Mixed or empty deltas and policy changes are blocked; staged regular text modes and eligible content checked.
- Post-commit marks private-only commits with the exact note `Private` in `refs/notes/gitpublish`. Public-only commits are unmarked. Post-rewrite examines actual mapped commit deltas where HEAD is supported; manual verification/repair remains required after rewrites.
- `git publish verify [--json]`: no writes, no network. Reclassifies every reachable post-init commit, checks notes, eligible intermediate tree bytes, exact copies of protected blobs seen since initialization, and isolated public history. Built-in content checks reject synthetic private markers, PEM private key headers, LFS pointers, NUL, invalid UTF-8 and unsupported modes. These checks are deliberately conservative, not a complete secret scanner.
- `git publish verify --repair`: adds a missing note only when no other classification error is found. Never alters existing notes or commits.
- Native pre-push permits only private origin, current initialized branch and private notes. If notes are not included in the proposed push, confirm they already match origin before sending a branch. Explicit atomic branch+notes push is recommended. The hook cannot force the native Git client to request atomicity.
- `git publish notes fetch` fetches only from private origin into a private tracking ref. `git publish notes merge` fast-forwards the notes ref with an expected-old ref check; divergence is refused rather than silently resolved.

M1 initialization SHA is the **inspection starting point**, not a trusted reviewed release checkpoint. Every report has `publicationReady: false`. Nothing creates, transfers or publishes a canonical release commit.

## Acceptance

`tests/product/test_verify.py` executes the installed .NET global tool via actual Git hooks, using disposable private/public bare remotes. Covers existing hook preservation, idempotence, private and public classification, read-only verify, mixed staged changes, path-limited commit, boundary rename, missing note repair, inconsistent notes, blocked direct public push, private atomic push, notes fetch/merge, bypassed mixed commit, suspicious text and rollback.

Run via product CI on Windows and Linux or install the locally packed tool on PATH and run the Python file. No third-party Python dependencies.

## CI evidence

[Product CI run 51039867412](https://github.com/gcapnias/git-publish/actions/runs/51039867412) passed on Ubuntu and Windows for implementation commit `ee0dc662cf474239471911b35cced772e6333f71`. Both matrix jobs passed CLI smoke, M1 initialization, packaging, global tool installation and the new M2 native hooks/notes/verification/push guard tests. Local execution environment had no .NET SDK; Python syntax checked locally and actual .NET builds and product tests were executed in CI.

The outstanding Windows feasibility recovery run [50808864667](https://github.com/gcapnias/git-publish/actions/runs/50808864667) also completed successfully (TC21–TC24 including TC22).

## Deliberate limitations / remaining M2 scope

- M1 is restricted to the initialized primary checkout and branch. Linked worktrees, arbitrary branches, composing user-defined hooks, policy changes, merges and detached/rebase states are refused or require explicit review. Post-commit/post-rewrite errors cannot undo commits. Amend/rebase can leave notes missing or stale; verify/repair is the gate. Multi-worktree support and robust composable hook dispatch need further implementation.
- Notes divergence, concurrent notes writers, fast-forward provenance, hook installation crash recovery and remote provider capabilities are not fully validated. The ref repair sequence is not transactionally atomic across multiple notes. No automatic notes merge of divergent histories.
- Built-in marker/PEM and exact blob checks are only initial safeguards. A configurable secret scanner, historical protected content and metadata scanning, full copy detection and release candidate scanning remain needed. Private content can be copied or transformed into eligible files without detection.
- The local config is fingerprinted; changes require review. Local Git hooks, config and notes are not a security boundary: bypasses, direct object transfer and intentional abuse must be addressed with remote permissions and release workflows.
- No upstream publication, release integration, journal or claim. Continue M2 hardening before M3; do not use on a real corporate repository.

