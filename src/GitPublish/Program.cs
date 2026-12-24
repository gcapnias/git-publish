using System.Diagnostics;
using System.Text;
using System.Text.Json;

return await Cli.RunAsync(args);

internal static class Cli
{
    internal const string Version = "0.1.0-alpha.2";
    private const string Help = """
        GitPublish — private origin / public upstream

        Usage: git publish [--help|--version]
               git publish doctor [--repo <directory>] [--json]

        doctor  Read-only local Git and repository diagnostics.
        init    Preview or explicitly approve a local repository pairing.
               git publish init --upstream <url> --dry-run [--repo <directory>] [--json]
               git publish init --upstream <url> --approve <plan-id> [--repo <directory>] [--json]
               git publish init --rollback [--repo <directory>] [--json]
        Synchronization and publication are not implemented yet.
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
            else if (args[i] == "--repo" && !repoSpecified && i + 1 < args.Length &&
                     !args[i + 1].StartsWith("-", StringComparison.Ordinal))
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
        catch (GitResourceLimitException ex)
        {
            result = new(false, null, false, false, false, null, ex.Message);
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
        if (inside.ExitCode != 0 || Git.WithoutFinalLf(inside.Output) != "true")
            return new(false, Git.WithoutFinalLf(version.Output), false, false, false, null, "Not a Git working repository.");

        var remotes = await Git.RunAsync(directory, "remote");
        string? branchName = await Git.ReadBranchAsync(directory);
        var names = remotes.Output.Split('\n', StringSplitOptions.RemoveEmptyEntries);
        bool origin = remotes.ExitCode == 0 && names.Contains("origin", StringComparer.Ordinal);
        bool upstream = remotes.ExitCode == 0 && names.Contains("upstream", StringComparer.Ordinal);
        bool ok = origin && !string.IsNullOrEmpty(branchName);
        return new(ok, Git.WithoutFinalLf(version.Output), true, origin, upstream, branchName,
            ok ? "Basic local prerequisites present. This does not certify publication safety or remote identity."
               : "Missing origin or checked-out branch. Review before initialization.");
    }
}

internal sealed record DoctorResult(
    bool PrerequisitesMet, string? GitVersion, bool WorkingRepository,
    bool OriginPresent, bool UpstreamPresent, string? Branch, string Message)
{
    // JSON contract version is independent of the CLI/package version.
    public int SchemaVersion => 1;
}

internal sealed class GitResourceLimitException(string message) : IOException(message) { }

internal static class Git
{
    internal sealed record Result(int ExitCode, string Output);
    // Byte limits, not decoded character limits. stderr is never retained.
    internal const int StdoutLimit = 8_000_000;
    private const int StderrLimit = 1024 * 1024;

    // Git writes LF-terminated records. Preserve all characters belonging to the data.
    internal static string WithoutFinalLf(string output) => output.EndsWith('\n') ? output[..^1] : output;

    internal static async Task<string?> ReadBranchAsync(string directory)
    {
        const string prefix = "refs/heads/";
        var result = await RunAsync(directory, "symbolic-ref", "--quiet", "HEAD");
        if (result.ExitCode != 0) return null;
        string reference = WithoutFinalLf(result.Output);
        // --short is ambiguous when a tag and branch share a name.
        if (!reference.StartsWith(prefix, StringComparison.Ordinal)) return null;
        string branch = reference[prefix.Length..];
        return branch.Length == 0 || branch.StartsWith('-') || branch.Any(char.IsControl) ? null : branch;
    }

    public static Task<Result> RunAsync(string directory, params string[] arguments)
        => RunCoreAsync(directory, null, arguments);

    // All public transport uses a fresh, owned directory outside any checkout.
    // No implicit repository, system/global configuration, credentials or redirects.
    internal static Task<Result> RunPublicAsync(string scratch, params string[] arguments)
        => RunCoreAsync(scratch, scratch, arguments);

    private static async Task<Result> RunCoreAsync(string directory, string? publicScratch, string[] arguments)
    {
        var info = new ProcessStartInfo
        {
            FileName = "git",
            WorkingDirectory = directory,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
            StandardOutputEncoding = new UTF8Encoding(false, true),
            StandardErrorEncoding = Encoding.UTF8
        };
        // Do not allow inherited repository overrides to inspect a different checkout.
        foreach (var key in info.Environment.Keys.Where(k => k.StartsWith("GIT_", StringComparison.OrdinalIgnoreCase)).ToArray())
            info.Environment.Remove(key);
        info.Environment["GIT_OPTIONAL_LOCKS"] = "0";
        info.Environment["GIT_TERMINAL_PROMPT"] = "0";
        info.ArgumentList.Add("-c");
        info.ArgumentList.Add("core.fsmonitor=false");
        info.ArgumentList.Add("-c");
        info.ArgumentList.Add("protocol.ext.allow=never");
        if (publicScratch is not null)
        {
            string home = Path.Combine(publicScratch, "transport-home");
            Directory.CreateDirectory(home);
            // Disallow config discovery even if TMPDIR was set inside the corporate worktree.
            info.Environment["GIT_CEILING_DIRECTORIES"] = Path.GetDirectoryName(publicScratch)!;
            info.Environment["GIT_CONFIG_NOSYSTEM"] = "1";
            info.Environment["GIT_CONFIG_GLOBAL"] = Path.Combine(home, ".gitconfig");
            info.Environment["HOME"] = home;
            info.Environment["USERPROFILE"] = home;
            info.Environment["XDG_CONFIG_HOME"] = home;
            foreach (var key in info.Environment.Keys.Where(k =>
                k.EndsWith("_proxy", StringComparison.OrdinalIgnoreCase) ||
                k.StartsWith("GCM_", StringComparison.OrdinalIgnoreCase) ||
                k.StartsWith("SSH_", StringComparison.OrdinalIgnoreCase) ||
                k.Equals("NETRC", StringComparison.OrdinalIgnoreCase) ||
                k.Equals("CURL_HOME", StringComparison.OrdinalIgnoreCase) ||
                k.Equals("SSLKEYLOGFILE", StringComparison.OrdinalIgnoreCase)).ToArray())
                info.Environment.Remove(key);
            foreach (string setting in new[] { "credential.helper=", "http.extraHeader=", "http.proxy=",
                "http.followRedirects=false", "http.sslVerify=true", "protocol.allow=never",
                "protocol.https.allow=always", "protocol.file.allow=always" })
            {
                info.ArgumentList.Add("-c");
                info.ArgumentList.Add(setting);
            }
            // An explicit process-level CA bundle is a trust input, not a credential.
            // Consult no corporate Git SSL options; verification remains mandatory.
            if (info.Environment.TryGetValue("SSL_CERT_FILE", out string? ca) && !string.IsNullOrEmpty(ca))
            {
                if (!Path.IsPathFullyQualified(ca) || !File.Exists(ca))
                    throw new ArgumentException("SSL_CERT_FILE must identify an absolute CA bundle path.");
                info.ArgumentList.Add("-c");
                info.ArgumentList.Add("http.sslCAInfo=" + ca);
                info.ArgumentList.Add("-c");
                info.ArgumentList.Add("http.schannelUseSSLCAInfo=true");
            }
        }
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
        // Kill immediately on deadline or either pipe reaching its limit, including
        // when the other pipe is blocked. Await both drains before disposing buffers.
        using var killOnCancel = timeout.Token.Register(() => TryKill(process));
        using var raw = new MemoryStream();
        string? exceeded = null;
        void Exceeded(string stream)
        {
            Interlocked.CompareExchange(ref exceeded, stream, null);
            timeout.Cancel();
        }

        Task stdout = DrainAsync(process.StandardOutput.BaseStream, raw, StdoutLimit,
            () => Exceeded("stdout"), timeout.Token);
        Task stderr = DrainAsync(process.StandardError.BaseStream, null, StderrLimit,
            () => Exceeded("stderr"), timeout.Token);
        // Keep stdout byte-exact and discard stderr rather than retaining diagnostic secrets.
        try
        {
            await Task.WhenAll(stdout, stderr, process.WaitForExitAsync(timeout.Token));
        }
        catch (Exception ex) when (ex is OperationCanceledException or IOException)
        {
            // Cancellation can surface as an I/O failure when the pipe is closed.
            if (!timeout.IsCancellationRequested)
            {
                timeout.Cancel();
                throw;
            }
        }
        if (exceeded is not null)
            throw new GitResourceLimitException($"Git {exceeded} output limit exceeded; operation stopped.");
        if (timeout.IsCancellationRequested)
            throw new GitResourceLimitException("Git operation time limit exceeded; operation stopped.");
        // Preserve metadata exactly, including a leading U+FEFF in a ref or remote name.
        // Never decode a truncated buffer or allow BOM autodetection.
        return new(process.ExitCode, new UTF8Encoding(false, true).GetString(raw.GetBuffer(), 0, (int)raw.Length));
    }

    private static async Task DrainAsync(Stream source, MemoryStream? output, int limit,
        Action exceeded, CancellationToken cancellationToken)
    {
        byte[] buffer = new byte[8192];
        int total = 0;
        while (true)
        {
            // Read only the remaining allowance plus a single overflow byte.
            int count = await source.ReadAsync(buffer.AsMemory(0, Math.Min(buffer.Length, limit - total + 1)),
                cancellationToken);
            if (count == 0) return;
            if (count > limit - total)
            {
                exceeded();
                return;
            }
            total += count;
            output?.Write(buffer, 0, count);
        }
    }

    private static void TryKill(Process process)
    {
        try { process.Kill(entireProcessTree: true); }
        catch (InvalidOperationException) { }
        catch (System.ComponentModel.Win32Exception) { }
    }
}
