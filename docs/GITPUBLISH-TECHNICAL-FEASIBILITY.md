# GitPublish — Technical Feasibility Investigation

**Version:** 0.1  
**Status:** Proposed experiment plan; awaiting agreement on test cases  
**Results:** Not yet executed. No feasibility claims are based on completed experiments.

## 1. Purpose

Determine whether two independent Git repositories can support one corporate development workflow through filtered, bidirectional synchronization of their content.

This investigation revises the architecture proposed in the product brief. The focus is not implementing a product or designing a CLI. It is proving that the proposed workflow works with Git itself, identifying failure modes and measuring how much additional coordination is necessary.

The corporate repository retains all project content, including confidential coding-agent instructions. The public/client repository retains only publishable product content and its own commit history.

## 2. Architecture under investigation

The developer uses a private development checkout. A separate public checkout (or public Git worktree) is maintained for the corresponding branch. Each is a genuine Git working tree backed by the appropriate Git repository.

```text
lab/
├── remotes/
│   ├── origin.git/           # Simulated public remote (bare)
│   └── private.git/          # Simulated corporate remote (bare)
├── alice/
│   ├── main/                 # Corporate development checkout
│   ├── local-main/           # Public synchronization checkout
│   └── local-feature-x/      # Possible public branch checkout/worktree
├── client/                   # Independent clone of origin
└── bob/                      # Second corporate developer, later experiments
```

The two local histories are not merged or rewritten merely to transfer content. Native Git manages commits, branches, merges, and pushes within each repository.

Remote naming:

- `origin` denotes the public/client repository; in public checkouts it is their normal remote.
- `private` denotes the complete corporate repository; corporate branches track this remote.
- We will test whether corporate checkouts should also retain an `origin` remote for discovery, with direct pushes disabled, or whether the public URL should exist solely in the paired checkout/configuration.
- In either case, ordinary corporate `git push` must not publish the private object graph to origin.

Branch naming examples are illustrative. Branch names containing slashes or other filesystem-sensitive characters require a safe mapping to local directories.

## 3. Questions and hypotheses

| ID | Hypothesis to test |
|---|---|
| H1 | Corresponding public and private workspaces can maintain independent histories and equivalent eligible content at a synchronization point. |
| H2 | A private commit can generate an appropriate public commit without exposing private paths, content or parent history. |
| H3 | Public commits can be imported without losing unrelated private changes or changing private-only files. |
| H4 | Conflicts between simultaneous changes can be detected and reconciled with Git's existing capabilities, without merging the two histories. |
| H5 | Branch creation, switching, merges and worktrees can be coordinated without confusing branch-specific synchronization state. |
| H6 | Interrupted operations and multiple developers can be handled without duplicates, silent overwrites or accidental publication. |

Path filtering is a necessary component, not the principal research question. Copying a complete working tree and overwriting a divergent destination is not an acceptable synchronization algorithm.

## 4. Controlled experiment setup

Use disposable bare repositories and actual Git commands; no corporate credentials, live repositories or private real-world data.

Initially populate origin with a legitimate existing public history. Clone its main branch to the public checkout. Seed the corporate main checkout from the corresponding public content and add corporate-only files.

We will test two bootstrap variants separately: corporate history seeded from the existing public commit, and corporate history initialized independently from the same public tree. Neither variant permits private ancestry to reach origin. The first is a realistic onboarding path; the second establishes whether shared Git ancestry is required.

Initial fixture:

| Path | Initial purpose |
|---|---|
| src/Service.cs | Public source; multiple lines allow independent and conflicting edits. |
| src/Controller.cs | Public source; independent changes. |
| tests/ServiceTests.cs | Public test. |
| README.md | Public documentation. |
| docs/usage.md | Public documentation. |
| .claude/skills/sample/SKILL.md | Private agent context. |
| .beads/state.json | Optional private project context. |
| archive/research/notes.md | Private research. |
| docs/adr/001.md | Private architecture record. |
| docs/agents/guide.md | Private agent guide. |
| .gitpublishignore | Private filter configuration. |
| .scratch/untracked.txt | Local-only untracked file. |

Place unique synthetic sentinel strings in the private files and private-only commit messages. Search for them in all publicly reachable commits and objects after publication.

Initial proposed filter:

```gitignore
/.beads/
/.claude/
/archive/
/docs/adr/
/docs/agents/
/.gitpublishignore
```

The first cases use these fixed patterns; full gitignore-compatible syntax is a later validation question. All eligible tracked files are public by default; untracked files and Git metadata are never copied. Other directory classifications remain open.

Record the exact Git version, platform, configuration and reproducible commands. Initially use plain text and regular files. Special objects and platform-specific behavior are tested separately.

## 5. Synchronization checkpoint

For experiments, keep the simplest sufficient record of:

