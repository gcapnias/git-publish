# Product source — M0

The first production implementation is a .NET 10 CLI in `GitPublish/`, packageable as a tool named `git-publish`. The current commands are offline help, version and **read-only** doctor. It does not initialize, import, publish, or modify your repos.

```sh
dotnet build src/GitPublish/GitPublish.csproj
dotnet run --project src/GitPublish/GitPublish.csproj -- doctor --json
python tests/product/test_cli.py
dotnet pack src/GitPublish/GitPublish.csproj -c Release -o artifacts
```

The Python feasibility lab is in `tests/`. For design see the [technical specification](../docs/GITPUBLISH-TECHNICAL-SPECIFICATION.md). Local doctor checks are not certification of confidentiality or publication readiness.
