# Open-source readiness — confidentiality review

Date: 2026-12-25. This review is a **preparation gate, not permission to change repository visibility**. The project remains private. The reviewed product baseline is M3; the experimental development branch contains later milestones and is included in the disclosure perimeter.

## Scope and evidence

The inventory was taken before creation of this review branch. GitHub API enumeration covered all returned Git refs (eight branch heads, six PR head refs; no tag refs), with every returned head reachable from the two main histories.

| Surface | Inspection |
| --- | --- |
| Git history | 67 distinct reachable commits; 61 distinct recursive trees, none truncated |
| Files at historical revisions | 345 distinct blobs: 328 text blobs retrieved and pattern-scanned; 17 archived evidence blobs downloaded by exact historical revision and checked against their Git object IDs |
| Discussion and metadata | Six PRs, 51 issue/PR entries, 145 PR discussion entries, 24 issue comments, and 67 commit messages reviewed by targeted pattern checks; commit author/committer identities inventoried separately |
| Committed ZIP evidence | All 17 archives opened; recursive member names and contents scanned; no extraction errors |
| Actions retained artifacts | 248 of 248 downloaded, archive integrity checked, recursively scanned; three packaged compiled preview binaries inspected by static strings only |
| Actions execution records | All 126 listed runs queried for jobs across attempts; all 408 returned job logs retrieved and pattern-scanned (about 10.5 million characters) |
| Releases | No GitHub releases returned by the repository release listing |

The checks used targeted detection of recognizable credential formats (including GitHub, AWS, Slack and other common tokens), credential-like assignments, known organization/domain strings, pilot identifiers, and selected email/path patterns. Archive scans also inspected nested ZIP/NuGet files and static binary strings. This was not a comprehensive third-party DLP, license-provenance or decompilation exercise. It does not cover deleted/unreachable objects, removed or unavailable historical data, caches, GitHub-side secret values, or any separate private repository. A scan result is not proof of no secrets.

## Findings and disposition

- Credential-shaped text matches in historical tracked source were reviewed in context: intentional synthetic scanner probes and regression fixtures; no confirmed live credential was found by these checks. No token-shaped match was found in the returned job logs or archive member scan.
- Historical commit author metadata contains a non-noreply email address. A visibility change can disclose this metadata. The owner explicitly accepted disclosure on 2026-12-25 and chose to retain the existing history.
- The experimental hosted pilot workflow, guide and historical job log identify two dedicated private synthetic pilot repositories. The development history also records pilot object identifiers. These are not treated as production data. On 2026-12-25 the owner explicitly chose to retain the evidence and repository references; the separate pilot repositories remain private.
- Committed evidence includes temporary execution-workspace identifiers. Three retained package artifacts include historical build-path strings. No organization-specific domain or credential match was found in these archive scans; the owner chose to retain the evidence on 2026-12-25. Compiled package contents were not decompiled.
- A dedicated temporary hosted-pilot credential was used on the earlier experimental branch. The workflow is restricted to that private repository and branch and did not upload the pilot workspace. On 2026-12-25 the owner confirmed that the PAT has not been revoked and directed that it remain available until the remaining development-branch implementation has been integrated through sequential reviewed PRs into `main`. Do not revoke the PAT or remove the Actions secret during that private review phase. Confirm revocation and secret removal afterwards, before changing visibility; the scan cannot verify secret-store state or revocation.
- The owner-approved MIT license is added to the reviewed branch; the owner confirmed the copyright attribution and authority to license the included material on 2026-12-25. Third-party dependencies and workflow actions retain their own licenses. The public README describes M3 accurately and warns against production use.

## Required gates

- [x] Inventory accessible refs, historical trees, text blobs, committed archives, discussions, retained artifacts and job logs.
- [x] Targeted credential and confidentiality checks on the accessible inventory; distinguish synthetic test markers from potential secrets.
- [x] Prepare MIT license and M3 README changes as a dedicated PR.
### Readiness PR gates

- [x] Owner accepts historical author metadata disclosure and retention of evidence, pilot references and historical build metadata.
- [x] Owner confirms copyright attribution and licensing authority. Audit limitations and third-party obligations remain as described above.
- [ ] CI and Copilot review of this PR, address findings, then merge with approval.

### Later public-visibility gates (not blockers for merging this preparation PR)

- [ ] Complete the remaining sequential reviewed implementation PRs from `develop` into `main`, keeping the repository private throughout.
- [ ] After that private review phase, owner confirms pilot PAT revocation and source Actions secret removal.
- [ ] Recheck refs, PRs and Actions surfaces created or updated after this inventory, including this PR's own runs and artifacts.
- [ ] Obtain separate explicit approval to change repository visibility. Do not change visibility as part of this PR.

Do not rewrite or delete history, remove retained evidence, or alter pilot repositories as part of this review without separate approval. If any disclosure is unacceptable, stop and agree on a sanitization plan before publication. A normal deletion from the current tree does not remove historical Git objects, PR discussions or Actions logs. M4 remains a separate reviewed implementation PR.
