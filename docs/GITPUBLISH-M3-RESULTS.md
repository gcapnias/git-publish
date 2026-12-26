# M3 — Snapshot preparation and public import

Version: 0.1.0-alpha.5. Historical bounded M3 acceptance passed on Windows and Linux; integration onto the reviewed PR #32 baseline completed.

Integrated [PR #39](https://github.com/gcapnias/git-publish/pull/39) passed [GitPublish feasibility review regression](https://github.com/gcapnias/git-publish/actions/runs/51798313454), [GitPublish product smoke tests](https://github.com/gcapnias/git-publish/actions/runs/51798313448), [GitPublish Windows feasibility](https://github.com/gcapnias/git-publish/actions/runs/51798313481) at reviewed head `098be6c42ca69bcc1bd07ecc3e5416b32e8d9453` and merged as `1abb50c292146875e97936d535b2143655983674`. Historical development evidence below is separate.

## Scope

M3 prepares and integrates canonical commits locally and imports upstream contributions. **No command in M3 pushes upstream or private origin.** Ordinary native private branch+notes pushes remain supported; M4 will provide a durable release claim, private atomic push, public fast-forward push and recovery. The tests simulate that future upstream push using a disposable public store only.

## Commands

- `git publish status [--json]`: local checkpoint, integration count and incomplete-operation indicator.
- `git publish diff`: preview eligible release changes.
- `git publish release --dry-run [--message TEXT] [--json]`: check branch, notes, policy, remote identity, upstream tip, eligible blobs and public graph; calculate approval ID and eligible changed paths.
- `git publish release --approve PLAN-ID [--message TEXT] [--json]`: replan, reject stale approval, create canonical commit in isolated public store with only public parents and controlled identity/message, fetch exact object into corporate, create private integration merge preserving protected paths, mark merge with private note and advance local checkpoint. The public commit is unmarked.
- `git publish import --dry-run [--json]` then `git publish import --approve PLAN-ID [--json]`: fetch only public history into temporary independent store, require fast-forward of accepted checkpoint, verify all reachable public commits, and integrate with corporate. Unrelated matching baseline can be explicitly adopted; empty upstream supports a first root release.

Native text three-way merging is used when both sides change an existing eligible file. Independent path edits, additions and deletions are reconciled by comparing base/local/incoming entries. Conflicting changes, add/add and delete/edit conflicts or path/case collisions are refused. No conflict markers are committed. A no-change release creates no commit; a local release ahead of upstream blocks further release until publication is resolved.

The dry-run uses a disposable public clone and does not change private refs/index or paired public refs. Only verified eligible blob bytes are written to the public candidate store. Blobs must round-trip losslessly and object IDs are checked. Candidate commits use GitPublish's public identity, not corporate author or private commit metadata. Secret checking covers public history metadata, regular eligible text and exact protected-blob matches; optional configured Gitleaks continues to apply. This is not a comprehensive confidentiality guarantee.

## Integration verification

The original M1 private inspection baseline remains intact. A local checkpoint records accepted public tip and ordered integration receipts. Verification checks the independent public graph, recognizes canonical public commits by actual reachability, and treats private integration merges separately. Each receipt's parents and ancestry must match the recorded public commit and base; the three-way result is recomputed and compared with the complete private merge tree. Private integration merges require the canonical private note. The public commit must remain unmarked. Private development commits and ordinary clean private merges remain subject to M2 classification. On the initialized branch, verification also requires the latest accepted integration and canonical public commit to remain ancestors of HEAD; resetting or rewriting them away blocks further synchronization.

An exclusive cooperative local lock and fail-closed intent file protect the mutation sequence. If an operation fails after intent creation, the scratch public store and intent are retained; status reports the interruption and ordinary verification/hooks block. M4 must provide reviewed journal recovery and distributed claim/lease checks. M3 does not claim crash-atomic operations, automatic upstream publication, or safe cross-host concurrent release. Only the initialized branch can synchronize; branch/worktree development remains supported as in M2.1. Dirty worktrees, external custom filter/merge drivers, arbitrary remote moves, manual conflict resolution and unsupported object modes are blocked. Standard Git LFS filters are disabled for the controlled fast-forward; LFS pointer blobs are not supported. Remote access is restricted to the existing M1 identity model.

## CI evidence

[Final product CI run 51107304935](https://github.com/gcapnias/git-publish/actions/runs/51107304935) passed on Ubuntu and Windows at commit `91bdd901dae6c84832069e9de8fa92de9f7c64d0`. Both matrix jobs passed CLI smoke, M1 initialization, packaging, prior native M2 and M2.1 tests (including real Gitleaks), and all four M3 acceptance groups.

The initial M3 implementation also passed both platforms in [run 51106535341](https://github.com/gcapnias/git-publish/actions/runs/51106535341). The final run adds checkpoint ancestry refusal, post-integration clean-state check, approved reconciliation result equality, eligible nested-file rename, protected-copy and incomplete-intent tests. The local execution environment has no .NET SDK; native Git plumbing and merge-file commands were tested locally, and actual .NET builds and product integration tests ran in CI. All remotes in acceptance fixtures are disposable local bare repositories.

## Reviewed baseline integration

This milestone retains the reviewed M2.1 JSON schema, exact note/blob validation, bounded history scans, and isolated anonymous public transport from M1. Fresh public probes and clones use owned scratch outside the corporate repository, including empty public repositories (object-format negotiation via clone). Regression tests cover lossless UTF-8 BOM transfer, malformed receipt data, invalid options and refusal of a temporary root inside the private checkout. The synchronization matrix is separate from the existing smoke matrix to retain the 20-minute job limit without crowding out previous tests.

## PR #39 review corrections

- #40: require every integration receipt merge on the initialized branch to occur in the bounded inspected history, rather than only testing the latest merge. Regression corrupts an earlier merge ID with the latest receipt intact.
- #41: explicitly override author and committer names and emails, even when global Git settings provide different identities. Regression tests the actual canonical metadata.
- #42: allow only exact standard LFS filter keys in NUL-delimited name-only configuration checks, including the paired public store. Reject unsupported filters before inspecting status and disable the permitted LFS filters for status and the controlled merge. Regression covers global nested LFS subsections, paired configuration, and accepted exact keys.

## Second PR #39 review corrections

- #43: preview and approval project the bounded corporate and public histories before any synchronization intent or ref update. Already reachable commits are excluded from the new public ancestor count, and new canonical/integration trees are charged to the same entry limits as verification. A near-limit release, an incoming history whose union exceeds the corporate commit limit, and a public graph fitting its own tree budget but exceeding the projected corporate tree budget are rejected without state changes.
- #44: the synchronization CI matrix installs the same pinned, checksum-verified Gitleaks as M2.1. Tests exercise successful scanned release/import, refusal of synthetic secrets in release messages and public commit metadata, and refusal when two individually clean text edits compose a scanner finding only after reconciliation. Rejection output is checked for redaction and refs/index are unchanged.

## Third PR #39 review corrections

- #45: before an applicable preview or approval, calculate exact `ls-tree -r -z` UTF-8 record bytes for projected materialized trees using the same 8,000,000-byte output ceiling as Git. Regression constructs a public tree 20 bytes below the ceiling whose private integration would exceed it.
- #46: reserve space for one new canonical private note using the repository's object ID width and the same count/byte validation used by actual note writes. Regression fills a valid flat note tree to capacity, verifies a no-op still works, and refuses release/import without changing refs/index or leaving a recovery intent.

## Fourth PR #39 review corrections

- #47: inspect the validated corporate note map against all incoming public ancestors before planning and recheck a newly minted canonical object before intent. An incoming object with a private note is rejected even if it is locally present but not reachable from HEAD.
- #48: reject effective nonempty initialized-branch merge options and signature-verification requirements before accepting an operation. The controlled unsigned integration does not silently bypass user policy. Regressions exercise global configuration and refusal of stale approval.
- #49: check all untracked paths, including ignored files, against newly introduced or changed integration files using case-insensitive exact and directory-prefix checks. Recheck immediately before the recovery intent. Regressions cover exact and both prefix collision directions, approval after ignored data is created, and successful import retaining an unrelated ignored sibling.

## Fifth PR #39 review correction

- #50: enforce a conservative 255-byte UTF-8 limit per file or directory component in the shared publication path policy. Plumbing-created upstream trees exercise accepted 255-byte ASCII and Unicode components in preview, rejection at 256 bytes (including a directory and multibyte filename), and refusal of stale approval without changing refs/index or recording recovery intent. This is a portability safeguard, not a guarantee of checkout on every filesystem.

## Final human verification follow-up

- #51: explicitly use UTF-8 for internally created canonical releases, private integration and notes commits, and formatted commit-message inspection. Regressions use effective legacy Git encoding configuration without modifying it, check raw and displayed Unicode messages in both object stores, and exercise scanner verification under legacy log output encoding. Two receipt variants (incorrect first parent and a privately noted integration with correct parents but an unrelated tree) must fail verification and synchronization without changing refs, index, checkpoint or creating an intent.

## Acceptance

`tests/product/test_sync.py` tests disposable local bare remotes, canonical ID equality across object stores, exact protected context preservation, private notes and native private push, repeated release after simulated public push and import, native non-overlapping same-file merge, conflict refusal and unchanged refs/index, empty public root, unrelated baseline adoption, stale approval, nested eligible file rename, exact protected-blob copy, unsafe historical public paths/metadata, accepted-checkpoint reset and a synthetic interrupted-intent refusal. Git object checks assert private commits and protected blobs are absent from the isolated/public stores. Prior M0–M2.1 suites remain in the matrix.

M3 is not production-ready. M4 must implement the durable shared private state and authorization protocol, provider validation, actual remote publication sequence, recovery and race/fault injection before any use with a real client or public remote.
