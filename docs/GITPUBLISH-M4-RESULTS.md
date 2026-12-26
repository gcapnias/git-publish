# M4 — Durable remote publication

Version: 0.1.0-alpha.6. The original implementation on the experimental development branch passed bounded distributed-publication acceptance on Windows and Linux. The reviewed integration on M3 (PR #53) passed all four CI workflows at `037c3308d607c5087ead28ccb6fd32011c7cafb9` and was merged; historical development-branch evidence remains below. Local preparation recovery and production hosting readiness remain open.

## Workflow

1. Use M3 `git publish release --dry-run` and `release --approve PLAN-ID` to prepare an isolated canonical snapshot and verified corporate integration locally.
2. Run `git publish push --dry-run`; review the two expected branch tips, notes, private state, immutable targets, policy and tree digest.
3. Run `git publish push --approve PLAN-ID`. A stale approval is refused. The command creates three private state commits, pins them locally, and persists the flushed publication journal before any remote ref update.
4. The private `refs/heads/gitpublish-state` claim advances using an exact expected-old comparison. One shared claim covers the initialized branch pair. The state history is private; its records contain remote identity hashes, object IDs and policy/scanner fingerprints, not remote addresses or files.
5. The corporate branch, `refs/notes/gitpublish`, and state phase advance together using an atomic private push. The public push starts only after all three private refs match the expected stage.
6. Only the exact canonical SHA from a fresh isolated clone of the verified public object store is pushed to upstream. The M1–M3 public transport restrictions remain in effect; paired or corporate transport configuration is not reused. After both remotes are observed at their expected targets, a final state commit completes the claim and the local journal is removed.

All updates independently require a fast-forward or creation. Explicit Git expected-old leases are used as CAS guards, **not as permission to rewrite** history. No forced non-fast-forward or deletion is authorized. The alpha.6 protocol used `--no-verify` for controlled publication. Alpha.7 (M4.1) refuses native pushes during pending publication. A controlled atomic private push validates the journal and actual ref stream, invokes the chained user pre-push hook in its one-invocation hook path, and preserves public isolation in a fresh template-free clone. Server-side hooks and protections still govern it. Tags and submodule pushes are disabled.

## Recovery

`git publish recover --json` inspects the exact local operation and the observed remote refs:

| Observed state | Next action with explicit --resume |
|---|---|
| before-claim | Try claim CAS |
| claimed | Atomic private branch + notes + state |
| private-pushed | Push canonical public commit |
| public-pushed | Complete private claim |
| complete | Clean up local journal |
| unexpected | Refuse; preserve journal and all commits |

Recovery revalidates the local checkpoint, notes, scanner, remote identity, tree and three exact state objects. There is no automatic expiration or claim stealing. Before submitting the initial claim CAS, the publisher atomically replaces the flushed journal with a monotonic attempted-claim marker. A client failure or termination does not prove that the private receive-pack has stopped. `--abandon` is permitted with the original ref tuple only if the journal explicitly records no attempt. An attempted or legacy/uncertain journal requires a strictly advanced private state tip, descending from the expected-old tip (or created in place of its original absence) and with no ancestry containing this claim. Under the required append-only server state policy, this fences the original expected-old lease. A changed branch, public ref or notes ref alone does not suffice. Otherwise preserve the journal and pin and resume or obtain reviewed recovery; no acquired or partially completed claim may be abandoned.

Cross-host policy: another clone cannot take over an active claim. The original host must resume, or its trusted repository metadata/object store and journal must be restored from backup with the original pairing intact. If that is impossible, an administrator must review and fence the original publisher and reconcile the exact remote refs; no automatic recovery command exists for that case. State branch deletion/rewrites must be prohibited on the server. A client advance while a claim is active stops automated recovery rather than overwriting the client.

Prepared release receipts must identify the operation as a release (alpha.6 or later); older prepared alpha.5 receipts require reviewed migration. This milestone separates local M3 preparation from the distributed transaction. An interrupted M3 local preparation remains fail-closed and requires reviewed manual recovery. The journal flush and rename target process termination; directory fsync, power-loss guarantees and cross-host takeover are not certified. Local journal and Git directory must be protected by filesystem access controls. Noncooperative external pushes, server protections, actual provider capability and deployment configuration need further validation. No real client or public remote is used in acceptance.

## Acceptance cases

`python tests/product/test_publish.py` (installed .NET tool, Python standard library) is wired into the Windows/Ubuntu GitHub Actions matrix:

- preview and stale approval do not modify refs;
- reject private notes push and verify atomic branch/state preservation;
- reject public push, then reject completion; recover each exact phase;
- repeated release after importing a client change;
- terminate the process tree while upstream is blocked, restart from journal;
- terminate only the publisher while an accepting private claim hook is blocked; refuse abandonment (including a legacy journal), allow the delayed claim to land, and resume with the original journal and pin; refuse abandonment when only the public ref changes while the attempted claim’s expected state tip remains unchanged;
- from a second initialized checkout, refuse valid native branch/notes pushes during claimed and private-pushed phases; allow an independently verified feature/notes push after completion;
- competing developers: one wins, the other refuses/abandons an unacquired claim;
- concurrent client advance: stop, no overwrite or claim theft;
- assert the actual public repository contains canonical IDs and no private commits, blobs, notes or state ref.

Local environment has no .NET SDK; Python syntax and native Git push/fetch primitives were checked here. The .NET build and acceptance suite ran in CI; see the verified evidence below.


## Reviewed M3 integration

The separate M4 review preserves reviewed UTF-8 integration metadata, receipt-chain and tree validation, verification budgets, merge policy and ignored-path checks, and existing M3 regression coverage. M4 receipts explicitly identify release or import; older receipts remain verifiable but are not accepted as publication approval. Public observations and the final public push use an owned scratch directory and the existing isolated transport runner. Actual authenticated provider publication is not certified by this integration.

The M4 acceptance suite additionally checks that legacy or malformed receipt operation metadata cannot authorize publication and that paired checkout push-option configuration does not leak into public transport. Fresh Windows and Ubuntu CI is required for this PR. No hosted pilot or production credentials are used.

## Historical development-branch CI evidence

Implementation commit: `ea7142b2bcca088c923180e8229748cc9c74fbea`.
[Product CI run 51111724660](https://github.com/gcapnias/git-publish/actions/runs/51111724660).

Ubuntu job 157833546105 passed all build, packaging, prior regression tests and the five M4 acceptance groups:

- atomic private rejection, upstream rejection and completion recovery;
- repeated publication after client import;
- actual publisher/process-tree termination and restart;
- concurrent developers: exactly one publication, no loser objects;
- concurrent client advance: no overwrite or claim theft.

Windows job 157833545447 passed build, packaging, prior regressions, atomic fault recovery and repeated release. The termination harness failed because Windows taskkill /T returned exit 255, before the recovery assertion. The updated harness terminates the actual installed apphost, releases the rejecting receive hook, and checks restart. The dedicated M4 matrix runs independently of the earlier regressions.


### Corrected acceptance run

Harness/CI commit: `bbf27769f3475e76661c2e6e08eacf27bd7c2c79` (no product code changes).
[Product CI run 51114714281](https://github.com/gcapnias/git-publish/actions/runs/51114714281).

| Case | Linux | Windows |
|---|---|---|
| Atomic rejection, upstream rejection and completion recovery | PASS | PASS |
| Repeated publication after client import | PASS | PASS |
| Actual publisher termination and restart | PASS | PASS |
| Concurrent developers: exactly one publication, no loser objects | PASS | PASS |
| Concurrent client advance: no overwrite or claim theft | PASS | PASS |

Dedicated durability jobs 157844082517 (Ubuntu) and 157844082604 (Windows) completed successfully.
All pre-M4 product regressions passed on both platforms in the original implementation run; the corrected run also passed the full Ubuntu smoke job and its Windows regression rerun was still executing at the time of this report. All remotes in these tests were disposable bare repositories.

Recommendation: M4.1 should address interrupted local preparation, orphan-owner reviewed recovery, server-side protections and a provider-backed private test before M5 agent onboarding. Do not equate this bounded experimental acceptance with production readiness.

M4.1 extends preparation recovery and private recovery copies; see [M4.1 results and limitations](GITPUBLISH-M4.1-RESULTS.md).
