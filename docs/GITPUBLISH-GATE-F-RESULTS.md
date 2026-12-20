# GitPublish — Gate F: initiation and complete release lifecycle

**Date:** 2026-12-20  
**Environment:** Linux x86-64, Python 3.12.16, Git 2.56.1; Windows validation is separately tracked.  
**Result:** 24/24 case IDs passed in the full Linux regression run.
**Scope:** Disposable Git fixtures. No actual corporate or client repository was used.

Gate F completes the bounded feasibility investigation and incorporates the revised initialization and remote naming requirements. Earlier gate reports remain historical and use the original remote convention.

## Revised remote model and initialization (TC21)

| Checkout | Remote | Role |
|---|---|---|
| Existing corporate working tree | `origin` | Existing private/corporate Git repository; preserve its URL and branch tracking |
| Corporate working tree | `upstream` | User-supplied public/client repository, fetch-only by workflow policy |
| Separate public synchronization checkout | `upstream` | Public/client repository; publication happens only here |

There is no need to rename the user's existing corporate origin. The public checkout has a separate Git object database and only the public remote. The corporate checkout's upstream push URL is deliberately disabled in the fixture; this is a local guard, not a permission boundary.

Proposed UX (not a shipped CLI):

```sh
git clone <private-repo-url>
cd <repository>
git publish init
# Detect origin; ask for public upstream URL, branch/filter and confirm initial plan.
```

The test confirms:

- Existing public history with corresponding eligible product content can be adopted unchanged and integrated into private.
- Unrelated histories with equal eligible content require explicit approval; only the private history receives a merge with unrelated public history. No private Git objects flow to the public checkout.
- Differing eligible product trees are refused for reviewed reconciliation. No automatic choice of source of truth.
- Empty upstream is detected during preview without changing either remote. With explicit first-release approval, a clean standalone public root commit is created, integrated into private, and later published using the Gate E journal under a shared claim. Preview alone never publishes.
- Repeated initialization, same local remote destination, already configured push refspecs and unexpected corporate push destination are refused. Existing configuration is not silently overridden in these cases.

Initialization currently expects a fixed filter already present in the corporate committed tree, a clean checkout, matching branch names and a reviewed historical boundary. It does not retroactively classify every old corporate commit; the fixture annotates the reviewed private bootstrap/baseline or integration merge. Production needs explicit filter setup, repository identity verification (including remote URL aliases), notes adoption, baseline review, and transactional/idempotent init rollback. A rejected candidate can leave an isolated local public clone for inspection. Empty-upstream bootstrap creates local objects before preparing the publication journal; crash recovery of that initialization stage and concurrent first-time bootstrap are not validated.

## TC22 — Journal across canonical creation and publication

The release claim is acquired before preparing the journal. Eligible committed content, initial object identities, expected public tree and release message are recorded. The next steps create a canonical public snapshot, fetch its exact object into private, integrate it, mark the integration commit private, then delegate exact-object publication to the Gate E journal.

| Interrupted boundary | Expected recovery |
|---|---|
| After canonical commit, before receipt | Recognize expected single child by parent, tree and message |
| After canonical fetch | Fetch again, retain exact object |
| After private merge, before note | Recognize expected two parents and unchanged full private tree |
| After integration note, before receipt | Reuse existing valid note |
| After publication preparation | Resume existing publication journal |
| After atomic private push | Continue public publication |
| After public push | Recognize published exact object |
| After claim release | Restore final receipt from private ledger |

All eight boundaries were exercised using deliberate exceptions; the merge-to-note boundary uses an isolated empty hooks directory to actually expose the missing-note interval. Each recovers the same canonical SHA and exactly one new public commit, and retries are idempotent. An interrupted partial working-tree write is detected and preserved for human review; it is not automatically reverted. These are not OS crash, power-loss, journal theft or cross-host recovery tests.

## TC23 — Native private pushes and notes

Configure the corporate origin to push the current branch and the private notes ref, and fetch the notes ref:

```sh
git config remote.pushDefault origin
git config --add remote.origin.push HEAD
git config --add remote.origin.push refs/notes/gitpublish:refs/notes/gitpublish
git config --add remote.origin.fetch refs/notes/gitpublish:refs/notes/gitpublish
```

The fixture confirms that normal `git push` sends both refs; `git push --atomic` requests same-remote all-or-nothing publication. The latter is recommended for the product workflow; plain push is not atomic. A normal configured fetch gains notes in another clone. A feature-branch HEAD refspec pushes only that feature branch and notes, not main or upstream.

Concurrent notes ref divergence can still reject fetch or push; do not force update it. TC24 demonstrates explicit fetch into a temporary incoming notes ref with `--refmap=` followed by native `git notes merge`. Notes are not transferred to upstream. General notes conflict resolution and remote support for atomic pushes require production handling.

## TC24 — Multi-developer and native clean branch merges

Alice and Bob use independent corporate/public clones and the shared private state branch. Alice commits and pushes private context and a public-only product delta. Bob creates a local feature from the previous corporate baseline, incorporates Alice's main, merges Bob's feature with normal Git, imports a client commit, then claims and publishes a combined canonical release. The other client's stale claim cannot win.

For the new experiment, verification additionally permits a marked ordinary two-parent private merge only when native `git merge-tree --write-tree` produces exactly the merge commit's tree without conflicts. New reachable ancestor commits are independently checked. This intentionally does not accept arbitrary conflict resolution, octopus merges or rewritten public history. The old Gate D verifier remains conservative by default. The first targeted test correctly encountered a non-fast-forward notes fetch; explicit incoming-ref fetch and Git notes merge resolved it, preserving metadata.

The combined public release contains Alice's, Bob's and client's eligible contributions; incoming client/public release hashes are shared; private paths, notes and private objects remain absent from the public fixture.

## Windows validation

The actual execution host is Linux. A GitHub Actions workflow is supplied for running the complete disposable suite with Python 3.12 and Git on a Windows runner, including the PowerShell launcher. Its status must be measured independently; merely supplying a workflow is not evidence of Windows compatibility. Windows path semantics, hook invocation, case-only rename, CRLF and Git URL normalization may require fixes.

## Results and conclusion

- [Full JSON results](../tests/Evidence/Gate-F/test-results.json)
- [TC21 evidence](../tests/Evidence/Gate-F/TC21.zip)
- [TC22 evidence](../tests/Evidence/Gate-F/TC22.zip)
- [TC23 evidence](../tests/Evidence/Gate-F/TC23.zip)
- [TC24 evidence](../tests/Evidence/Gate-F/TC24.zip)

Run from repository root:

```sh
python tests/run_tests.py TC21 TC22 TC23 TC24
python tests/run_tests.py
```

The bounded results support a candidate architecture: adopt the existing private origin, pair clean upstream public history, mark private commits with Git Notes, verify unmarked deltas and full public history, create one canonical snapshot at release, share that actual public identity with private, synchronize notes privately and use a recoverable, serialized release operation. The native commit workflow remains normal, whereas publication is explicit.

The experiments are not a production implementation. Outstanding requirements include secure permission boundaries and separate publishing credentials, trustworthy baseline and filter lifecycle, init and orphaned-claim recovery, arbitrary merge/conflict support, actual crash durability and host/OS validation. The next step is a revised technical specification and phased implementation, not immediate use on real corporate or client data.
