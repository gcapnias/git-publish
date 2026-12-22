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
    return p.stdout

def cli(*args, code=0):
    return run(["dotnet", "run", "--no-build", "--project", str(PROJECT), "--", *args], code=code)

def main():
    run(["dotnet", "build", str(PROJECT), "--nologo"])
    assert "0.1.0-alpha.7" in cli("--version")
    assert "doctor" in cli("--help")
    cli("publish", code=2)
    cli("doctor", "--bad", code=2)
    with tempfile.TemporaryDirectory(prefix="gitpublish product ") as tmp:
        folder = Path(tmp)
        assert not json.loads(cli("doctor", "--repo", tmp, "--json", code=4))["workingRepository"]
        run(["git", "init", "--initial-branch=main", str(folder)])
        assert not json.loads(cli("doctor", "--repo", tmp, "--json", code=4))["originPresent"]
        run(["git", "remote", "add", "origin", "https://example.invalid/private.git"], cwd=folder)
        run(["git", "remote", "add", "upstream", "https://example.invalid/public.git"], cwd=folder)
        config = (folder / ".git/config").read_bytes()
        result = json.loads(cli("doctor", "--repo", tmp, "--json"))
        assert result["prerequisitesMet"] and result["originPresent"] and result["upstreamPresent"]
        assert result["branch"] == "main"
        assert (folder / ".git/config").read_bytes() == config
        assert not (folder / ".git/index").exists()
        assert "example.invalid" not in json.dumps(result)
    print("Product CLI smoke tests passed.")

if __name__ == "__main__":
    main()
