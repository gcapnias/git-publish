internal static class RecoveryCopy
{
    private static bool Same(string a,string b)=>string.Equals(a,b,OperatingSystem.IsWindows()?StringComparison.OrdinalIgnoreCase:StringComparison.Ordinal);
    private static bool Below(string parent,string child)
    {
        string relative=Path.GetRelativePath(parent,child);
        return relative=="."||!Path.IsPathRooted(relative)&&relative!=".."&&!relative.StartsWith(".."+Path.DirectorySeparatorChar,StringComparison.Ordinal);
    }
    private static void EnsureRegular(string path)
    {
        if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)
            throw new InitException("Recovery copy refuses links or reparse points.",6);
    }
    private static void CopyDirectory(string source,string target,string common)
    {
        EnsureRegular(source);
        Directory.CreateDirectory(target);
        foreach(string file in Directory.EnumerateFiles(source))
        {
            EnsureRegular(file);
            string relative=Path.GetRelativePath(common,file).Replace('\\','/');
            // These cooperative lock files are not part of repository state.
            if(relative is "gitpublish/sync.lock" or "gitpublish/hooks.lock" or "gitpublish/publication.json")continue;
            if(file.EndsWith(".lock",StringComparison.OrdinalIgnoreCase)||relative.EndsWith("/objects/info/alternates",StringComparison.Ordinal)||
                relative is "objects/info/alternates" or "objects/info/http-alternates"||
                relative.EndsWith("/objects/info/http-alternates",StringComparison.Ordinal))
                throw new InitException("Recovery copy refuses active Git locks or alternate object stores.",6);
            string output=Path.Combine(target,Path.GetFileName(file));
            File.Copy(file,output,false);
            if(!OperatingSystem.IsWindows())File.SetUnixFileMode(output,File.GetUnixFileMode(file));
        }
        foreach(string dir in Directory.EnumerateDirectories(source))
            CopyDirectory(dir,Path.Combine(target,Path.GetFileName(dir)),common);
    }
    internal static async Task Create(CommitSafety.Context c,string path,Action<string> publishJournal)
    {
        string target=Path.GetFullPath(path);
        if(!Path.IsPathFullyQualified(path)||!Same(c.GitDir,c.Common)||!Same(c.Common,Path.Combine(c.Root,".git"))||
            Directory.Exists(Path.Combine(c.Common,"worktrees"))||Below(c.Root,target)||Below(target,c.Root)||
            File.Exists(target)||Directory.Exists(target))
            throw new InitException("Backup requires a new absolute directory outside a standalone corporate checkout.",6);
        for(DirectoryInfo? d=new(Path.GetDirectoryName(target)!);d is not null;d=d.Parent)
        {
            if(!d.Exists)throw new InitException("Backup parent directory must already exist.",6);
            EnsureRegular(d.FullName);
            // Do not create a private recovery directory inside another checkout or bare repository.
            string gitMarker=Path.Combine(d.FullName,".git");
            if(File.Exists(gitMarker)||Directory.Exists(gitMarker)||
                File.Exists(Path.Combine(d.FullName,"HEAD"))&&Directory.Exists(Path.Combine(d.FullName,"objects"))&&Directory.Exists(Path.Combine(d.FullName,"refs")))
                throw new InitException("Recovery destination must not be within any Git repository.",6);
        }
        var custom=await Git.RunAsync(c.Root,"config","--get-regexp","^(core\\.worktree|extensions\\.worktreeconfig)$");
        if(custom.ExitCode!=1)throw new InitException("Recovery copy does not support custom worktree configuration.",6);
        await Synchronization.Clean(c);
        if(OperatingSystem.IsWindows())Directory.CreateDirectory(target);
        else Directory.CreateDirectory(target,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute);
        // Keep incomplete copies for inspection; never overwrite or delete caller-owned destinations.
        CopyDirectory(c.Common,Path.Combine(target,".git"),c.Common);
        string index=Path.Combine(target,".git","index");
        if(File.Exists(index))File.Delete(index);
        // Materialize only tracked committed content in the new directory, without user hooks or filters.
        await Initialization.Require(target,"-c","filter.lfs.process=","-c","filter.lfs.clean=","-c","filter.lfs.smudge=","-c","filter.lfs.required=false",
            "read-tree","--reset","-u","HEAD");
        var restored=await CommitSafety.Open(target,true);
        await Synchronization.Clean(restored);
        if(restored.Head!=c.Head)
            throw new InitException("Recovery copy failed to preserve approved state.",6);
        publishJournal(Path.Combine(restored.Common,"gitpublish","publication.json"));
    }
}