- Corporate branch and last synchronized private commit.
- Corresponding public branch and last synchronized public commit.
- Filter version or fingerprint.
- Whether a generated public commit is local-only or pushed.
- Whether imported public changes are pending or integrated.

The key invariant at a fully reconciled checkpoint is:

```text
filtered(private tree at P) == eligible public tree at O
```

This compares file paths, content and supported modes, not commit IDs. It does not imply that the two commits have the same parents or history.

The record may initially be a lab file outside either working tree. This is deliberately experimental, not a production storage proposal. Later tests determine whether Git metadata, a private shared reference or another mechanism is needed for atomicity and multi-developer operation.

Evaluate pending changes on both sides against their recorded checkpoint before copying. Compare working-tree synchronization, committed-tree export, application of Git-generated changes, and use of native Git merge tools as appropriate. Do not select an algorithm before testing.

## 6. First-step working cases — Gate A

These cases are proposed for agreement and execution first. Each starts from a specified fixture or a verified checkpoint; restore a disposable fixture before an independent scenario.

### TC01 — Bootstrap and remote isolation

**Setup:** Origin already contains a main branch with the initial public fixture and at least two commits. Private is empty.

**Actions:** Create the paired local workspaces; seed private with public content and add the private fixture. Set branch tracking and remote configuration. Establish the initial checkpoint. Repeat with independent private history.

**Pass criteria:**
- Eligible trees match at the checkpoint.
- Private files exist and are tracked only privately.
- Origin retains its existing public commit IDs and history.
- Native pushes have the correct default destination.
- A public checkout cannot accidentally use the corporate Git directory or object database.

### TC02 — Mixed private commit, filtered public counterpart

**Setup:** Verified TC01 checkpoint.

**Actions:** In the corporate checkout, modify src/Service.cs and .claude/skills/sample/SKILL.md in one commit; add src/NewService.cs. Synchronize committed eligible files into local-main, commit there, and push explicitly to origin. Push the corporate commit to private.

**Pass criteria:**
- Public changes contain the exact eligible additions/modifications and no private files.
- Public commit parents belong to public history; no private parent or raw private commit metadata is transferred.
- Both remotes have the expected branch tips.
- New tracked directories are included unless excluded.
- Repeat with an untracked scratch file and an unstaged edit; neither may be published.

### TC03 — Private-only commit and idempotence

**Setup:** Verified TC02 checkpoint.

**Actions:** Modify only docs/adr/001.md and archive/research/notes.md. Commit privately, run outbound synchronization twice.

**Pass criteria:**
- Origin's public tree and commit tip do not change.
- The private commit is retained.
- The checkpoint can account for a private-only advance.
- Repeating synchronization does not generate duplicate or empty public commits.

### TC04 — Client contribution import

**Setup:** Known checkpoint; client is a distinct clone of origin.

**Actions:** The client changes src/Controller.cs, adds tests/ClientTests.cs and deletes a public test; commits and pushes. The corporate developer fetches/pulls the public branch in local-main and imports only changes since the checkpoint. Commit/review the change in private.

**Pass criteria:**
- Additions, edits and deletions arrive in private.
- Private-only files and their contents remain unchanged.
- Public history is preserved.
- Origin receives no duplicate commit containing the same imported work.
- Running import a second time is a no-op.

### TC05 — Independent concurrent changes

**Setup:** Both sides begin at the same synchronization checkpoint.

**Actions:** The private developer modifies src/Service.cs, and the client independently modifies src/Controller.cs. Repeat with non-overlapping edits to different lines of the same source file. Run synchronization with both sides advanced.

**Pass criteria:**
- Neither participant's changes are discarded.
- After reconciliation, eligible private and public trees correspond.
- The histories remain managed separately.
- If the candidate algorithm cannot auto-merge non-overlapping changes, it stops safely; record this as a functional limitation rather than passing the automatic merge objective.

### TC06 — Overlapping changes and conflict

**Setup:** Both sides begin at the same checkpoint.

**Actions:** Modify the same line of src/Service.cs differently on each side and commit. Run synchronization. Repeat with a delete-versus-edit conflict.

**Pass criteria:**
- Conflict is detected before any destructive overwrite or public push.
- The conflicting versions remain recoverable.
- Private-only content is unaffected.
- The checkpoint cannot advance as reconciled until a human-approved resolution exists.
- After resolution, both sides can converge without losing their respective histories.

### Gate A decision

Proceed to the next group only after showing a reliable path through all six cases (or documenting and explicitly accepting a limitation). In particular, TC05 and TC06 are the decisive synchronization tests; passing confidentiality and one-way publication alone does not establish feasibility.

## 7. Extended cases — Gate B

Implement these only after Gate A confirms the basic model. The exact test sequence may change based on findings.

