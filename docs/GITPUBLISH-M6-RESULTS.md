# M6 — Pilot results and open deployment gates

Date: 2026-12-23. Product: 0.1.0-alpha.8 (unchanged).
Pilot code: `3a360c29166484b6b1a9c66c9e998b6cc9cb1444`.
[Corrected CI run](https://github.com/gcapnias/git-publish/actions/runs/51360847489).
[Full regression rerun](https://github.com/gcapnias/git-publish/actions/runs/51360847281).
[Reproducible pilot guide](GITPUBLISH-M6-PILOT.md).

## Evidence

M5 baseline: all eight jobs passed in
[run 51123095831](https://github.com/gcapnias/git-publish/actions/runs/51123095831).
M6 first run passed Ubuntu and failed Windows during initial Bob checkout:
the fixture set core.autocrlf=false after cloning, so the checkout could
be dirty on Windows. The corrected test sets the configuration before checkout.
No production source changes or safety bypass were made.

| Synthetic case | Ubuntu (corrected run) | Windows (corrected run) |
|---|---|---|
| Independent developer clones; private commits and note handover | PASS | PASS |
| First canonical release and fresh public clone isolation | PASS | PASS |
| Existing second checkout adopts published checkpoint without recloning | PASS | PASS |
| Exact client commit imported; second developer releases; ancestry/isolated downstream verified | PASS | PASS |

Local Python 3.12 checks passed: syntax, valid restricted hosted URLs,
rejection of HTTP, URL-embedded credentials, query strings and wrong remote
names; nonempty remote rejected without any ref update. The .NET SDK is
unavailable in the local execution environment, so actual executable tests
run in GitHub Actions.

The corrected Ubuntu run produced canonical releases
`3d811021ea5fc7f09d3e634816ac3e9b5e76e5e8` and
`eaade5795adb5459423c0a1ed3792ab85ae4a2cd`. The client commit
`b52008ec076b68a3449ccfce6dd867936a2159f1` is an ancestor of the second.
The corrected Windows run produced canonical releases `8709fcb0985a27575d144a9faa93bd1c29a97d8b` and `6ced4fe5baa64d1af5653081eb546f2526f0d8be`; client commit `6bf38e780336ff25b65b6434e74a52dae8ff3c1d` is an ancestor of the second. Both jobs explicitly reported existing-peer convergence PASS. These are disposable test objects, not production release identifiers.

## Open gates

- Actual GitHub pair: blocked pending two dedicated empty private test
  repositories and authenticated Git transport. Connected GitHub API access
  is not a Git credential helper; both proposed repos were inaccessible (404).
- Azure DevOps Services pair: pending dedicated test repositories and operator
  authentication. Local runner supplied; no actual Azure transport tested.
- Interactive Codex CLI and Claude Code: pending independent interactive tests;
  Codex CLI is installed in the execution environment, but the GitPublish
  runtime is unavailable there and Claude Code is not present. Test rubric
  provided in the pilot guide. M5 verifies skill installation, not agent
  compliance.
- Least privilege and hosting protection: pending separate real identities,
  provider policies and rule enforcement tests. Local author identities do not
  establish permissions isolation. The existing private GitHub ruleset API
  previously indicated a required plan upgrade.
- Comprehensive historical DLP and additional recovery failure modes remain
  open (dirty partial writes, power loss, backup-free orphan recovery).

## Disposition

M6 is a pilot milestone, not a production release. The reproducible synthetic
workflow passed on Ubuntu and Windows; hosted and interactive acceptance are not complete.
No production/client data was used, no new GitHub repositories were seeded,
and no public package was released.
