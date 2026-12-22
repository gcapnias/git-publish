using System.Diagnostics;
using System.Text;
using System.Text.Json;

return await Cli.RunAsync(args);

internal static class Cli
{
    internal const string Version = "0.1.0-alpha.8";
    private const string Help = """
        GitPublish — private origin / public upstream

        Usage: git publish [--help|--version]
               git publish doctor [--repo <directory>] [--json]

        doctor  Read-only local Git and repository diagnostics.
        init    Preview or explicitly approve a local repository pairing.
               git publish init --upstream <url> --dry-run [--repo <directory>] [--json]
               git publish init --upstream <url> --approve <plan-id> [--repo <directory>] [--json]
               git publish init --rollback [--repo <directory>] [--json]
        hooks   Install or uninstall managed commit/push hooks.
               git publish hooks install [--chain] | uninstall [--repo <directory>]
        verify  Check new corporate commits; --repair marks missing private notes.
               git publish verify [--repair] [--repo <directory>] [--json]
        notes   Fetch private notes or fast-forward the local note ref.
               git publish notes fetch|merge [--repo <directory>]
        scanner Configure a trusted local Gitleaks executable.
               git publish scanner configure --executable <absolute-path>
        status  Inspect local synchronization checkpoint.
        import  Preview/approve reviewed upstream integration.
        release Preview/approve local canonical release preparation.
               git publish import|release --dry-run | --approve <plan-id> [--message TEXT]
        diff    Alias for release preview.
        push    Preview/approve publication of a prepared release.
               git publish push --dry-run | --approve <plan-id> [--backup <private-directory>]
        recover Inspect or resume an interrupted publication.
               git publish recover [--resume | --abandon] [--backup <private-directory>] [--json]
        skill   Inspect or manage the bundled user-level coding-agent skill.
               git publish skill list | show [--json]
               git publish skill status [--agent codex|claude] [--home PATH] [--json]
               git publish skill install|upgrade|uninstall --agent codex|claude [--home PATH] [--json]
        """;

    public static async Task<int> RunAsync(string[] args)
    {
        if (args.Length == 0 || args.SequenceEqual(new[] { "--help" }) ||
            args.SequenceEqual(new[] { "-h" }))
        {
            Console.WriteLine(Help);
            return 0;
        }
        if (args.SequenceEqual(new[] { "--version" }))
        {
            Console.WriteLine(Version);
            return 0;
        }
        if (args[0] == "skill") return AgentSkill.Run(args);
        if (args[0] is "verify" or "hooks" or "hook" or "notes" or "scanner") return await CommitSafety.RunAsync(args);
        if(args[0] is "status" or "import" or "release" or "diff")return await Synchronization.RunAsync(args);
        if (args[0] is "push" or "recover") return await Publication.RunAsync(args);
        if (args[0] == "init") return await Initialization.RunAsync(args[1..]);
        if (args[0] != "doctor")
        {
            Console.Error.WriteLine("Unknown or not-yet-implemented command. Use --help.");
            return 2;
        }
        if (args.Length == 2 && args[1] == "--help")
        {
            Console.WriteLine(Help);
            return 0;
        }

        string directory = Environment.CurrentDirectory;
        bool json = false, repoSpecified = false;
        for (int i = 1; i < args.Length; i++)
        {
            if (args[i] == "--json" && !json) json = true;
            else if (args[i] == "--repo" && !repoSpecified && i + 1 < args.Length)
            {
                directory = args[++i];
                repoSpecified = true;
            }
            else
            {
                Console.Error.WriteLine("Invalid doctor arguments. Use --help.");
                return 2;
            }
        }

        DoctorResult result;
        try
        {
            result = await InspectAsync(Path.GetFullPath(directory));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
        {
            result = new(false, null, false, false, false, null, "Invalid or inaccessible directory.");
        }

        if (json)
        {
            Console.WriteLine(JsonSerializer.Serialize(result, new JsonSerializerOptions
            {
                PropertyNamingPolicy = JsonNamingPolicy.CamelCase
            }));
        }
        else
        {
            Console.WriteLine($"Git: {result.GitVersion ?? "unavailable"}");
            Console.WriteLine($"Working repository: {result.WorkingRepository}");
            Console.WriteLine($"Private origin present: {result.OriginPresent}");
            Console.WriteLine($"Public upstream present: {result.UpstreamPresent}");
            Console.WriteLine($"Branch: {result.Branch ?? "(none/detached)"}");
            Console.WriteLine(result.Message);
        }
        return result.PrerequisitesMet ? 0 : 4;
    }

    private static async Task<DoctorResult> InspectAsync(string directory)
    {
        if (!Directory.Exists(directory))
            return new(false, null, false, false, false, null, "Directory does not exist.");

        var version = await Git.RunAsync(directory, "--version");
        if (version.ExitCode != 0)
            return new(false, null, false, false, false, null, "Git executable is unavailable or failed.");

        var inside = await Git.RunAsync(directory, "rev-parse", "--is-inside-work-tree");
        if (inside.ExitCode != 0 || inside.Output.Trim() != "true")
            return new(false, version.Output.Trim(), false, false, false, null, "Not a Git working repository.");

        var remotes = await Git.RunAsync(directory, "remote");
        var branch = await Git.RunAsync(directory, "symbolic-ref", "--quiet", "--short", "HEAD");
        var names = remotes.Output.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        bool origin = remotes.ExitCode == 0 && names.Contains("origin", StringComparer.Ordinal);
        bool upstream = remotes.ExitCode == 0 && names.Contains("upstream", StringComparer.Ordinal);
        string? branchName = branch.ExitCode == 0 ? branch.Output.Trim() : null;
        bool ok = origin && !string.IsNullOrEmpty(branchName);
        return new(ok, version.Output.Trim(), true, origin, upstream, branchName,
            ok ? "Basic local prerequisites present. This does not certify publication safety or remote identity."
               : "Missing origin or checked-out branch. Review before initialization.");
    }
}

internal sealed record DoctorResult(
    bool PrerequisitesMet, string? GitVersion, bool WorkingRepository,
    bool OriginPresent, bool UpstreamPresent, string? Branch, string Message);

internal static class Git
{
    internal sealed record Result(int ExitCode, string Output);

