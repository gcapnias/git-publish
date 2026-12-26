# Final implementation and history reconciliation

Audit date: 2026-12-26. Development preview 0.1.0-alpha.8. No production certification.

## Audited baseline

- Reviewed main: `b816c6eb8dcf437556243bb22f710567f4590111` (merged PR #62).
- Original develop: `5d1c68a92de8e9aeed38dd345e1d28f98815a0da`.
- Common ancestor: `b39a96bc2ef5a4f9a03fe9b4cc5467062633bcef`.
- Branch divergence before reconciliation: 87 main-only commits, 23 develop-only commits.
- Complete recursive Git trees: 119 files on main, 104 on develop; 60 identical shared entries by blob ID and mode, 44 modified shared files, 15 main-only files and no develop-only files. No shared path mode differences.

All 44 modified shared files (10 production, 15 test, 15 documentation and 4 workflows) were compared using the verified contents of both blob versions. Each of the 23 original commit file sets was inspected. The differences represent selective integration, review hardening, tests, documentation and intentionally restricted hosted capabilities; no missing implementation was identified. This is a source and history audit, not formal behavioral equivalence or a new comprehensive DLP audit. M6 added no production source change relative to reviewed M5.

## Original develop commits and reviewed milestone PRs

Feasibility PR #1, M0 PR #8 and M1 PR #12 are in common history. Open-source readiness PR #52 is additional reviewed main history. The following 23 divergent commits map to the later selectively integrated milestone PRs; their original identities are intentionally retained.

### M2 — [PR #28](https://github.com/gcapnias/git-publish/pull/28)

- [`ee0dc662cf474239471911b35cced772e6333f71`](https://github.com/gcapnias/git-publish/commit/ee0dc662cf474239471911b35cced772e6333f71) — Implement M2 bounded commit safety, notes and native hook verification
- [`30e5856f08e42b07595be619483ec62644f11980`](https://github.com/gcapnias/git-publish/commit/30e5856f08e42b07595be619483ec62644f11980) — Record M2 Windows and Linux test evidence

### M2.1 — [PR #32](https://github.com/gcapnias/git-publish/pull/32)

- [`257efa67da12b7913f0b4111e59a4481d9c1c574`](https://github.com/gcapnias/git-publish/commit/257efa67da12b7913f0b4111e59a4481d9c1c574) — M2.1: harden worktrees, hook chaining, merge verification, concurrent notes and scanner
- [`9fa79cb4222a4e37e201d30a8b0d4b855637fd69`](https://github.com/gcapnias/git-publish/commit/9fa79cb4222a4e37e201d30a8b0d4b855637fd69) — Fix .NET 10 async span binding and Windows temporary merge cleanup
- [`18b4c500c3dab4e33fb152d64697549b3003798b`](https://github.com/gcapnias/git-publish/commit/18b4c500c3dab4e33fb152d64697549b3003798b) — Set clone line-ending policy before Windows fixture checkout
- [`748c1a866ec1b6c4e9a8e3450d423e54891da1a6`](https://github.com/gcapnias/git-publish/commit/748c1a866ec1b6c4e9a8e3450d423e54891da1a6) — Record successful M2.1 cross-platform acceptance evidence

### M3 — [PR #39](https://github.com/gcapnias/git-publish/pull/39)

- [`9b0babce19647af2cc74857f240e6df303210951`](https://github.com/gcapnias/git-publish/commit/9b0babce19647af2cc74857f240e6df303210951) — M3: canonical release preparation, approved upstream import and checkpoint verification
- [`91bdd901dae6c84832069e9de8fa92de9f7c64d0`](https://github.com/gcapnias/git-publish/commit/91bdd901dae6c84832069e9de8fa92de9f7c64d0) — Guard accepted checkpoint ancestry and expand M3 acceptance coverage
- [`b477f1ec0e080986d31667b8a22cdd33a4a71c9e`](https://github.com/gcapnias/git-publish/commit/b477f1ec0e080986d31667b8a22cdd33a4a71c9e) — Record successful M3 cross-platform acceptance evidence

### M4 — [PR #53](https://github.com/gcapnias/git-publish/pull/53)

- [`ea7142b2bcca088c923180e8229748cc9c74fbea`](https://github.com/gcapnias/git-publish/commit/ea7142b2bcca088c923180e8229748cc9c74fbea) — M4: durable publication protocol, private claim and fault recovery
- [`bbf27769f3475e76661c2e6e08eacf27bd7c2c79`](https://github.com/gcapnias/git-publish/commit/bbf27769f3475e76661c2e6e08eacf27bd7c2c79) — M4: terminate Windows publisher directly and run durability tests independently
- [`ff9c6d205d1f4895feb4d73145f6c3d9b3ca9a44`](https://github.com/gcapnias/git-publish/commit/ff9c6d205d1f4895feb4d73145f6c3d9b3ca9a44) — Document M4 Linux and Windows durable publication acceptance

### M4.1 — [PR #56](https://github.com/gcapnias/git-publish/pull/56)

- [`f99ac8ab01caa165096a8cfa0c284dca1dc6f721`](https://github.com/gcapnias/git-publish/commit/f99ac8ab01caa165096a8cfa0c284dca1dc6f721) — M4.1: resumable preparation, private recovery copy, native pre-push checks and provider probe
- [`76c4bbfcb5e9824c6ed25d2032cdfa3a1977dd03`](https://github.com/gcapnias/git-publish/commit/76c4bbfcb5e9824c6ed25d2032cdfa3a1977dd03) — M4.1: initialize isolated fixture hook directory and record GitHub provider evidence
- [`3a4ff01dfee8e9081a8f96037527431de064a630`](https://github.com/gcapnias/git-publish/commit/3a4ff01dfee8e9081a8f96037527431de064a630) — M4.1: refuse private recovery destinations inside any Git repository
- [`c1ddb0521d9dae24f07ccb2c4fdc43676386a913`](https://github.com/gcapnias/git-publish/commit/c1ddb0521d9dae24f07ccb2c4fdc43676386a913) — Document M4.1 recovery and GitHub provider acceptance evidence

### M5 — [PR #60](https://github.com/gcapnias/git-publish/pull/60)

- [`7597a2f45f23c92b1b2d54a668cc129a9f1d1856`](https://github.com/gcapnias/git-publish/commit/7597a2f45f23c92b1b2d54a668cc129a9f1d1856) — M5: embedded agent skill lifecycle, private preview packaging and developer acceptance
- [`f2c7321a65b0ae250a073544d5d48e4cbc04717a`](https://github.com/gcapnias/git-publish/commit/f2c7321a65b0ae250a073544d5d48e4cbc04717a) — docs: record verified M5 cross-platform acceptance results

### M6 — [PR #62](https://github.com/gcapnias/git-publish/pull/62)

- [`4410501001f025508e7110644f3687c955e50165`](https://github.com/gcapnias/git-publish/commit/4410501001f025508e7110644f3687c955e50165) — test: add M6 synthetic multi-developer and hosted pilot harness
- [`3a360c29166484b6b1a9c66c9e998b6cc9cb1444`](https://github.com/gcapnias/git-publish/commit/3a360c29166484b6b1a9c66c9e998b6cc9cb1444) — test: set clone line ending policy before Windows checkout
- [`c850a92a21031d1bb91b9e18a3ab726f60ab9269`](https://github.com/gcapnias/git-publish/commit/c850a92a21031d1bb91b9e18a3ab726f60ab9269) — docs: record M6 successful local pilot and outstanding hosted gates
- [`80e9a91db70758f6f1b6a77bb204d58e32453cae`](https://github.com/gcapnias/git-publish/commit/80e9a91db70758f6f1b6a77bb204d58e32453cae) — ci: add guarded hosted M6 GitHub pilot using temporary scoped credential
- [`5d1c68a92de8e9aeed38dd345e1d28f98815a0da`](https://github.com/gcapnias/git-publish/commit/5d1c68a92de8e9aeed38dd345e1d28f98815a0da) — docs: record passing M6 hosted GitHub pilot evidence

## Reconciliation method

The ancestry-only merge commit `f34fc19b6dce8abc798326984203289bb2650e5d` has the audited main tip as first parent, original develop tip as second parent, and exactly the main tree `9076232b3ac754ae1409627d650eae8d335b6f02`. This is equivalent to an explicit ours-strategy merge, not a conflict-resolution preference. It preserves all reviewed source, tests, workflows and evidence while establishing the original history as reachable. Documentation corrections are a separate child commit.

Merge the reconciliation PR using **Create a merge commit**, not squash or rebase, to retain the original commit ancestry. After merge, verify that original develop is an ancestor of actual main and only then fast-forward develop to main with no history rewrite. Until merge and verification, reconciliation of the published branch heads remains pending. In this repository-maintenance context, the ancestry merge is not a GitPublish product synchronization operation.

## Validation and deployment boundaries

The reviewed M6 PR passed all five integrated workflows, and [the post-merge synthetic pilot](https://github.com/gcapnias/git-publish/actions/runs/51981233061) passed. See the [M6 report](GITPUBLISH-M6-RESULTS.md) for precise evidence and remaining gates. The reviewed implementation still requires authenticated isolated hosted transport, fresh hosted GitHub and Azure DevOps validation, interactive agent trials, least-privilege enforcement, comprehensive DLP and additional recovery validation. Historical hosted results are retained but are not certification for the current transport. No production or client data, production deployment, or public package release is authorized. Existing evidence and repository references are retained; credential cleanup and any changes to pilot repositories are separate decisions after reconciliation.
