---
name: gitpublish
description: Use when working in a GitPublish-paired corporate repository, classifying private and public changes, verifying commits and notes, importing client changes, preparing or publishing a release snapshot, or recovering an interrupted GitPublish operation. Keep corporate context private and use the GitPublish CLI rather than direct upstream pushes.
---

# GitPublish

Work in the corporate checkout. Its `origin` is private and its `upstream` is the client/public remote. GitPublish uses a separate isolated public object store and publishes **release snapshots**, not the full corporate history.

## Inspect before changing anything

Run the following from the intended corporate checkout:

```sh
git publish --version
git publish doctor --json
git publish status --json
git publish --help
```

If GitPublish is missing, report that and ask the user to install the trusted package. If the repository is not paired, do not infer a public URL, initialize, or change remote configuration without the user's approval. Inspect `.gitpublishignore` to identify protected paths. This is a separate publication policy, not `.gitignore`; rules are anchored literal paths or directory prefixes, not glob patterns. New eligible paths are public by default. Escalate unclear classification or policy changes.

If status reports an incomplete operation, follow the recovery section before any new work or publication. If the private remote reports another publisher's active claim, wait for that owner to recover; do not bypass the guard.

## Normal development

- Use native Git for ordinary commits and branch/worktree development. Keep private-only changes (agent instructions, internal ADRs, research, etc.) separate from public-eligible changes. Stage explicitly selected paths, not an unexplained bulk `git add -A`.
- Managed hooks mark private-only commits with Git notes under `refs/notes/gitpublish`. Absence of a note is **not** proof that a commit is public. Do not edit notes yourself or use a tag to classify a commit.
- Run `git publish verify --json` before synchronization. If verification blocks, diagnose and report the error; never bypass the hooks or scanner. Only explicitly approved, unambiguous repairs use `git publish verify --repair`. Use `git publish notes fetch` and `git publish notes merge` for compatible private-note synchronization when instructed, not forced note updates.
- When the user authorizes an ordinary private push, keep the branch and notes together. For a notes-bearing checkout: `git push --atomic origin HEAD refs/notes/gitpublish:refs/notes/gitpublish`. For a checkout without a notes ref, do not invent one; use the permitted private branch push. Confirm the branch, destination and verification result first. This is not a public release.
- Never send corporate files, notes, metadata, credentials, internal commit messages or backup content to the public remote. Do not paste sensitive content in chat or logs. Never push from the corporate checkout to upstream, use `--all`, `--mirror`, `--tags`, force-push, or use `--no-verify`. Do not push the isolated store manually.

## Review and approval boundaries

Each preview is read-only with respect to managed refs and remotes. Present a concise plan (operation, branch, expected refs, eligible paths/count where available, and relevant warnings). Ask the user to explicitly approve the **actual current plan ID and operation**, then use only that ID. A request to develop or commit code is not authorization to release it. Do not turn a dry run into an automatic approval; do not silently retry with a new plan ID. If the user already explicitly approved the exact current plan, do not ask twice.

### Initialization (only if requested)

Have the user review the committed publication policy, private origin and intended upstream. Ensure a clean working tree. Run:

```sh
git publish init --upstream <user-approved-url> --dry-run --json
git publish init --upstream <user-approved-url> --approve <approved-plan-id> --json
```

The two lines are separate review steps. After initialization, install hooks only with approval: `git publish hooks install`, or `git publish hooks install --chain` if an existing user hook needs to be preserved. Configure a trusted scanner with `git publish scanner configure --executable <approved-absolute-path>` when authorized. Never replace an existing hook or modify the private policy to make a sync pass.

### Import client/public changes

On the initialized branch with a clean tree and successful verification:

```sh
git publish import --dry-run --json
git publish import --approve <approved-plan-id> --json
```

Review first. Imports integrate an exact public commit; they do not themselves publish a release. On conflict, unexpected upstream movement or unsupported changes, stop and request a reviewed reconciliation. No reset, rebase or manual upstream push to clear the error.

### Prepare and publish a release snapshot

On the initialized branch with a clean tree and successful verification, use **two separate approvals**:

```sh
git publish release --dry-run --message "Approved public release description" --json
git publish release --approve <approved-release-plan-id> --message "Approved public release description" --json
git publish push --dry-run --json
git publish push --approve <approved-push-plan-id> --json
```

Before the push preview, confirm the intact GitPublish managed pre-push hook is installed; if not, stop for reviewed installation or restoration. Ordinary native pushes are blocked while a publication journal is pending. GitPublish's controlled private invocation is atomic and existing chained user hooks can veto it. The release preparation changes local objects and refs only. The push plan is a new review, not the release plan: it first coordinates the private branch, notes and state, then publishes only the canonical public snapshot. The same approved release message must be used at preview and preparation; keep it public-safe. Prefer an operator-chosen private, access-controlled, encrypted recovery destination using `--backup <new-absolute-private-directory>` on the approved push. Never use a location inside a Git repository.

After publication, confirm success and report the canonical public SHA and private integration SHA from the result. If not successful, inspect the recovery state rather than retrying switches or raw Git commands.

## Recovery

```sh
git publish recover --json
```

Report the stage and stop for review. Only with explicit authorization for that recorded operation, run:

```sh
git publish recover --resume --json
```

The command checks exact refs and resumes the same operation. An unexpected ref, dirty tree, unavailable original workstation without a valid recovery copy, or incompatible policy/configuration needs administrative review. Never delete or edit the journal, rewrite/delete the private state branch, steal a claim, use destructive reset, or use a force-push. `recover --abandon` is only for a demonstrably unacquired publication claim and requires explicit approval. A failed or terminated publisher or an unchanged remote tuple does not establish safety for an attempted or uncertain claim; the append-only state must prove the original claim is fenced out. A recovery copy contains private history; fence the original workstation and resume from a restored trusted copy, not a new unrelated checkout.

## Limits

This skill instructs an agent; it does not enforce security or grant permission. GitPublish remains experimental. Only use real client repositories after operators validate hosting protections, scoped credentials, scanner policy and recovery procedures. On unsupported operations, changed policy, unsafe content, divergent history, or any refusal, stop and ask for review.
