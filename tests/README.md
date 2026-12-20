# GitPublish-Lab — Gate A and B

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
.\.venv\Scripts\python.exe tests/run_tests.py TC07 TC10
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
- `run_tests.py`: runner and JSON report, with per-scenario command logs.
- `../requirements.txt`: no external Python packages.
- `Evidence/`: recorded passing run, per-scenario command logs, and synchronization checkpoints.

Each case creates a new pair of bare remotes, private/public checkouts and independent client checkout. No network connections or existing repositories are required. The lab records exact Git commands, results, checkpoints and retained test repositories in Results. The evidence bundled here contains command logs, not the bulky generated Git directories; rerun to recreate them.

## Safety and scope

The candidate reconciles filtered committed trees against a paired checkpoint and invokes native `git merge-file` for divergent text edits. Conflicts are identified before modifying either tree. Resolution values in TC06 are explicit synthetic fixtures representing a human decision, not automated resolution.

The prototype assumes a equal branch names, branch-specific local checkpoints, immutable synchronized ancestry, fixed filter, ordinary non-executable files and sequential operation. It deliberately does not automate pushes, install hooks, implement crash recovery, support special objects or solve shared state. TC11–TC13 remain untested. Do not run these experimental functions against real repositories.
