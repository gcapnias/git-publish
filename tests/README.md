# GitPublish-Lab — Gates A–F

An **experimental**, local-only test suite for two independent Git repositories and synchronized product content. This is not the GitPublish product. It never uses real corporate or client remotes.

## Prerequisites

- Python 3.12 (tested on 3.12.16; no third-party packages).
- Git CLI (tested on 2.56.1).
- Enough temporary disk space for local Git clones.

Run the following commands from the repository root. From PowerShell on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tests/run_tests.py
.\.venv\Scripts\python.exe tests/run_tests.py TC21 TC22 TC23 TC24
```

From Linux/macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tests/run_tests.py
```

Optionally run `python tests/run_tests.py --results /path/to/disposable/output`; the runner creates a new unique run directory every time and never deletes earlier runs. It exits 0 if all selected cases pass and 1 if any fail.

The Python runner was tested on Linux. Windows behavior (including case sensitivity/CRLF and the optional PowerShell launcher) has not yet been verified.

## Files

- `lab.py`: disposable fixtures, Git commands, synthetic secret checks and command recording.
- `sync_experiment.py`: candidate synchronization algorithm (fixed exclusion paths, ordinary regular text files).
- `cases.py`: six independently repeatable Gate A cases and their assertions.
- `cases_gate_b.py`: TC07–TC10, path transitions, branch pairs, native merges and worktrees.
- `cases_gate_c.py`: TC11–TC13, recovery, confidentiality, and independent developer coordination.
- `recovery_experiment.py`: persisted local operation journal and guarded resumability.
- `shared_state_experiment.py`: cooperative Git-ref claim and shared checkpoint experiment.
- `classification_hook.py`: native commit hooks for mixed-path rejection and private-only Git Notes.
- `ancestry_experiment.py`: canonical public commit routing and verification, separate from the Gate C journal.
- `cases_gate_d.py`: TC14–TC16, exact public identity, classification and mandatory verification.
- `workflow_experiment.py`: committed-snapshot routing and journaled publication of existing canonical objects under the Gate C claim.
- `cases_gate_e.py`: TC17–TC20, native workflow limitations, rewrites, release policy and recovery.
- `lifecycle_experiment.py`: Gate F initialization with origin private / upstream public and the complete bounded release journal.
- `cases_gate_f.py`: TC21–TC24, initialization, lifecycle recovery, native private push and multi-developer branch merge.
- `run_tests.py`: runner and JSON report, with per-scenario command logs.
- `../requirements.txt`: no external Python packages.
- `Evidence/`: recorded passing runs, per-scenario command logs, and synchronization checkpoints.

Each case creates a new pair of bare remotes, private/public checkouts and independent client checkout. No network connections or existing repositories are required. The lab records exact Git commands, results, checkpoints and retained test repositories in Results. The evidence bundled here contains command logs, not the bulky generated Git directories; rerun to recreate them.

## Safety and scope

The candidate reconciles filtered committed trees against a paired checkpoint and invokes native `git merge-file` for divergent text edits. Conflicts are identified before modifying either tree. Resolution values in TC06 are explicit synthetic fixtures representing a human decision, not automated resolution.

The prototype assumes equal branch names, branch-specific local checkpoints, immutable synchronized ancestry, fixed filter, ordinary non-executable UTF-8 product files. The new bounded recovery experiment explicitly pushes only disposable remotes and injects interruptions; the cooperative private state branch serializes claims. It does not implement full crash durability, production hooks, real secret detection, orphaned-claim takeover or general concurrency safety. The new recovery and shared-state experiments remain deliberately bounded. Do not run these experimental functions against real repositories.

Gate D uses POSIX hook wrappers and an explicit staging-routing operation. It does not transparently replace regular Git commits. Gate E reuses the Gate C shared claim for bounded publication recovery, but does not journal the creation of canonical commits or provide transactionality across remotes.

Gate F uses the revised corporate origin / public upstream convention; Gates A–E retain their historical aliases for regression. The Windows workflow is a separate validation attempt, not a claim of compatibility.
