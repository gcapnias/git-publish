# GitPublish — Gate E: native workflow, release policy and recoverable canonical publication

**Date:** 2026-12-20  
**Environment:** Linux x86-64, Python 3.12.16, Git 2.56.1  
**Result:** 20/20 case IDs passed in the full regression run.
**Scope:** Disposable Git fixtures; no real corporate/client remotes.

Gate E evaluates the canonical-ancestry alternative from Gate D against the original requirements: normal Git commands, private-only notes, release snapshots, and recovery. Each case tests a bounded question. A passing negative control means the limitation was reproducibly demonstrated, not that it was eliminated.

## TC17 — Native commits and hook limitations

A normal `git commit` with partial staging of the same file preserved the staged version in the commit and the remaining edit in the working tree. A conservative explicit routing operation refused the dirty checkout without modifying either history. After a normal stash, it created a canonical public commit from the committed snapshot, merged the exact object into private, verified both histories, pushed, and successfully restored the stash. Neither the unstaged edit nor the private commit object reached origin.

Two actual native hooks demonstrate why a commit or push hook alone is not a transaction:

- A post-commit hook returned exit code 42. The native commit nonetheless succeeded and the commit remained in history; a missing private note was caught by mandatory verification and repaired explicitly.
- A pre-push hook recorded the outgoing ref, then deliberately created another local commit. The original `git push` to the disposable private remote pushed the **old** selected hash, not the new local HEAD. The fixture never attempted this against origin.

The tested alternative is normal `git add` / `git commit` for development, plus an explicit synchronization or release operation that creates canonical public objects and publishes them. Hooks can classify, reject and warn; they cannot be relied on to redirect the commit that Git has already created or change the outgoing ref selected for a push. Transparent automated publication using only unmodified native Git commands is **not established**. A wrapper, Git subcommand, or independent orchestrator is the recommended design investigation; a native pre-push guard should refuse a pending publication rather than silently rewrite the ref.

There is a deliberate distinction between unmarked public-only *deltas* in private history and unmarked canonical commits on public ancestry. Only the latter are exportable as Git objects; the former remain in private history. The proposed release workflow does not claim that every ordinary public-only development commit retains its hash in origin.

## TC18 — History rewrites and Notes

With local configuration:

```sh
git config notes.rewriteRef refs/notes/gitpublish
git config notes.rewrite.amend true
git config notes.rewrite.rebase true
```

The test verified notes on rewritten private commit identities after amend and rebase. A cherry-pick with hooks disabled and a distinct committer identity created a genuinely new object without a note. Verification blocked it and explicit repair annotated it. A mixed amended commit was stopped by verification despite bypassing pre-commit. An already-published canonical commit amended on the public checkout was rejected by a native non-fast-forward push; no force was used.

The initial TC18 fixture accidentally recreated an existing, already-annotated commit object during cherry-pick (same parent, tree and metadata), proving that equal object identity is not evidence that a note was copied. The fixture was corrected by setting a distinct committer identity. Subsequent targeted and full regression results are recorded in the evidence.

Production should treat published canonical history as immutable, use note rewrite configuration as an aid, and independently verify classifications after rewrite operations. Rebases involving existing private integration merges, public history rewrites, interactive rebase/squash, concurrent conflicting notes and provider enforcement remain open.

## TC19 — Release-only publication

Two different policies were executed.

| Policy | New public commits at release | Public identity |
|---|---:|---|
| Accumulate two local canonical public commits; push their tip only at release | 2 | Both exact canonical hashes preserved |
| Accumulate normal public-only private-history deltas; create a single canonical snapshot at release | 1 | Exact release hash shared between repositories |

Withholding a push does not hide the reachable ancestors of the pushed tip. In the first policy both earlier commits became public at release. In the second, the ordinary private-history development commits were never transferred to origin. The release snapshot was created only on public ancestry from the eligible committed tree, then fetched and merged into private. Protected files stayed private. The snapshot can use an explicitly public release message rather than republishing private development metadata.

**Recommendation for the stated release-snapshot requirement:** choose the second policy. Public and private repositories share canonical *release* identities (and incoming client commits), not every individual development commit. Client advances must be integrated first. The first policy remains a possible separate mode, not the default recommendation. A later choice to preserve every intermediate public hash entails publishing that intermediate history.

## TC20 — Canonical publication with the Gate C claim and journal

Gate E reuses the Gate C private state branch and fast-forward-only claim, but adds a journal specifically for publishing **already created and integrated** canonical release objects. The journal stores immutable private branch SHA, public branch SHA, notes ref SHA, prior remote tips, workspace and claim identity. It revalidates the private range, full public graph, branch/URL identity, clean checkouts and equal projected content before pushing.

Publication continues in this order:

1. Acquire exclusive cooperative claim on the private state branch.
2. Record expected existing object and ref identities in the journal.
3. Push the exact private branch and notes ref using native `git push --atomic private` (same remote only).
4. Push the exact public commit to origin using normal fast-forward protection.
5. Update checkpoint, release the claim, then mark the journal complete.

Four injected interruptions were tested: after the atomic private push, after the public push, after local checkpoint, and after claim release but before the journal receipt. Each resumed without creating or replacing any product commit; the same exact canonical hash was published, the notes ref was preserved, and repeated completion was idempotent. A competing independent state checkout could not claim a busy operation. A real server-side update hook rejected the notes update in a separate fixture; the atomic push rejected **both** private ref updates and retry succeeded after removing the hook. An unexpected client commit following the private push stopped publication, retained the busy claim, and did not overwrite the client commit.

This is not a cross-repository atomic transaction. It is a bounded recovery protocol for publication of existing validated objects. The experiment does not journal canonical creation or merging, handle loss of the journal/owner, automatically replan the remote-race case, enforce server authorization, or validate atomic push support on real hosts. The prior Gate C journal still applies to the distinct independent-history experiment. Windows and true process/power-loss testing remain outstanding.

## Evidence and reproduction

- [Full JSON results](../tests/Evidence/Gate-E/test-results.json)
- [TC17 evidence](../tests/Evidence/Gate-E/TC17.zip)
- [TC18 evidence](../tests/Evidence/Gate-E/TC18.zip)
- [TC19 evidence](../tests/Evidence/Gate-E/TC19.zip)
- [TC20 evidence](../tests/Evidence/Gate-E/TC20.zip)

Run from root:

```sh
python tests/run_tests.py TC17 TC18 TC19 TC20
python tests/run_tests.py
```

## Next design decision

A feasible product candidate is emerging: native private development, explicit GitPublish release operation, one clean canonical public release snapshot, merge into private, mandatory verification, atomic private branch+notes push, and journaled publication. A normal Git command can invoke a custom Git subcommand, but its implementation and integration with existing tooling remain unproven.

Before product implementation, agree whether one snapshot per release is desired over preserving intermediate canonical commits. Then validate full release lifecycle (including canonical creation, client divergence, branch merges, multi-developer operation, crash recovery, security controls and Windows). Do not use the test code on real repositories.
