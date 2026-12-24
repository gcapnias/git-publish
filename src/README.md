# Product source — M0

The first production implementation is a .NET 10 CLI in `GitPublish/`, packageable as a tool named `git-publish`. The current commands are offline help, version and **read-only** doctor. It does not initialize, import, publish, or modify your repos.

```sh
dotnet build src/GitPublish/GitPublish.csproj
dotnet run --project src/GitPublish/GitPublish.csproj -- doctor --json
python tests/product/test_cli.py
dotnet pack src/GitPublish/GitPublish.csproj -c Release -o artifacts
```

`doctor --json` returns integer `schemaVersion: 1` alongside the existing diagnostic fields, including when prerequisites are blocked (exit code 4). Usage errors still return exit code 2 with stderr and no JSON. The schema version is independent of the CLI/package version; consumers should check it before interpreting structured output, tolerate additive compatible fields for that version, and reject unsupported versions. Breaking field or meaning changes require a schema version increment.

The Python feasibility lab is in `tests/`. For design see the [technical specification](../docs/GITPUBLISH-TECHNICAL-SPECIFICATION.md). Local doctor checks are not certification of confidentiality or publication readiness.
