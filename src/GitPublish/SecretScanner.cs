using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal static class SecretScanner
{
    private sealed record Settings(string Executable,string Sha256);
    private static string PathFor(string common)=>Path.Combine(common,"gitpublish","scanner.json");
    private static string HashFile(string path)
    {
        using var stream=File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
    }
    public static bool Configured(string common)
    {
        bool configured=File.Exists(PathFor(common));
        if(!configured&&File.Exists(PathFor(common)+".required"))throw new InitException("Required scanner configuration missing.");
        return configured;
    }
    public static async Task Configure(string common,string path)
    {
        if(!Path.IsPathFullyQualified(path)||!File.Exists(path)||(File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)
            throw new InitException("Specify an absolute trusted executable file.");
        path=Path.GetFullPath(path);
        var settings=new Settings(path,HashFile(path));
        // Probe both clean input and a deliberately synthetic credential before adopting.
        if(await Scan(settings,"ordinary example text\n")!=0||
           await Scan(settings,"AWS_ACCESS_KEY_ID=AKIAZ3XY7QWERTYUIOP2\n")!=19)
            throw new InitException("Scanner self-test failed; configure a compatible Gitleaks version.");
        string file=PathFor(common), temp=file+"."+Guid.NewGuid().ToString("N");
        try { File.WriteAllText(file+".required","Gitleaks required\n");File.WriteAllText(temp,JsonSerializer.Serialize(settings));File.Move(temp,file,true); }
        finally { if(File.Exists(temp))File.Delete(temp); }
    }
    public static async Task Validate(string common,string repo,Initialization.Entry entry)
    {
        await Initialization.ValidateBlob(repo,entry);
        if(Configured(common))await ValidateText(common,await Initialization.Blob(repo,entry.Oid));
    }
    public static async Task ValidateText(string common,string value)
    {
        if(!Configured(common))return;
        var settings=JsonSerializer.Deserialize<Settings>(File.ReadAllText(PathFor(common)))??throw new InitException("Invalid scanner settings.");
        int code=await Scan(settings,value);
        if(code==19)throw new InitException("Secret scanner rejected eligible content.",3);
        if(code!=0)throw new InitException("Secret scanner failed; operation blocked.",7);
    }
    private static async Task<int> Scan(Settings settings,string value)
    {
        if(!Path.IsPathFullyQualified(settings.Executable)||!File.Exists(settings.Executable)||
           HashFile(settings.Executable)!=settings.Sha256)
            throw new InitException("Configured scanner is missing or changed; reconfigure explicitly.");
        string scratch=Directory.CreateTempSubdirectory("gitpublish-scan-").FullName;
        try
        {
            var info=new ProcessStartInfo {
                FileName=settings.Executable,WorkingDirectory=scratch,UseShellExecute=false,
                RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
                StandardInputEncoding=new UTF8Encoding(false),CreateNoWindow=true
            };
            foreach(string k in info.Environment.Keys.Where(k=>k.StartsWith("GITLEAKS_",StringComparison.OrdinalIgnoreCase)||k.StartsWith("GIT_",StringComparison.OrdinalIgnoreCase)).ToArray())info.Environment.Remove(k);
            foreach(string arg in new[]{"stdin","--no-banner","--redact=100","--exit-code=19","--log-level=error","--ignore-gitleaks-allow"})
                info.ArgumentList.Add(arg);
            using var proc=new Process{StartInfo=info};
            try {if(!proc.Start())return 7;}
            catch(System.ComponentModel.Win32Exception){return 7;}
            using var timeout=new CancellationTokenSource(TimeSpan.FromSeconds(30));
            // Drain output without logging either stream; only the exit status is used.
            var output=proc.StandardOutput.ReadToEndAsync();var error=proc.StandardError.ReadToEndAsync();
            try
            {
                await proc.StandardInput.WriteAsync(value.AsMemory(),timeout.Token);
                proc.StandardInput.Close();
                await proc.WaitForExitAsync(timeout.Token);
                await Task.WhenAll(output,error);
                return proc.ExitCode;
            }
            catch(Exception ex) when(ex is IOException or OperationCanceledException)
            {
                try {proc.Kill(true);}catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
                return 7;
            }
        }
        finally {Directory.Delete(scratch,true);}
    }
}
