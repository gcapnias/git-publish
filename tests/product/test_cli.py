"""Read-only product smoke test. Run with Python 3.12 and .NET 10 SDK."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "src/GitPublish/GitPublish.csproj"

def run(args, cwd=ROOT, code=0):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=90)
    assert p.returncode == code, (args, p.returncode, p.stdout, p.stderr)
    if code == 2:
        assert not p.stdout and p.stderr.strip(), (args, p.stdout, p.stderr)
    return p.stdout

def cli(*args, code=0, cwd=ROOT):
    return run(["dotnet", "run", "--no-build", "--project", str(PROJECT), "--", *args], cwd=cwd, code=code)

def main():
    run(["dotnet", "build", str(PROJECT), "--nologo"])
    assert "0.1.0-alpha.1" in cli("--version")
    assert "doctor" in cli("--help")
    cli("publish", code=2)
    cli("doctor", "--bad", code=2)
    # Missing repository values must be rejected before attempting Git diagnostics.
    for args in (("--repo",), ("--repo", "--json"), ("--json", "--repo"),
                 ("--json", "--repo", "--bad"), ("--repo", "--bad"),
                 ("--repo", "--help"), ("--repo", "-h")):
        cli("doctor", *args, code=2)
    with tempfile.TemporaryDirectory(prefix="gitpublish product ") as tmp:
        folder = Path(tmp) / "--example"
        folder.mkdir()
        assert not json.loads(cli("doctor", "--repo", str(folder), "--json", code=4))["workingRepository"]
        run(["git", "init", "--initial-branch=main", str(folder)])
        assert not json.loads(cli("doctor", "--repo", str(folder), "--json", code=4))["originPresent"]
        run(["git", "remote", "add", "origin", "https://example.invalid/private.git"], cwd=folder)
        run(["git", "remote", "add", "upstream", "https://example.invalid/public.git"], cwd=folder)
        config = (folder / ".git/config").read_bytes()
        result = json.loads(cli("doctor", "--repo", str(folder), "--json"))
        assert result["prerequisitesMet"] and result["originPresent"] and result["upstreamPresent"]
        assert result["branch"] == "main"
        # An explicitly relative path that starts with an option-like leaf is valid.
        for args in (("--repo", "./--example", "--json"), ("--json", "--repo", "./--example")):
            assert json.loads(cli("doctor", *args, cwd=Path(tmp))) == result
        assert (folder / ".git/config").read_bytes() == config
        assert not (folder / ".git/index").exists()
        assert "example.invalid" not in json.dumps(result)
    print("Product CLI smoke tests passed.")

if __name__ == "__main__":
    main()
