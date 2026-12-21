# Product source — M1

The .NET 10 CLI in `GitPublish/` is packageable as a tool named `git-publish`. Current commands: offline help/version, read-only doctor, initialization preview, explicitly approved local repository pairing, and guarded rollback. No publication.

```sh
dotnet build src/GitPublish/GitPublish.csproj
dotnet run --project src/GitPublish/GitPublish.csproj -- doctor --json
python tests/product/test_cli.py
python tests/product/test_init.py
dotnet pack src/GitPublish/GitPublish.csproj -c Release -o artifacts
```

See the [technical specification](../docs/GITPUBLISH-TECHNICAL-SPECIFICATION.md) and [M1 scope](../docs/GITPUBLISH-M1-RESULTS.md). Test only with disposable repositories.
