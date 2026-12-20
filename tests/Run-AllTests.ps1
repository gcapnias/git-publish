# Optional launcher; Python and Git must be on PATH.
# The Python runner is tested on Linux; this wrapper has not been run here.
$ErrorActionPreference = 'Stop'
& python (Join-Path $PSScriptRoot 'run_tests.py') @args
exit $LASTEXITCODE
