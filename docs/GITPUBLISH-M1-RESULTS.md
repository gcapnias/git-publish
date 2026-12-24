# M1 — Initialization and policy (first bounded product increment)

Version `0.1.0-alpha.2`. Native Git commands and local configuration only. No public commit, ref update, synchronization, notes or hook installation is implemented.

## CLI

```powershell
git publish init --upstream "https://example.com/team/product.git" --dry-run --json
git publish init --upstream "https://example.com/team/product.git" --approve <plan-id> --json
git publish init --rollback --json
```

Without an approval ID, init is a preview; it may read the public repository and clone it into an owned temporary directory, but does not change the corporate checkout or remote refs. When interactive and no URL is supplied it prompts for it. JSON mode requires the URL. The plan binds current private HEAD, branch, public tip, policy hash, effective remote addresses, local config hash and readiness. Approval reruns the preview and refuses stale or incorrect IDs. It records counts, not protected paths or remote credentials.

A committed UTF-8 `.gitpublishignore` with anchored literal path or directory rules is required. No wildcards/negation; reserved policy/tool paths protected automatically. Case-insensitive match for exclusions; reject case collisions and ambiguous Windows names. Restrict to regular non-executable UTF-8 text blobs, cap individual blobs at 4 MiB and public commit scan at 1,000 commits. Bound each Git subprocess to 8,000,000 stdout bytes, 1 MiB stderr and 90 seconds; limits stop the operation rather than truncate validation. Scan selected public branch history for reserved paths and synthetic marker/LFS content. This is not a general secret scanner.

Approved local pairing retains existing corporate origin, creates an isolated non-checked-out public clone at `.git/gitpublish/public`, with only upstream as remote, and configures corporate upstream with a deliberately disabled push URL. This is a local guard only. It sets default push to origin. No branch or notes refspec changes beyond the new public fetch refspec. The private pair metadata is outside the product tree.

| Condition | Disposition | Can pair? |
|---|---|---|
| Matching tree, public tip already ancestor | shared-baseline-candidate | Yes |
| Matching tree, no shared public ancestor | integration-required | Yes (no merge) |
| Empty upstream | first-release-required | Yes (no root commit yet) |
| Different product content | reconciliation-required | No |
| Protected public history / invalid policy / dirty checkout / wrong URLs | Block | No |

No trusted release checkpoint is established in M1. Subsequent M2/M3 must verify and integrate history and create a reviewed baseline.

## Config transaction and rollback

Use Git's exclusive config.lock, fingerprint the original bytes and stage a new configuration and isolated public clone under the private Git directory. Before replacing config, install state with original/configured hashes and an original config backup (private). Apply updates no remote refs. Explicit rollback verifies current config still equals the tool-created or original bytes, restores original bytes and archives the isolated pair locally rather than deleting it. A modified configuration is not overwritten. A crash immediately after metadata installation is detected by existing state; rollback can restore the old configuration. Other interruption stages, lock cleanup after a killed process, durability and cross-host concurrency are not fully validated.

## Test status and limitations

