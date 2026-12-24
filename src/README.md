# Product source — M1

The .NET 10 CLI in `GitPublish/` is packageable as a tool named `git-publish`. Current commands: offline help/version, read-only doctor, initialization preview, explicitly approved local repository pairing, and guarded rollback. No publication.

```sh
dotnet build src/GitPublish/GitPublish.csproj
dotnet run --project src/GitPublish/GitPublish.csproj -- doctor --json
python tests/product/test_cli.py
python tests/product/test_init.py
dotnet pack src/GitPublish/GitPublish.csproj -c Release -o artifacts
```

`doctor --json` returns integer `schemaVersion: 1` alongside the existing diagnostic fields, including when prerequisites are blocked (exit code 4). Usage errors still return exit code 2 with stderr and no JSON. The schema version is independent of the CLI/package version; consumers should check it before interpreting structured output, tolerate additive compatible fields for that version, and reject unsupported versions. Breaking field or meaning changes require a schema version increment.

`init --json` also emits integer `schemaVersion: 1` for preview, applied, rollback and structured error results. Invalid arguments exit 2 with stderr and no JSON, including missing option values. Use explicit relative paths such as `./--corporate` for option-like directory names. Local doctor and init checks are not certification of confidentiality or publication readiness. The Python feasibility lab is in `tests/`.

See the [technical specification](../docs/GITPUBLISH-TECHNICAL-SPECIFICATION.md) and [M1 scope](../docs/GITPUBLISH-M1-RESULTS.md). Test only with disposable repositories.