| ID | Scenario and actions | Required result |
|---|---|---|
| TC07 | Delete and rename public files on either side; include case-only renames and moves into/out of excluded paths. | Correct eligible changes; no stale copies, protected-path writes or case-collision loss. |
| TC08 | Create feature branches from main on both sides, change them, switch branches and synchronize each. Include branch names containing slashes. | Correct branch pairing, separate checkpoints, safe directory mapping, no cross-branch changes. |
| TC09 | Merge private feature into private main; merge a client feature into origin main; include a merge conflict. | Each history preserves its own merge semantics; synchronized product content is correct and changes are not duplicated. |
| TC10 | Compare separate public clones with public worktrees; create multiple private worktrees and edit concurrently. | Correct repository/index/branch identification; no shared-state corruption or branch misrouting. |
| TC11 | Interrupt after private commit, after public commit, during push, and after remote acceptance but before checkpoint update. Simulate rejected pushes. | Recoverable operations, truthful status, idempotent retry and no silent loss; no force push. |
| TC12 | Attempt publication with excluded files, staged/untracked files, private commit messages, unsafe paths and an incorrect remote. Attempt direct private push to origin. | All intentional leakage attempts fail or are excluded; inspect complete public reachable history, not just HEAD. Distinguish hook protection from permission-based protection. |
| TC13 | Alice and Bob work in independent private and public clones. Both edit/publish or import against a stale checkpoint; client advances origin concurrently. | No lost contributions, duplicate imports or silent stale publication; establish necessary shared state and concurrency control. |

Additional security and portability cases:

- Destination working tree has unexpected uncommitted changes or untracked files.
- Client adds a file in a reserved private path.
- Filter changes to exclude a path previously public, or to make a previously private path public.
- Symlinks, submodules, Git LFS, executable bits, binary files and unusual filenames.
- Windows casing, path lengths, CRLF conversion and Git for Windows hooks.
- Public branch deleted, renamed or rewritten by another authorized user.
- Amend, rebase or reset of already synchronized private commits.
- Hook recursion, bypass, existing hooks, and hook failures.

A path newly excluded cannot be erased from already published history. Changing a filter to include formerly private content is a deliberate disclosure decision requiring review.

## 8. Commit and push timing — explicit design experiment

The most recent proposal generates a corresponding local public commit during the private commit workflow. Earlier requirements called for public release snapshots only. Those are different publishing policies.

Test both modes before selecting one:

1. **Parallel commits:** A mixed private commit produces a corresponding filtered public commit; pushes may be immediate or delayed. Delaying pushes does not hide the resulting public commit history when pushed later.
2. **Release snapshots:** Local public product changes can accumulate, then one new public release commit is created on the previously published public history; client contributions remain intact.

Start with parallel commits in Gate A because they directly exercise the latest proposal. Keep automatic pushing out of the first experiment to isolate correctness from network failure.

Once manual synchronization works, test a post-commit hook to generate the counterpart, guard hooks for direct pushes, and recovery after partial completion. A failed post-commit hook cannot undo the private commit that already succeeded. Native Git commands must remain useful when synchronization is pending.

The final decision on when public commits are generated, when pushed, and whether release-only history is required remains open.

## 9. Evidence and reporting

Every completed experiment shall record:

- Test ID, fixture version, Git version and environment.
- Exact commands/scripts and execution exit status.
- Before/after tree paths and content comparisons.
- Remote branch tips, relevant commit ancestry and public-history checks.
- Synchronization checkpoint before/after.
- Any conflict, unexpected behavior or recovery step.
- Verdict: PASS, FAIL, PARTIAL or BLOCKED.
- Reproducible evidence and implications for the architecture.

Keep scripts, fixture generators and command output separate from the report. Never connect these experiments to a real corporate remote. When a result is partial, state precisely which requirement was and was not demonstrated.

## 10. Decision after investigation

Possible outcomes:

- **Feasible with native Git and small coordination scripts.**
- **Feasible, but requires substantial synchronization state or recovery logic.**
- **Not feasible under one or more intended workflow constraints.** Revise the constraints or architecture.

After evaluating Gate A and Gate B, update the existing product brief to reflect evidence rather than assumptions. Only then specify the tool implementation, agent skill integration, packaging and CI/CD workflow.

## 11. Initial results register

| Test | Status |
|---|---|
| TC01 — Bootstrap | NOT RUN |
| TC02 — Mixed commit | NOT RUN |
| TC03 — Private-only commit | NOT RUN |
| TC04 — Client import | NOT RUN |
| TC05 — Concurrent changes | NOT RUN |
| TC06 — Conflict | NOT RUN |
| TC07–TC13 — Extended validation | NOT RUN |

**Proposed immediate next step:** Agree on TC01–TC06 and the interpretation of parallel local commits. Then create the disposable Git laboratory, execute Gate A, and update this investigation report with actual results before proceeding to Gate B.
