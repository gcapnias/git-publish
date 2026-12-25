using System.Diagnostics;
using System.Text;

internal sealed class GitResourceLimitException(string message) : IOException(message) { }
internal sealed class GitTerminationException(string message) : IOException(message) { }

internal static class GitProcess
{
    // This runner is also exercised directly by the process regression executable,
    // with an owned writing subprocess and a short deadline (not a product option).
    internal static async Task<(int ExitCode, string Output)> RunAsync(ProcessStartInfo info,
        TimeSpan operationLimit, int stdoutLimit, int stderrLimit, string? input = null, bool captureStdout = true)
    {
        using var process = new Process { StartInfo = info };
        try
        {
            if (!process.Start()) return (1, "");
        }
        catch (System.ComponentModel.Win32Exception) { return (1, ""); }

        using var raw = new MemoryStream();
        using var pipeCancellation = new CancellationTokenSource();
        using var deadlineCancellation = new CancellationTokenSource();
        var stop = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        Task stdout = DrainAsync(process.StandardOutput.BaseStream, captureStdout ? raw : null, stdoutLimit, "stdout", stop, pipeCancellation.Token);
        Task stderr = DrainAsync(process.StandardError.BaseStream, null, stderrLimit, "stderr", stop, pipeCancellation.Token);
        // Keep the real exit wait independent of the operation deadline.
        Task exited = process.WaitForExitAsync();
        Task stdin = input is null ? Task.CompletedTask :
            WriteInputAsync(process.StandardInput.BaseStream, input, stop, pipeCancellation.Token);
        Task completed = Task.WhenAll(stdout, stderr, exited, stdin);
        Task deadline = Task.Delay(operationLimit, deadlineCancellation.Token);
        await Task.WhenAny(completed, stop.Task, deadline);
        deadlineCancellation.Cancel();

        if (completed.IsCompleted && !stop.Task.IsCompleted && !deadline.IsCompletedSuccessfully)
        {
            await completed;
            return (process.ExitCode, new UTF8Encoding(false, true).GetString(raw.GetBuffer(), 0, (int)raw.Length));
        }

        // Stop retaining bytes immediately, but keep draining to observe pipe closure.
        stop.TrySetResult("Git operation time limit exceeded; operation stopped.");
        string reason = await stop.Task;
        bool killSucceeded = TryKill(process);
        bool closed = false;
        try
        {
            // Neither the operation deadline nor output overflow cancels this wait.
            // Descendants inheriting the pipes must close them before cleanup.
            await completed.WaitAsync(TimeSpan.FromSeconds(10));
            closed = true;
        }
        catch (TimeoutException) { }
        catch (Exception ex) when (ex is IOException or OperationCanceledException)
        {
            // Pipe I/O errors during termination can be normal on Windows. The
            // combined task is complete only after both drains and the exit wait.
            closed = completed.IsCompleted;
        }
        if (!killSucceeded || !closed || !exited.IsCompletedSuccessfully)
        {
            pipeCancellation.Cancel();
            // The caller must retain owned scratch/staging directories for manual
            // cleanup rather than deleting files a subprocess might still access.
            throw new GitTerminationException(reason + " Git termination could not be confirmed; retain and review any temporary or staged data.");
        }
        if (reason.StartsWith("Git pipe", StringComparison.Ordinal))
            throw new IOException(reason);
        throw new GitResourceLimitException(reason);
    }

    private static async Task WriteInputAsync(Stream destination, string input,
        TaskCompletionSource<string> stop, CancellationToken cancellationToken)
    {
        try
        {
            await destination.WriteAsync(new UTF8Encoding(false, true).GetBytes(input).AsMemory(), cancellationToken);
        }
        catch (IOException)
        {
            stop.TrySetResult("Git pipe access failed; operation stopped.");
            throw;
        }
        finally { destination.Close(); }
    }

    private static async Task DrainAsync(Stream source, MemoryStream? output, int limit, string channel,
        TaskCompletionSource<string> stop, CancellationToken cancellationToken)
    {
        byte[] buffer = new byte[8192];
        int total = 0;
        try
        {
            while (true)
            {
                bool discarding = stop.Task.IsCompleted;
                int length = discarding ? buffer.Length : Math.Min(buffer.Length, limit - total + 1);
                int count = await source.ReadAsync(buffer.AsMemory(0, length), cancellationToken);
                if (count == 0) return;
                if (stop.Task.IsCompleted) continue;
                if (count > limit - total)
                {
                    stop.TrySetResult($"Git {channel} output limit exceeded; operation stopped.");
                    continue;
                }
                total += count;
                output?.Write(buffer, 0, count);
            }
        }
        catch (IOException)
        {
            stop.TrySetResult("Git pipe access failed; operation stopped.");
            throw;
        }
    }

    private static bool TryKill(Process process)
    {
        try
        {
            if (!process.HasExited) process.Kill(entireProcessTree: true);
            return true;
        }
        catch (InvalidOperationException) { return process.HasExited; }
        catch (System.ComponentModel.Win32Exception) { return false; }
        catch (AggregateException) { return false; }
        catch (NotSupportedException) { return false; }
    }
}
