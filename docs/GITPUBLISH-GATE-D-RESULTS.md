# GitPublish — Gate D: shared public ancestry and private commit classification

**Date:** 2026-12-20  
**Environment:** Linux x86-64, Python 3.12.16, Git 2.56.1  
**Result:** 16/16 case IDs passed, including all 13 previous cases and TC14–TC16.  
**Scope:** Alternative architecture, tested only against disposable local repositories.

Gate D investigates the proposal to mark only private commits and verify all unmarked commits before synchronization. Unlike the independent-history projection in Gates A–C, this alternative incorporates the actual public commit objects into the private history.

## TC14 — Preserve exact public commit identity

A Git commit identifies its complete tree, parent commits and metadata, not merely its changed files. A public-only change committed on a private parent therefore cannot be transferred unchanged to origin: its ancestry and possibly its full snapshot expose private data. Cherry-picking creates a different commit object.

The experiment instead routes staged eligible changes to the paired public checkout and creates the canonical commit there. It then fetches the exact commit object into the private checkout and integrates it with a native Git merge. Incoming client commits follow the same fetch/merge direction. The integration merge itself is private.

```mermaid
gitGraph
  commit id: "A"
  branch private
  checkout private
  commit id: "P1"
  checkout main
  commit id: "B"
  checkout private
  merge main id: "M1"
  commit id: "P2"
  checkout main
  commit id: "C"
  checkout private
  merge main id: "M2"
```

Here A, B and C are canonical public objects with identical hashes in both databases. P1, P2, M1 and M2 are private-only objects. Public commits never reference private parents.

Assertions verify exact SHA and raw commit bytes, correct merge base, incoming client commits, no private ancestry or notes in origin, refusal of direct export of a normal private-history public-only commit, and safe abort of a native conflicting merge. The staging approach requires the public tip to have been integrated, matching eligible content, a clean public checkout and no unstaged changes. It clears staged changes only after confirming the public commit's projected tree. **It is an explicit experimental operation, not a transparent native commit hook or a crash-safe transaction.**

Shared ancestry provides an objective record of which public commits have been integrated. It does not by itself solve operation recovery, publication timing, policy identity, or concurrent pushes.

## TC15 — Mark private commits only

The experiment installs real pre-commit and post-commit hooks. The first rejects staged changes mixing protected and eligible paths, including renames crossing the boundary. The second attaches a note to private-only commits:

```sh
git notes --ref=gitpublish add -m Private HEAD
```

The note lives under `refs/notes/gitpublish`, without changing the commit hash. Public-only deltas are not annotated; controlled private integration merges are annotated separately. The note ref is explicitly pushed/fetched **only** via private. Ordinary clone does not automatically fetch it. For example:

```sh
git push private refs/notes/gitpublish:refs/notes/gitpublish
git fetch private refs/notes/gitpublish:refs/notes/gitpublish
```

The latter example is suitable when the local ref is absent or fast-forwardable; diverged notes need a separate incoming ref and reviewed merge. The suite demonstrates two independent developers writing notes to distinct commits, native rejection of the stale update, and successful Git notes merge of disjoint annotations. Conflicting annotations on the same SHA, rewritten commits, rebases, amend, and full hook portability remain untested.

Notes are mutable metadata, not a security boundary or sufficient permission to publish.

## TC16 — Mandatory verification

The prototype checks the trusted private baseline through HEAD and the complete candidate public ancestry before pushing either side.

| Condition | Result |
|---|---|
| Unmarked clean canonical public commit | Accept |
| Private-only change with matching Private note | Accept privately |
| Private-only change missing its note | Block; explicit repair possible |
| Public-only private-history delta | Not a canonical public object; unreconciled content blocks publication |
| Incorrect note, mixed modification, unsupported merge | Block |
| Excluded content in a historic public commit even if removed at the tip | Block |

A controlled private integration merge is an exception to the simple single-parent commit classification: it is marked Private and validated against its public second parent and first-parent delta. Other private merges are currently refused by the verifier. Missing private-only notes can be repaired only if every classification error is an unambiguous missing private note. If any mixed or otherwise invalid commit exists, repair refuses to change notes. Verification is read-only by default.

The pre-push gate also requires the canonical public tip to be integrated into private, equal projected content, and the expected push destination URLs. It pushes private branch, private notes and public branch separately, without force. The synthetic confidential marker and restricted file modes are deliberately conservative test oracles, not general secret detection. Local hooks can be bypassed and a direct push outside this operation is not protected by this verifier.

## Execution evidence

- [Full JSON results](../tests/Evidence/Gate-D/test-results.json)
- [TC14 evidence](../tests/Evidence/Gate-D/TC14.zip)
- [TC15 evidence](../tests/Evidence/Gate-D/TC15.zip)
- [TC16 evidence](../tests/Evidence/Gate-D/TC16.zip)

The initial targeted run had TC15 and TC16 passing; TC14 reached the expected safe rejection but asserted an incorrect rejection-message string. That assertion was corrected, additional notes concurrency and repair tests were added, and the full suite passed. The previous Gate A–C evidence remains in the repository.

Run from the repository root:

```sh
python tests/run_tests.py TC14 TC15 TC16
python tests/run_tests.py
```

No external Python libraries or network remotes are needed.

## Recommendation and outstanding decisions

Prefer canonical public objects plus private-only annotations as the next architecture candidate. Never push private-history commit objects to origin just because the changed paths look public. The public checkout must be the place where canonical public commits are created; incoming public commits may flow unchanged into private.

Next validate:
1. Transparent normal Git commit workflow (including hooks, partial staging and commit failure), or deliberate explicit routing if native hooks cannot safely provide it.
2. Release-only publication of accumulated canonical commits versus publishing only one release snapshot. Pushing a canonical tip also publishes its reachable ancestors; squashing them into a single release snapshot would sacrifice their original hashes.
3. Integration with Gate C's journal and shared state, concurrent note/ref operations, orphan recovery, native branch workflows, merges, and conflicts. The current two experiments are not yet integrated.
4. Production confidentiality, client-side bypass controls and Windows behavior.

This gate establishes feasibility of shared public identity and mandatory verification under bounded assumptions. It does not establish a production-safe publishing tool or eliminate the need for durable synchronization state.
