using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

internal static class AgentSkill
{
    private const string Name = "gitpublish";
    private const string Marker = "<!-- gitpublish-managed: version=";
    private static readonly UTF8Encoding Utf8 = new(false,true);
    private static readonly string[] Agents = ["codex","claude"];
    private static readonly Regex Footer=new(@"\n<!-- gitpublish-managed: version=([0-9]+\.[0-9]+\.[0-9]+(?:-alpha\.[0-9]+)?) sha256=([a-f0-9]{64}) -->\n\z",RegexOptions.CultureInvariant);
    private sealed record Installed(string Agent,string Path,string State,string? InstalledVersion,string BundledVersion);
    private static string Digest(string value)=>Convert.ToHexString(SHA256.HashData(Utf8.GetBytes(value))).ToLowerInvariant();
    private static string Content()
    {
        using Stream stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("GitPublish.Skill.gitpublish.md")
            ??throw new InitException("Bundled GitPublish skill is missing.",7);
        using var reader=new StreamReader(stream,Utf8,false);
        string body=reader.ReadToEnd().Replace("\r\n","\n").TrimEnd('\n');
        return body+"\n"+Marker+Cli.Version+" sha256="+Digest(body)+" -->\n";
    }
    private static string PathFor(string home,string agent)=>Path.Combine(home,agent=="codex"?".agents":".claude","skills",Name);
    private static FileAttributes? Attributes(string path)
    {
        try{return File.GetAttributes(path);}
        catch(FileNotFoundException){return null;}
        catch(DirectoryNotFoundException){return null;}
    }
    private static void SafePath(string home,string target)
    {
        if(!Directory.Exists(home))throw new InitException("Profile directory must already exist.");
        for(DirectoryInfo? d=new(target);d is not null;d=d.Parent)
        {
            var a=Attributes(d.FullName);
            if(a is not null&&((a.Value&FileAttributes.ReparsePoint)!=0||(a.Value&FileAttributes.Directory)==0))
                throw new InitException("Skill destination contains a link, reparse point or non-directory.");
            if(a is null&&new DirectoryInfo(d.FullName).LinkTarget is not null)
                throw new InitException("Skill destination contains a dangling link.");
            string marker=Path.Combine(d.FullName,".git");
            if(Attributes(marker) is not null||
                File.Exists(Path.Combine(d.FullName,"HEAD"))&&Directory.Exists(Path.Combine(d.FullName,"objects"))&&Directory.Exists(Path.Combine(d.FullName,"refs")))
                throw new InitException("Skill installation must be outside every Git repository.");
        }
    }
    private static int CompareVersion(string left,string right)
    {
        static (Version Base,int Alpha) Parse(string v)
        {
            var parts=v.Split("-alpha.",StringSplitOptions.None);
            if(parts.Length>2||!Version.TryParse(parts[0],out var b)||b.Build<0||b.Revision>=0)
                throw new InitException("Unsupported managed skill version.");
            int alpha=int.MaxValue;
            if(parts.Length==2&&(!int.TryParse(parts[1],out alpha)||alpha<0||alpha==int.MaxValue))
                throw new InitException("Unsupported managed skill version.");
            return (b,alpha);
        }
        var a=Parse(left);var b=Parse(right);
        int c=a.Base.CompareTo(b.Base);return c==0?a.Alpha.CompareTo(b.Alpha):c;
    }
    private static (Installed Info,string? Text) Inspect(string home,string agent,string bundled)
    {
        string directory=PathFor(home,agent),file=Path.Combine(directory,"SKILL.md");
        SafePath(home,directory);
        Installed Info(string state,string? version=null)=>new(agent,file,state,version,Cli.Version);
        if(!Directory.Exists(directory))return (Info("missing"),null);
        var entries=Directory.EnumerateFileSystemEntries(directory).Take(2).ToArray();
        if(entries.Length==0)return (Info("missing"),null);
        var attr=Attributes(file);
        if(entries.Length!=1||attr is null||(attr.Value&(FileAttributes.Directory|FileAttributes.ReparsePoint))!=0)
            return (Info("conflict"),null);
        // The managed skill is a nonempty bounded regular text file. Avoid opening
        // an empty/special or oversized candidate, and do not read unbounded bytes
        // if a noncooperative writer changes its length after the first check.
        const int maxBytes=1024*1024;
        long length=new FileInfo(file).Length;
        if(length<=0||length>maxBytes)return (Info("unmanaged"),null);
        string text;
        try
        {
            using var input=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.Read);
            length=input.Length;
            if(length<=0||length>maxBytes)return (Info("unmanaged"),null);
            byte[] data=new byte[(int)length];
            input.ReadExactly(data);
            if(input.ReadByte()!=-1)return (Info("modified"),null);
            text=Utf8.GetString(data);
        }
        catch(DecoderFallbackException){return (Info("unmanaged"),null);}
        if(text==bundled)return (Info("installed",Cli.Version),text);
        var footer=Footer.Match(text);
        if(!footer.Success)return (Info(text.Contains(Marker,StringComparison.Ordinal)?"modified":"unmanaged"),null);
        string version=footer.Groups[1].Value;
        if(Digest(text[..footer.Index])!=footer.Groups[2].Value)return (Info("modified",version),null);
        int cmp;
        try{cmp=CompareVersion(version,Cli.Version);}
        catch(InitException){return (Info("unmanaged",version),null);}
        return (Info(cmp<0?"upgrade-available":cmp>0?"newer":"modified",version),text);
    }
    private static void Print(object value,bool json)
    {
        var options=new JsonSerializerOptions{PropertyNamingPolicy=JsonNamingPolicy.CamelCase,WriteIndented=!json};
        var output=JsonSerializer.SerializeToNode(value,options)!.AsObject();
        output["schemaVersion"]=1;
        Console.WriteLine(output.ToJsonString(options));
    }
    private static void Mutate(string action,string home,string agent,string bundled,bool json)
    {
        string dir=PathFor(home,agent),parent=Path.GetDirectoryName(dir)!,file=Path.Combine(dir,"SKILL.md");
        var first=Inspect(home,agent,bundled);
        if(action=="uninstall"&&first.Info.State=="missing")
        {Print(new{ok=true,changed=false,skill=first.Info},json);return;}
        if(action!="uninstall"&&first.Info.State=="installed")
        {Print(new{ok=true,changed=false,skill=first.Info},json);return;}
        string state=first.Info.State;
        if(action=="install"&&state!="missing"||action=="upgrade"&&state!="upgrade-available"||
            action=="uninstall"&&state is not ("installed" or "upgrade-available"))
            throw new InitException("Skill is not eligible for this operation. Inspect status; preserve existing or modified files.");
        Directory.CreateDirectory(parent);
        SafePath(home,dir);
        string lockPath=Path.Combine(parent,".gitpublish-install.lock");
        var a=Attributes(lockPath);
        if(a is not null&&(a.Value&(FileAttributes.ReparsePoint|FileAttributes.Directory))!=0||
           a is null&&new FileInfo(lockPath).LinkTarget is not null)
            throw new InitException("Skill installation lock is not a regular file.");
        using var guard=new FileStream(lockPath,FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None);
        var current=Inspect(home,agent,bundled);
        if(current!=first)throw new InitException("Skill changed during operation; review before retrying.");
        if(action=="uninstall")
        {
            File.Delete(file);Directory.Delete(dir,false);
            Print(new{ok=true,changed=true,skill=Inspect(home,agent,bundled).Info},json);return;
        }
        Directory.CreateDirectory(dir);
        string temp=Path.Combine(parent,".gitpublish-"+Guid.NewGuid().ToString("N")+".tmp");
        try
        {
            using(var output=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None))
            {
                if(!OperatingSystem.IsWindows())File.SetUnixFileMode(temp,UnixFileMode.UserRead|UnixFileMode.UserWrite);
                output.Write(Utf8.GetBytes(bundled));output.Flush(true);
            }
            if(Inspect(home,agent,bundled)!=first)throw new InitException("Skill changed during operation; review before retrying.");
            File.Move(temp,file,action=="upgrade");
        }
        finally{if(File.Exists(temp))File.Delete(temp);}
        Print(new{ok=true,changed=true,skill=Inspect(home,agent,bundled).Info},json);
    }
    internal static int Run(string[] args)
    {
        bool json=args.Contains("--json");
        try
        {
            if(args.Length<2)throw new InitException("Use skill list, show, status, install, upgrade, or uninstall.",2);
            string action=args[1];string? agent=null,home=null;bool jsonSeen=false;
            for(int i=2;i<args.Length;i++)
                switch(args[i])
                {
                    case "--json" when !jsonSeen:jsonSeen=true;break;
                    case "--agent" when agent is null&&i+1<args.Length&&!args[i+1].StartsWith('-'):agent=args[++i];break;
                    case "--home" when home is null&&i+1<args.Length&&!args[i+1].StartsWith('-'):home=args[++i];break;
                    default:throw new InitException("Invalid skill arguments.",2);
                }
            if(agent is not null&&!Agents.Contains(agent,StringComparer.Ordinal))throw new InitException("Choose codex or claude.",2);
            string bundled=Content();
            if(action is "list" or "show")
            {
                if(agent is not null||home is not null)throw new InitException("List/show do not need a profile or agent.",2);
                if(action=="list")Print(new{ok=true,name=Name,version=Cli.Version,agents=Agents},json);
                else if(json)Print(new{ok=true,name=Name,version=Cli.Version,content=bundled},true);
                else Console.Write(bundled);
                return 0;
            }
            if(action is not ("status" or "install" or "upgrade" or "uninstall"))throw new InitException("Unknown skill action.",2);
            home??=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            if(!Path.IsPathFullyQualified(home))throw new InitException("Specify an absolute profile directory.",2);
            home=Path.TrimEndingDirectorySeparator(Path.GetFullPath(home));
            if(action=="status")
            {
                string[] selected=agent is null?Agents:[agent];
                Print(new{ok=true,skills=selected.Select(a=>Inspect(home,a,bundled).Info).ToArray()},json);
            }
            else
            {
                if(agent is null)throw new InitException("Specify --agent codex or --agent claude.",2);
                Mutate(action,home,agent,bundled,json);
            }
            return 0;
        }
        catch(InitException ex){if(ex.ExitCode==2)Console.Error.WriteLine("GitPublish: "+ex.Message);else Print(new{ok=false,error=ex.Message},json);return ex.ExitCode;}
        catch(Exception ex) when(ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
        {Print(new{ok=false,error="Skill operation stopped; existing files were not intentionally overwritten. Inspect status."},json);return 4;}
    }
}