Linux Gate F TC21–TC24 passed after the fixture cleanup patch. Product acceptance cases in `tests/product/test_init.py` passed on both Linux and Windows in [CI run 50808864689](https://github.com/gcapnias/git-publish/actions/runs/50808864689), along with compile, CLI smoke tests, tool packaging and installed Git subcommand invocation. The local execution environment has no .NET SDK; actual builds were performed in CI.

The second Windows feasibility run passed TC01–TC20; TC21–TC24 failed during disposable checkout deletion (Windows read-only pack indexes). The lab cleanup is adjusted to chmod only files inside the disposable fixture on PermissionError; rerun restricted to these four cases. [Windows run 50808864667](https://github.com/gcapnias/git-publish/actions/runs/50808864667) passed TC21, TC23 and TC24; TC22 was still running when this validation record was written.

M1 initial scope is standard single-worktree repositories, HTTPS (without embedded credentials) and absolute local bare remotes, matching branch names, no custom origin push refspecs or URL rewrites/includes. HTTPS behavior is not yet validated against real providers. URL alias equivalence, SSH, full filter setup wizard, arbitrary historical content, notes/hooks, first-root and unrelated-history integration, general secret detection, crash recovery and actual publication remain subsequent work. Do not use this as a production publication tool.

## Integration with reviewed M0

The M1 review branch starts from merged M0 and retains both accepted CLI fixes: doctor JSON schema version 1 and rejection of option tokens as values. For consistency with the versioning and usage contracts, init now also emits schemaVersion 1 for every structured response, with malformed option values rejected as usage errors (exit 2, stderr-only). Tests cover preview, approval, blocked or failed operations, rollback, and explicit relative option-like directory paths. No private state format is changed by the CLI JSON field.

The historical Windows M1 Gate F rerun completed successfully for TC21–TC24. The current review branch retains the full 30-case Windows matrix, including TC25, TC28 and TC29 which were blocked on the same pack cleanup problem in M0. The historical product evidence is not a substitute for fresh integrated CI.

Local integrated Linux validation: [all 30 feasibility cases passed](../tests/Evidence/M1-review/linux-full.json). Python product tests compile syntactically; the local host has no .NET SDK, so fresh build, initialization and packaging tests run on GitHub Actions.

## M1 Copilot review corrections

- #13: strict raw-byte UTF-8 decoding avoids UTF-16/UTF-32 BOM autodetection; an explicit UTF-8 BOM remains accepted. Invalid policy, eligible or historical public blob encoding fails before pairing.
- #14: empty upstreams are cloned rather than recreated using Git's default object format. Validate the candidate and installed pair against corporate format, bind the object format to the approval ID and expose it in the plan. Mismatches fail closed. Local bare remote format is also rechecked before apply.
- #15: cache successful blob validation per repository and preview/approval operation, never protected-path decisions. A deterministic Git trace checks actual blob subprocess counts with repeated OIDs.
- #16: corrupt rollback JSON returns the versioned error contract and exit 4, preserving config, state and refs until valid state is restored.

All review regression tests run as disposable repositories; fresh Linux and Windows product CI must verify them before merge.

- #17: Git line-oriented output removes only one terminating LF; repository path and remote configuration whitespace are preserved. Adjacent repositories with trailing whitespace must remain independent during preview, approval and rollback. Linux exercises space, tab, CR and newline path suffixes; both platforms verify invalid whitespace in remote and push-default configuration is rejected. Windows skips only the unsupported path-name fixtures.

- #18: resolve the complete symbolic HEAD and remove only the literal `refs/heads/` prefix, consistently in doctor, preflight, preview, approval recheck and paired checkout validation. A same-named tag cannot alter branch identity or bypass push overrides; detached HEAD refuses initialization.
- #19: strict UTF-8 stdout decoding preserves all metadata, including a leading U+FEFF character; interpret an optional BOM only during blob validation. Remote names and reference lists are not trimmed. Test BOM-prefixed remote names, push overrides, branch names and stale approvals, plus optional BOM policy and prohibited blob content. Both platforms run these new regressions.

- #21: compare normalized corporate origin fetch/push endpoints exactly, preserving case, suffix and trailing slash; reject URL path rewriting, escaped paths and probable case/suffix/trailing-slash aliases between private and public destinations. This is conservative, not proof of server-side repository identity.
- #20: run each public probe and clone from the owned scratch directory, with no inherited Git system/global/repository configuration, credential helper, netrc home, extra headers, ambient proxy, or HTTP redirects. Public HTTPS is anonymous in M1; use a trusted CA (an explicit process-level absolute `SSL_CERT_FILE` bundle is supported) with TLS verification mandatory. Authenticated upstreams, custom corporate proxy configuration and arbitrary server-side aliases are deferred; they must not silently reuse corporate credentials. Local bare pairing remains supported. Loopback HTTPS tests generate a temporary CA and use synthetic credentials only, verifying the two preview transport operations, approval re-probe, clone, refusal of redirects/authentication challenges and untrusted TLS.

- #22: every public clone rejects shallow sources; independently verify the candidate and installed public store are not shallow before accepting them. A shallow repository cannot demonstrate complete selected-branch history, even with an unchanged tip. Preview and approval refuse rather than infer safety from the visible subset. Regression fixtures cover hidden protected history, and replacement of a complete upstream with a shallow copy at the same tip.
- #23: require an existing temporary root outside the corporate checkout and other Git repositories, with no linked ancestors. Both preview and approval refuse unsafe roots before scratch creation or public network operations. Set `TMPDIR` (Unix) or `TMP`/`TEMP` (Windows) to an external non-linked directory if needed. Regression fixtures cover nested/ignored/private Git directories, a linked alias on Unix, and a valid sibling with the same path prefix. This is a conservative filesystem check, not protection against another process concurrently replacing directories.

- #24: enumerate public history using `rev-list --max-count=1001 --all` and reject the overflow sentinel before scanning any public tree. Bound each Git subprocess while draining raw bytes, cancel and terminate on output or time limit, discard stderr, and never decode partial output. Preserve schema-versioned errors (exit 4). Regression fixtures exercise the 1,000/1,002-commit boundary, actual bounded Git arguments, a large repeated-subtree listing and large synthetic Git trace stderr on Linux and Windows. These are per-command limits, not a total network/pack/disk quota or a total workflow deadline; Git may perform additional traversal internally and clones still fetch complete selected history rather than trust shallow history.

- #25: reject UNC, device and mapped network-drive remote paths before probing the remote filesystem. Validate ordinary local ancestors from the root down, refusing reparse points. Local Windows drive paths and anonymous HTTPS remain supported; network filesystems and device namespaces are outside scope. Regression fixtures use loopback-only synthetic UNC and device strings.
- #26: explicitly set GIT_NO_REPLACE_OBJECTS for all Git commands after clearing inherited Git variables and fail preflight for corporate refs/replace. A benign replacement blob must not hide prohibited committed bytes. Tests preserve original objects, replacement refs and metadata on refusal.
- #27: on timeout/overflow, stop storing output, terminate the Git process tree and independently wait up to ten seconds for root exit and both pipe drains. Retain owned scratch/staging data if termination cannot be confirmed; review and remove only after subprocesses have stopped. Refuse new initialization if interrupted staging is present. Retry transient Windows sharing violations only in owned temporary/staging directories after shutdown; preserve the resource-limit error if cleanup fails, and clean scratch before installing the pair. The process tests link the production runner and exercise actual writing processes, deadline and overflow shutdown. The #24 oversized-tree test also checks scratch cleanup. This is not OS-level job-object/process-group containment for arbitrarily detached descendants; it does not claim to verify their exit.
