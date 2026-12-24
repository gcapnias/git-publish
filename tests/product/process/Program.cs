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

ProcessStartInfo Child(string mode, string path)
{
    string executable = Environment.ProcessPath ?? throw new Exception("Test executable path unavailable.");
    var info = new ProcessStartInfo(executable)
    {
        UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true,
        CreateNoWindow = true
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
    foreach (var (mode, expected, limit) in new[]{
        ("--writer", "time limit", TimeSpan.FromSeconds(4)),
        ("--overflow", "stdout output limit", TimeSpan.FromSeconds(15))})
    {
        string path = Path.Combine(scratch,mode[2..]);
        try
        {
            await GitProcess.RunAsync(Child(mode,path),limit,4096,4096);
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
    Console.WriteLine("Writing subprocess deadline and overflow termination before cleanup: PASS");
}
finally
{
    if(safeToDelete) Directory.Delete(scratch,true);
}
