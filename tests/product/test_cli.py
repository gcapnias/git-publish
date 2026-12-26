"""Read-only product smoke test. Run with Python 3.12 and .NET 10 SDK."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "src/GitPublish/GitPublish.csproj"

def run(args, cwd=ROOT, code=0, env=None):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=90, env=env)
    assert p.returncode == code, (args, p.returncode, p.stdout, p.stderr)
    if code == 2:
        assert not p.stdout and p.stderr.strip(), (args, p.stdout, p.stderr)
    return p.stdout

def cli(*args, code=0, cwd=ROOT, env=None):
    return run(["dotnet", "run", "--no-build", "--project", str(PROJECT), "--", *args], cwd=cwd, code=code, env=env)

def doctor_json(output):
    result = json.loads(output)
    assert type(result["schemaVersion"]) is int and result["schemaVersion"] == 1, result
    assert {"prerequisitesMet", "gitVersion", "workingRepository", "originPresent",
            "upstreamPresent", "branch", "message"} <= result.keys(), result
    return result

def main():
    run(["dotnet", "build", str(PROJECT), "--nologo"])
    assert "0.1.0-alpha.8" in cli("--version")
    assert "doctor" in cli("--help")
    cli("publish", code=2)
    cli("doctor", "--bad", code=2)
    for args in (("push","--repo","--json"),("push","--approve","--json"),
                 ("recover","--repo","--resume"),("recover","--resume","--abandon"),
                 ("push","--approve","id","--backup","--json"),("push","--dry-run","--backup","folder"),
                 ("recover","--backup","folder"),
                 ("skill",),("skill","status","--agent","--json"),
                 ("skill","status","--home","--json"),("skill","show","--agent","codex"),
                 ("skill","install"),("skill","status","--agent","unknown")):
        cli(*args,code=2)
    # Missing repository values must be rejected before attempting Git diagnostics.
    for args in (("--repo",), ("--repo", "--json"), ("--json", "--repo"),
                 ("--json", "--repo", "--bad"), ("--repo", "--bad"),
                 ("--repo", "--help"), ("--repo", "-h")):
        cli("doctor", *args, code=2)
    with tempfile.TemporaryDirectory(prefix="gitpublish product ") as tmp:
        folder = Path(tmp) / "--example"
        missing = doctor_json(cli("doctor", "--repo", str(folder), "--json", code=4))
        assert not missing["prerequisitesMet"] and not missing["workingRepository"]
        assert missing["gitVersion"] is None and missing["branch"] is None
        folder.mkdir()
        not_repo = doctor_json(cli("doctor", "--repo", str(folder), "--json", code=4))
        assert not not_repo["prerequisitesMet"] and not not_repo["workingRepository"]
        assert not_repo["gitVersion"] and not_repo["branch"] is None
        run(["git", "init", "--initial-branch=main", str(folder)])
        no_origin = doctor_json(cli("doctor", "--repo", str(folder), "--json", code=4))
        assert no_origin["workingRepository"] and not no_origin["prerequisitesMet"]
        assert not no_origin["originPresent"] and no_origin["branch"] == "main"
        run(["git", "remote", "add", "origin", "https://example.invalid/private.git"], cwd=folder)
        run(["git", "remote", "add", "upstream", "https://example.invalid/public.git"], cwd=folder)
        config = (folder / ".git/config").read_bytes()
        result = doctor_json(cli("doctor", "--repo", str(folder), "--json"))
        assert result["prerequisitesMet"] and result["originPresent"] and result["upstreamPresent"]
        assert result["branch"] == "main"
        # An explicitly relative path that starts with an option-like leaf is valid.
        for args in (("--repo", "./--example", "--json"), ("--json", "--repo", "./--example")):
            assert doctor_json(cli("doctor", *args, cwd=Path(tmp))) == result
        text_result = cli("doctor", "--repo", str(folder))
        assert "Working repository: True" in text_result and "schemaVersion" not in text_result
        assert (folder / ".git/config").read_bytes() == config
        assert not (folder / ".git/index").exists()
        assert "example.invalid" not in json.dumps(result)
    print("Product CLI smoke tests passed.")

if __name__ == "__main__":
    main()
