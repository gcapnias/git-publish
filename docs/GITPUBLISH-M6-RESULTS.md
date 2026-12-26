# M6 — Pilot results and open deployment gates

Date: 2026-12-23. Product: 0.1.0-alpha.8 (unchanged).
Pilot code: `3a360c29166484b6b1a9c66c9e998b6cc9cb1444`.
[Corrected CI run](https://github.com/gcapnias/git-publish/actions/runs/51360847489).
[Full regression rerun](https://github.com/gcapnias/git-publish/actions/runs/51360847281).
[Reproducible pilot guide](GITPUBLISH-M6-PILOT.md).

## Historical development-branch evidence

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

## Historical hosted GitHub pilot — PASS (earlier implementation only)

2026-12-23, [run 51364225386, attempt 2](https://github.com/gcapnias/git-publish/actions/runs/51364225386), job 158698678654. The dedicated fine-grained credential was provided as an Actions secret; both test repositories were private and empty before seeding. The actual installed preview exercised GitHub HTTPS transport. All four scenarios passed, including existing-peer convergence without recloning. The workflow explicitly reported hosted acceptance PASS.

| Observed remote | Ref | Final commit |
|---|---|---|
| pilot-origin | refs/heads/main | `38b30e410a5ec6748ece3484f03fb3451362962d` |
| pilot-origin | refs/heads/gitpublish-state | `f95d6081592c45c9beb10b6926039e280fb9b1f3` |
| pilot-origin | refs/notes/gitpublish | `52357d3df8f2cd76fef9d66bf031890d2da96513` |
| pilot-upstream | refs/heads/main | `cb181d3d267f81b7c408b48e0a802d1e5e3e39cd` |

Canonical release 1: `79df99857624f36eeb57deb3755e6427e39fa8a1`.
Canonical release 2: `cb181d3d267f81b7c408b48e0a802d1e5e3e39cd`.
Client commit: `3a49070b3ed08837c229265dce3203b8f74519ce`.
The program verified that canonical and client ancestry survived; a fresh downstream clone contained no selected private objects or protected paths. Separate read-only GitHub API queries confirmed the remote ref sets and the upstream tree containing only client.txt, product.txt and src/alice.txt, src/bob.txt, src/next.txt.

Both pilot repositories remain private and contain only synthetic test data. This establishes historical hosted compatibility for the earlier tested single-credential scenario, not compatibility of the current isolated transport, least-privilege separation or a full server object-storage audit. Retain the repositories as evidence; remove the source Actions secret and revoke its temporary PAT after implementation reconciliation. No hosted rerun is authorized by this milestone.

## Integrated M6 acceptance (2026-12-26)

The synthetic pilot is integrated onto reviewed M5 (PR #60). The public-repository PR and main CI matrix runs only the local synthetic harness on Windows and Ubuntu and requires successful existing-peer convergence. All five integrated PR workflows passed at reviewed head `2b5c48ba80f88c8fbf11355c6b61089334427354`: [synthetic pilot](https://github.com/gcapnias/git-publish/actions/runs/51969131080), [product smoke and regression](https://github.com/gcapnias/git-publish/actions/runs/51969131057), [Linux feasibility regression](https://github.com/gcapnias/git-publish/actions/runs/51969131026), [Windows feasibility](https://github.com/gcapnias/git-publish/actions/runs/51969131020), and [documentation checks](https://github.com/gcapnias/git-publish/actions/runs/51969131019). The local pilot logs for [Windows](https://github.com/gcapnias/git-publish/actions/runs/51969131080/job/160679730662) and [Ubuntu](https://github.com/gcapnias/git-publish/actions/runs/51969131080/job/160679730958) confirmed the clean configuration, existing-peer convergence, synthetic scenario success and original configuration restoration. [PR #62](https://github.com/gcapnias/git-publish/pull/62) merged as `b816c6eb8dcf437556243bb22f710567f4590111`; its [post-merge pilot](https://github.com/gcapnias/git-publish/actions/runs/51981233061) also passed. These are local synthetic results on hosted runners, not authenticated hosted-remote acceptance. The [historical hosted workflow implementation](https://github.com/gcapnias/git-publish/blob/9941a4e1e7ec0d70a27e098459493b7869cedb17/.github/workflows/gitpublish-hosted-pilot.yml) is preserved in history; the current workflow is disabled in all repository visibilities and uses no credentials; the historical hosted results above are evidence for the earlier tested commit, not a rerun of this candidate. No pilot repository or credential changes are part of this milestone. The integrated isolated public transport does not inherit authentication for private hosted upstreams; the runner rejects both hosted provider modes before any Git operation or workspace creation. A value-checked inherited Git configuration allowlist refuses unknown settings, includes, URL rewrites, remote overrides, and executable hooks (including upload-pack hooks) before local repository setup.

## Open gates

- Authenticated isolated public transport and fresh hosted validation: pending separately reviewed capability. Historical GitHub results do not certify the current reviewed transport. Azure DevOps Services remains untested.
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
workflow passed on Ubuntu and Windows for the reviewed integration. The earlier implementation passed the actual hosted GitHub pair; authenticated hosted transport for the reviewed version, Azure DevOps and interactive acceptance are not complete.
No production/client data was used, only the two dedicated private GitHub pilot repositories were seeded,
and no public package was released.
