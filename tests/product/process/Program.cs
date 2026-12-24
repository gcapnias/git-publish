using System.Diagnostics;
using System.Reflection;

// Exercise the actual production process runner, with an intentionally short
// deadline and a disposable writer, without adding a timeout override to the CLI.
if (args.Length == 2 && args[0] == "--writer")
{
    using var file = new FileStream(args[1], FileMode.CreateNew, FileAccess.Write, FileShare.None);
    while (true)
    {
        file.WriteByte(42);
        file.Flush();
        await Task.Delay(20);
    }
}
if (args.Length == 2 && args[0] == "--overflow")
{
    using var file = new FileStream(args[1], FileMode.CreateNew, FileAccess.Write, FileShare.None);
    var stdout = Console.OpenStandardOutput();
    var bytes = new byte[8192];
    while (true)
    {
        file.WriteByte(42);
        file.Flush();
        await stdout.WriteAsync(bytes);
        await stdout.FlushAsync();
    }
}

if (args.Length == 2 && args[0] == "--echo")
{
    await Console.OpenStandardInput().CopyToAsync(Console.OpenStandardOutput());
    return;
}

ProcessStartInfo Child(string mode, string path, bool input = false)
{
    string executable = Environment.ProcessPath ?? throw new Exception("Test executable path unavailable.");
    var info = new ProcessStartInfo(executable)
    {
        UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, RedirectStandardInput = input,
        CreateNoWindow = true, StandardInputEncoding = input ? new System.Text.UTF8Encoding(false) : null
    };
    if (string.Equals(Path.GetFileNameWithoutExtension(executable),"dotnet",StringComparison.OrdinalIgnoreCase))
        info.ArgumentList.Add(Assembly.GetExecutingAssembly().Location);
    info.ArgumentList.Add(mode);
    info.ArgumentList.Add(path);
    return info;
}

var scratch = Directory.CreateTempSubdirectory("gitpublish-process-regression-").FullName;
bool safeToDelete = false;
try
{
    const string echo = "100644 blob sample\tpath\nπ\n";
    var result = await GitProcess.RunAsync(Child("--echo","unused",true),TimeSpan.FromSeconds(15),4096,4096,echo);
    if(result.ExitCode!=0||result.Output!=echo)throw new Exception("Stdin byte round trip failed.");
    var discarded = await GitProcess.RunAsync(Child("--echo","unused",true),TimeSpan.FromSeconds(15),4096,4096,echo,captureStdout:false);
    if(discarded.ExitCode!=0||discarded.Output.Length!=0)throw new Exception("Scanner output was retained.");
    foreach (var (mode, expected, limit, input) in new[]{
        ("--writer", "time limit", TimeSpan.FromSeconds(4), (string?)null),
        ("--writer", "time limit", TimeSpan.FromSeconds(4), new string('x', 1024*1024)),
        ("--overflow", "stdout output limit", TimeSpan.FromSeconds(15), (string?)null)})
    {
        string path = Path.Combine(scratch,mode[2..]);
        try
        {
            await GitProcess.RunAsync(Child(mode,path,input is not null),limit,4096,4096,input);
            throw new Exception("Writing process unexpectedly completed.");
        }
        catch (GitResourceLimitException ex) when (ex.Message.Contains(expected,StringComparison.Ordinal)) { }
        // Opening exclusively and observing a stable size verify the actual writer
        // has stopped before deletion. A missing file also fails (no false success).
        long size;
        using (var file = new FileStream(path,FileMode.Open,FileAccess.ReadWrite,FileShare.None))
        {
            size=file.Length;
            if(size==0) throw new Exception("Writer did not run.");
        }
        await Task.Delay(100);
        if(new FileInfo(path).Length!=size) throw new Exception("Writer still running after resource failure.");
        File.Delete(path);
    }
    safeToDelete=true;
    Console.WriteLine("Stdin round trip, redacted output, subprocess deadline and overflow termination before cleanup: PASS");
}
finally
{
    if(safeToDelete) Directory.Delete(scratch,true);
}
