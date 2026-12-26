# M5 — Agent onboarding and readiness

Version: 0.1.0-alpha.8. Selectively integrated onto reviewed M4.1 main (PR #56, `f11cafbc`); integrated CI passed on Windows and Ubuntu, with Copilot recommending approval; PR #60 merged as `8d93c38752cf175a002696d12358c8d670bd9622`. The M4.1 reviewed matrix passed on Ubuntu and Windows in [run 51929761712](https://github.com/gcapnias/git-publish/actions/runs/51929761712). Historical M5 development evidence is retained separately below.

## Delivered

- One versioned, embedded GitPublish `SKILL.md` in the .NET tool, compatible with the standard user-level skill format for Codex CLI and Claude Code.
- CLI `git publish skill list | show | status | install | upgrade | uninstall`. Explicit agent selection for writes, profile override for controlled testing, and no project installation. Integrity marker, version guard, cooperative lock, atomic single-file replacement, and refusal to overwrite unmanaged/modified/conflicting or newer files. The reviewed CLI contract is preserved: structured results include schemaVersion 1, and malformed argument errors are stderr-only with exit code 2. File inspection is bounded, and empty, oversized and invalid UTF-8 candidates are retained. No third-party runtime dependency.
- [User guide](GITPUBLISH-USER-GUIDE.md) covers preview package installation/upgrades, agent onboarding, initialization, private/public commit classification, independent preview approvals, imports, publication, recovery and readiness checklist.
- The GitHub Actions agent-readiness job builds, installs the packed tool and runs M5 acceptance in both OS environments. Historical private artifact evidence is retained below; preview artifact upload is disabled in the public repository. No NuGet publication, GitHub Release, tag or client repository creation.
- [Documented agent skill location specifications](https://developers.openai.com/codex/skills) / [Claude Code skills](https://code.claude.com/docs/en/skills).

The skill explains the CLI workflow, forbids unsafe direct upstream pushes and force/rewrite/skip-hook workarounds, requires explicit approval of the current operation-specific plan, and stops when recovery/verification is unsafe. It does not grant authorization or enforce the agent's behavior. Actual interactive Codex and Claude Code discovery/behavior are not certified by the CLI fixtures; installation targets the user-level paths and content format documented by the original implementation. Fresh interactive discovery/behavior remains untested.

## Acceptance

`tests/product/test_agent.py` runs the actual installed tool. It checks read-only list/show/status, two user-level installs, idempotency, managed upgrade, newer version refusal, local modification/unmanaged/extra-file preservation, safe removal, repository and link refusal where the platform allows creating links. A complete disposable developer scenario reviews the policy, initializes, installs hooks, commits private and public changes separately, blocks mixed commits, verifies and pushes private branch/notes, approves two independent publication plans, imports a client's commit, publishes a second snapshot, confirms actual canonical objects/refs and absence of protected history in the public store.

The local workspace has no .NET SDK; Python syntax and source/skill format checks are local, while real build, package installation and acceptance run in CI. Full prior product suite also reruns at alpha.8, including all reviewed M3/M4/M4.1 safeguards. The user guide and embedded skill explicitly require the M4.1 managed pre-push guard, block native pushes during pending publication, and preserve the separate approval and uncertain-claim recovery rules.

## Readiness disposition

M5 is a preview usability milestone, not a declaration of production certification. Remaining deployment gates include actual protected private and public hosted pair validation (including the intended Azure DevOps provider if used), scanner/DLP review, backup-free orphan recovery, power-loss/dirty-checkout recovery, and user/API authorization policies. The historical private repository's GitHub ruleset API indicated a plan upgrade was required. Do not change the visibility of private pilot or client repositories to work around policy limitations. A restricted pilot on disposable or explicitly reviewed test repositories is recommended before real client data.

### Integrated M5 acceptance (2026-12-26)

[Product smoke matrix](https://github.com/gcapnias/git-publish/actions/runs/51942435477), [Windows feasibility](https://github.com/gcapnias/git-publish/actions/runs/51942435382), [feasibility regression](https://github.com/gcapnias/git-publish/actions/runs/51942435386), and [documentation checks](https://github.com/gcapnias/git-publish/actions/runs/51942435389) passed for reviewed commit `b02c83cecf8f4e3f903215f53e151507ff182c90`. The Codex and Claude skill lifecycle tests additionally exercise cross-process lock contention and successful retry for install, upgrade and uninstall. Issue #61 closed on merge. This is separate from historical development-branch acceptance.

### Historical development-branch CI results (2026-12-22)

Original implementation commit: `7597a2f45f23c92b1b2d54a668cc129a9f1d1856`.

| Check | Ubuntu | Windows |
|---|---|---|
| Installed skill lifecycle and ownership safeguards | PASS | PASS |
| Linked skill directory refusal | PASS | PASS |
| Two releases, client import and public object isolation | PASS | PASS |
| Previous product regression jobs | All 3 passed | All 3 passed |

The private package artifact [GitPublish-0.1.0-alpha.8](https://github.com/gcapnias/git-publish/actions/runs/51123095831/artifacts/17573382966) was uploaded by the successful historical Ubuntu M5 job (not the integrated PR candidate). It expires on 2027-01-21. All 8 jobs subsequently passed.