    public static Task<Result> RunAsync(string directory, params string[] arguments) => Execute(directory, false, arguments, null, null, null);
    public static Task<Result> RunIndexAsync(string directory, params string[] arguments) => Execute(directory, true, arguments, null, null, null);
    public static Task<Result> RunInputAsync(string directory, string input, params string[] arguments) => Execute(directory, false, arguments, input, null, null);
    public static Task<Result> RunIsolatedAsync(string directory, string objects, string alternate, params string[] arguments) => Execute(directory, false, arguments, null, objects, alternate);
    private static async Task<Result> Execute(string directory, bool hookIndex, string[] arguments, string? input, string? objects, string? alternate)
    {
        var info = new ProcessStartInfo
        {
            FileName = "git",
            WorkingDirectory = directory,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardInput = input is not null,
            StandardInputEncoding = input is not null ? new UTF8Encoding(false) : null,
            RedirectStandardError = true,
            CreateNoWindow = true,
            StandardOutputEncoding = new UTF8Encoding(false, true),
            StandardErrorEncoding = Encoding.UTF8
        };
        // Do not allow inherited repository overrides to inspect a different checkout.
        foreach (var key in info.Environment.Keys.Where(k => k.StartsWith("GIT_", StringComparison.OrdinalIgnoreCase)).ToArray())
            info.Environment.Remove(key);
        if (hookIndex && Environment.GetEnvironmentVariable("GIT_INDEX_FILE") is string index)
            info.Environment["GIT_INDEX_FILE"] = index;
        if(objects is not null)
        {
            info.Environment["GIT_OBJECT_DIRECTORY"]=objects;
            info.Environment["GIT_ALTERNATE_OBJECT_DIRECTORIES"]=alternate!;
        }
        info.Environment["GIT_NO_REPLACE_OBJECTS"] = "1";
        info.Environment["GIT_OPTIONAL_LOCKS"] = "0";
        info.Environment["GIT_TERMINAL_PROMPT"] = "0";
        info.ArgumentList.Add("-c");
        info.ArgumentList.Add("core.fsmonitor=false");
        info.ArgumentList.Add("-c");
        info.ArgumentList.Add("protocol.ext.allow=never");
        foreach (string argument in arguments)
            info.ArgumentList.Add(argument);

        using var process = new Process { StartInfo = info };
        try
        {
            if (!process.Start()) return new(1, "");
        }
        catch (System.ComponentModel.Win32Exception)
        {
            return new(1, "");
        }
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(90));
        Task<string> stdout = process.StandardOutput.ReadToEndAsync();
        Task<string> stderr = process.StandardError.ReadToEndAsync();
        try
        {
            if(input is not null)
            {
                await process.StandardInput.WriteAsync(input.AsMemory(),timeout.Token);
                process.StandardInput.Close();
            }
            await process.WaitForExitAsync(timeout.Token);
            await stderr; // Drain, but do not echo raw Git messages that may contain credentials.
            return new(process.ExitCode, await stdout);
        }
        catch (OperationCanceledException)
        {
            try { process.Kill(entireProcessTree: true); }
            catch (InvalidOperationException) { }
            catch (System.ComponentModel.Win32Exception) { }
            return new(1, "");
        }
    }
}
