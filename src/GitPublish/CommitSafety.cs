using System.Text;
using System.Text.Json;

internal static class CommitSafety
{
    private const string NotesRef = "refs/notes/gitpublish";
    private const string NoteText = "Private\n";
    private static readonly string[] HookNames = ["pre-commit", "post-commit", "pre-push", "post-rewrite"];
    private static string Script(string name) => "#!/bin/sh\n# GitPublish managed hook v1\nexec git publish hook " + name + " \"$@\"\n";
    private sealed record Context(string Root, string GitDir, Initialization.State State, string Head, PublicationPolicy Policy, string Origin);
    private sealed record Finding(string Commit, string Classification, string? Error);
    private sealed record Report(bool Ok, bool PublicationReady, string Baseline, string Head, int Repaired, List<Finding> Commits);
    public static bool HasManagedHooks(string gitDir) => HookNames.Any(n =>
        File.Exists(Path.Combine(gitDir,"hooks",n)) && File.ReadAllText(Path.Combine(gitDir,"hooks",n)).Contains("# GitPublish managed hook"));
    private static void Print(object value, bool json)
    {
        var options=new JsonSerializerOptions {PropertyNamingPolicy=JsonNamingPolicy.CamelCase,WriteIndented=!json};
        var output=JsonSerializer.SerializeToNode(value,options)!.AsObject();
        output["schemaVersion"]=1;
        Console.WriteLine(output.ToJsonString(options));
    }
    private static bool Oid(string? value) => value is not null && (value.Length is 40 or 64) && value.All(c => c is >= '0' and <= '9' or >= 'a' and <= 'f');
    private static string[] Lines(string s) => s.Split('\n',StringSplitOptions.RemoveEmptyEntries);

    public static async Task<int> RunAsync(string[] args)
    {
        bool json=args.Contains("--json");
        try
        {
            string cmd=args[0], directory=Environment.CurrentDirectory;
            if(cmd=="hook")
            {
                if(args.Length<2||!HookNames.Contains(args[1])) throw new InitException("Unknown hook.",2);
                var ctx=await Open(directory);
                return await Hook(ctx,args[1],args[2..]);
            }
            string? action=cmd is "hooks" or "notes" ? args.ElementAtOrDefault(1) : null;
            bool repair=false, repo=false, jsonSeen=false;
            for(int i=action is null?1:2;i<args.Length;i++)
                switch(args[i])
                {
                    case "--repo" when !repo && i+1<args.Length && !args[i+1].StartsWith("-",StringComparison.Ordinal): directory=args[++i];repo=true;break;
                    case "--json" when !jsonSeen:jsonSeen=true;break;
                    case "--repair" when cmd=="verify" && !repair:repair=true;break;
                    default:throw new InitException("Invalid commit safety arguments.",2);
                }
            if(cmd=="hooks" && action is not ("install" or "uninstall") ||
                cmd=="notes" && action is not ("fetch" or "merge")) throw new InitException("Unknown action.",2);
            // Uninstallation must remain possible if policy or HEAD is damaged.
            if(cmd=="hooks" && action=="uninstall")
            {
                var (_,gitDir)=await Locate(directory);
                ManageHooks(gitDir,false);
                Print(new {ok=true, installed=false},json);
                return 0;
            }
            var context=await Open(directory);
            if(cmd=="hooks")
            {
                if(!(await Verify(context,false)).Ok)throw new InitException("Verify or repair existing commits before installing hooks.");
                ManageHooks(context.GitDir,true);Print(new {ok=true,installed=true},json);return 0;
            }
            if(cmd=="notes")
            {
                await Notes(context,action!);Print(new {ok=true,action},json);return 0;
            }
            var report=await Verify(context,repair);
            Print(report,json);return report.Ok?0:4;
        }
        catch(InitException ex) { if(args[0]=="hook"||ex.ExitCode==2) Console.Error.WriteLine("GitPublish: "+ex.Message);else Print(new {ok=false,publicationReady=false,error=ex.Message},json);return ex.ExitCode; }
        catch(Exception ex) when(ex is GitResourceLimitException or GitTerminationException)
        { if(args[0]=="hook") Console.Error.WriteLine("GitPublish: "+ex.Message);else Print(new {ok=false,publicationReady=false,error=ex.Message},json);return 4; }
        catch(Exception ex) when(ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException or JsonException)
        { if(args[0]=="hook") Console.Error.WriteLine("GitPublish: invalid or inaccessible local data.");else Print(new {ok=false,publicationReady=false,error="Invalid or inaccessible local data."},json);return 4; }
    }

    private static async Task<(string Root,string GitDir)> Locate(string directory)
    {
        string root=Path.GetFullPath(await Initialization.Read(Path.GetFullPath(directory),"rev-parse","--show-toplevel"));
        string gitDir=Path.Combine(root,".git");
        if(!Directory.Exists(gitDir)||(File.GetAttributes(gitDir)&FileAttributes.ReparsePoint)!=0 ||
            !string.Equals(Path.GetFullPath(await Initialization.Read(root,"rev-parse","--path-format=absolute","--git-common-dir")),gitDir,
                OperatingSystem.IsWindows()?StringComparison.OrdinalIgnoreCase:StringComparison.Ordinal))
            throw new InitException("M2 requires the initialized primary checkout; linked worktrees are blocked.");
        if(!File.Exists(Path.Combine(gitDir,"gitpublish","state.json"))) throw new InitException("Initialize first.");
        return (root,gitDir);
    }
    private static async Task<Context> Open(string directory)
    {
        var (root,gitDir)=await Locate(directory);
        var state=JsonSerializer.Deserialize<Initialization.State>(File.ReadAllText(Path.Combine(gitDir,"gitpublish","state.json")),
            new JsonSerializerOptions{PropertyNameCaseInsensitive=true})??throw new InitException("Invalid pairing state.");
        if(!Oid(state.PrivateHead)||state.PublicHead is not null&&!Oid(state.PublicHead)||
            Initialization.Hash(File.ReadAllBytes(Path.Combine(gitDir,"config")))!=state.ConfiguredHash)
            throw new InitException("Pairing state or local config changed; review required.");
        if(await Git.ReadBranchAsync(root)!=state.Branch)
            throw new InitException("Only the initialized branch is supported in M2.");
        if(File.Exists(Path.Combine(gitDir,"info","grafts"))||await Initialization.Read(root,"rev-parse","--is-shallow-repository")!="false")
            throw new InitException("Grafted or shallow history unsupported.");
        if((await Initialization.Read(root,"for-each-ref","--format=%(refname)","refs/replace/")).Length!=0)
            throw new InitException("Corporate replacement refs are unsupported; review before verification.");
        var custom=await Git.RunAsync(root,"config","--get-regexp","^(core\\.hookspath|url\\..*\\.(insteadof|pushinsteadof)|include.*\\.path)$");
        if(custom.ExitCode!=1) throw new InitException("Custom hook paths, URL rewrites or config includes require review.");
        string origin=await Initialization.ReadSingle(root,"remote","get-url","--all","origin");
        string originPush=await Initialization.ReadSingle(root,"remote","get-url","--push","--all","origin");
        if(!string.Equals(await Initialization.NormalizeRemote(root,origin),await Initialization.NormalizeRemote(root,originPush),StringComparison.Ordinal) ||
            await Initialization.ReadSingle(root,"remote","get-url","--push","--all","upstream")!="gitpublish-disabled://private-checkout")
            throw new InitException("Remote destinations changed.");
        string head=await Initialization.Read(root,"rev-parse","HEAD");
        if(!Oid(head)||(await Git.RunAsync(root,"merge-base","--is-ancestor",state.PrivateHead,head)).ExitCode!=0)
            throw new InitException("Initialized history was rewritten.");
        var baseline=await Initialization.Tree(root,state.PrivateHead);
        if(!baseline.TryGetValue(".gitpublishignore",out var policyEntry)||policyEntry.Mode!="100644")
            throw new InitException("Committed policy missing or unsupported.");
        var policy=new PublicationPolicy(await Initialization.Blob(root,policyEntry.Oid));
        if(policy.Fingerprint!=state.PolicyFingerprint) throw new InitException("Policy fingerprint mismatch.");
        return new(root,gitDir,state,head,policy,originPush);
    }

    private static void ManageHooks(string gitDir,bool install)
    {
        string folder=Path.Combine(gitDir,"hooks");
        Directory.CreateDirectory(folder);
        if((File.GetAttributes(folder)&FileAttributes.ReparsePoint)!=0) throw new InitException("Linked hook directory unsupported.");
        // Preflight every target before changing any; never overwrite user hooks.
        foreach(string name in HookNames)
        {
            string p=Path.Combine(folder,name);
            if(Directory.Exists(p)|| File.Exists(p)&&((File.GetAttributes(p)&FileAttributes.ReparsePoint)!=0||File.ReadAllText(p)!=Script(name)))
                throw new InitException("Existing or modified hook; no hook replaced.");
        }
        var created=new List<string>();
        try
        {
            foreach(string name in HookNames)
            {
                string p=Path.Combine(folder,name);
                if(install&&!File.Exists(p))
                {
                    using(var f=new FileStream(p,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                    {created.Add(p);f.Write(Encoding.UTF8.GetBytes(Script(name)));}
                    if(!OperatingSystem.IsWindows()) File.SetUnixFileMode(p,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute);
                }
                else if(install&&!OperatingSystem.IsWindows())
                {
                    var mode=File.GetUnixFileMode(p);
                    if((mode&UnixFileMode.UserExecute)==0)
                        File.SetUnixFileMode(p,mode|UnixFileMode.UserExecute);
                }
                else if(!install&&File.Exists(p)) File.Delete(p);
            }
        }
        catch {foreach(string path in created) if(File.Exists(path))File.Delete(path);throw;}
    }

    private static string Classify(PublicationPolicy policy,IEnumerable<string> paths)
    {
        bool priv=false,pub=false;
        foreach(string path in paths)
        {
            PublicationPolicy.ValidatePath(path);
            if(path.Equals(".gitpublishignore",StringComparison.OrdinalIgnoreCase)) return "policy-change";
            if(policy.IsProtected(path))priv=true;else pub=true;
        }
        return priv&&pub?"mixed":priv?"private":pub?"public":"empty";
    }
    private static async Task<string> Classification(Context c,string commit)
    {
        var parents=(await Initialization.Read(c.Root,"rev-list","--parents","-n","1",commit)).Split(' ');
        if(parents.Length!=2) return "unsupported-merge-or-root";
        string diff=await Initialization.Require(c.Root,"diff","--name-only","--no-renames","-z",parents[1],commit,"--");
        return Classify(c.Policy,diff.Split('\0',StringSplitOptions.RemoveEmptyEntries));
    }
    private static async Task<Dictionary<string,string>> ReadNotes(Context c)
    {
        var result=new Dictionary<string,string>(StringComparer.Ordinal);
        foreach(string line in Lines(await Initialization.Require(c.Root,"notes","--ref="+NotesRef,"list")))
        {
            var fields=line.Split(' ');
            if(fields.Length!=2||!Oid(fields[0])||!Oid(fields[1])||!result.TryAdd(fields[1],fields[0]))
                throw new InitException("Malformed notes.");
        }
        return result;
    }
    private static async Task<string?> Ref(string root,string name)
    {
        var r=await Git.RunAsync(root,"rev-parse","--verify","--quiet",name);
        if(r.ExitCode==1)return null;
        string value=Git.WithoutFinalLf(r.Output);
        if(r.ExitCode!=0||!Oid(value))throw new InitException("Cannot resolve ref.");
        return value;
    }
    private static async Task<Report> Verify(Context c,bool repair)
    {
        string? notesTip=await Ref(c.Root,NotesRef);
        var notes=await ReadNotes(c);
        var commits=Lines(await Initialization.Require(c.Root,"rev-list","--max-count=1001","--reverse","--topo-order",c.State.PrivateHead+".."+c.Head));
        if(commits.Length>1000)throw new InitException("M2 commit scan limit exceeded.");
        var findings=new List<Finding>();
        var inspected=new HashSet<string>();
        var protectedBlobs=new HashSet<string>();
        // Avoid retaining every full tree at once. Bound total path inspection per
        // history while preserving the all-history protected-blob check.
        const int scanEntryLimit=1_000_000;
        int scanned=0;
        foreach(string commit in new[]{c.State.PrivateHead}.Concat(commits))
        {
            var tree=await Initialization.Tree(c.Root,commit);
            scanned+=tree.Count;
            if(scanned>scanEntryLimit)throw new InitException("Corporate tree inspection limit exceeded.");
            foreach(var pair in tree)
                if(c.Policy.IsProtected(pair.Key))protectedBlobs.Add(pair.Value.Oid);
        }
        string pairRoot=Path.Combine(c.GitDir,"gitpublish","public");
        await Initialization.ValidateIsolation(pairRoot);
        if(await Ref(pairRoot,"HEAD")!=c.State.PublicHead)
            throw new InitException("Paired public head changed; M3 integration required.");
        if(c.State.PublicHead is not null)
        {
            var publicCommits=Lines(await Initialization.Require(pairRoot,"rev-list","--max-count=1001",c.State.PublicHead));
            if(publicCommits.Length>1000)throw new InitException("Public history scan limit exceeded.");
            var publicBlobs=new HashSet<string>();
            int scannedPublic=0;
            foreach(string commit in publicCommits)
            {
                var tree=await Initialization.Tree(pairRoot,commit);
                scannedPublic+=tree.Count;
                if(scannedPublic>scanEntryLimit)throw new InitException("Public tree inspection limit exceeded.");
                foreach(var pair in tree)
                {
                    if(c.Policy.IsProtected(pair.Key)||protectedBlobs.Contains(pair.Value.Oid))
                        throw new InitException("Protected path or exact protected blob in public history.");
                    await Initialization.ValidateBlob(pairRoot,pair.Value,publicBlobs);
                }
            }
        }
        foreach(string commit in commits)
        {
            string kind=await Classification(c,commit);
            string? err=null;
            if(kind is not ("private" or "public"))err="unsupported-classification";
            else if(notes.TryGetValue(commit,out string? note))
            {
                if(kind!="private"||await Initialization.Blob(c.Root,note,stripBom:false)!=NoteText)err="inconsistent-note";
            }
            else if(kind=="private")err="missing-private-note";
            // Scan every intermediate eligible tree, not just HEAD.
            foreach(var pair in await Initialization.Tree(c.Root,commit))
                if(!c.Policy.IsProtected(pair.Key))
                {
                    if(protectedBlobs.Contains(pair.Value.Oid))err="exact-protected-blob";
                    await Initialization.ValidateBlob(c.Root,pair.Value,inspected);
                }
            findings.Add(new(commit,kind,err));
        }
        if(await Ref(c.Root,"HEAD")!=c.Head||await Ref(c.Root,NotesRef)!=notesTip)
            throw new InitException("HEAD or notes changed during verification.");
        int repaired=0;
        if(repair&&findings.All(f=>f.Error is null or "missing-private-note"))
        {
            for(int i=0;i<findings.Count;i++)
                if(findings[i].Error=="missing-private-note")
                {
                    await Mark(c,findings[i].Commit);
                    findings[i]=findings[i] with {Error=null};repaired++;
                }
        }
        return new(findings.All(f=>f.Error is null),false,c.State.PrivateHead,c.Head,repaired,findings);
    }
    private static async Task Mark(Context c,string commit)
    {
        await Initialization.Require(c.Root,"notes","--ref="+NotesRef,"add","-m","Private",commit);
    }

    private static async Task<int> Hook(Context c,string name,string[] args)
    {
        switch(name)
        {
            case "pre-commit":
                var r=await Git.RunIndexAsync(c.Root,"diff","--cached","--name-only","--no-renames","-z","HEAD","--");
                if(r.ExitCode!=0)throw new InitException("Cannot read staged index.");
                var kind=Classify(c.Policy,r.Output.Split('\0',StringSplitOptions.RemoveEmptyEntries));
                if(kind is not ("private" or "public"))throw new InitException("Separate private/public changes; empty or policy changes require review.");
                var staged=await Git.RunIndexAsync(c.Root,"ls-files","--stage","-z");
                if(staged.ExitCode!=0)throw new InitException("Cannot inspect staged index.");
                var stagedBlobs=new HashSet<string>(StringComparer.Ordinal);
                var folded=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
                foreach(string row in staged.Output.Split('\0',StringSplitOptions.RemoveEmptyEntries))
                {
                    int tab=row.IndexOf('\t');if(tab<0)throw new InitException("Invalid staged entry.");
                    string path=row[(tab+1)..];PublicationPolicy.ValidatePath(path);
                    var fields=row[..tab].Split(' ');
                    if(fields.Length!=3||fields[0]!="100644"||fields[2]!="0"||!Oid(fields[1]))throw new InitException("Unsupported staged entry.");
                    Initialization.ValidatePathPrefixes(path,folded);
                    if(!c.Policy.IsProtected(path))await Initialization.ValidateBlob(c.Root,new(fields[0],fields[1]),stagedBlobs);
                }
                return 0;
            case "post-commit":
                string classification=await Classification(c,c.Head);
                if(classification=="private"&&!(await ReadNotes(c)).ContainsKey(c.Head))await Mark(c,c.Head);
                if(classification is not ("private" or "public"))throw new InitException("Commit exists but is unsafe; verify before push.");
                return 0;
            case "post-rewrite":
                // Rewrite note propagation is not trusted. Reclassify actual rewritten commits.
                string? line;
                while((line=Console.ReadLine()) is not null)
                {
                    var fields=line.Split(' ',StringSplitOptions.RemoveEmptyEntries);
                    if(fields.Length<2||!Oid(fields[1]))throw new InitException("Invalid rewrite mapping.");
                    if((await Git.RunAsync(c.Root,"merge-base","--is-ancestor",fields[1],c.Head)).ExitCode!=0)continue;
                    if(await Classification(c,fields[1])=="private"&&!(await ReadNotes(c)).ContainsKey(fields[1]))await Mark(c,fields[1]);
                }
                return 0;
            case "pre-push":
                if(args.Length!=2||args[0]!="origin"||args[1]!=c.Origin)
                    throw new InitException("Corporate checkout may push only to its private origin.");
                if(!(await Verify(c,false)).Ok)throw new InitException("Verification failed; run git publish verify.");
                bool notesSent=false, branchSent=false;
                string? update;
                string? tip=await Ref(c.Root,NotesRef);
                while((update=Console.ReadLine()) is not null)
                {
                    var f=update.Split(' ',StringSplitOptions.RemoveEmptyEntries);
                    if(f.Length!=4||!Oid(f[1])||!Oid(f[3]))throw new InitException("Unexpected push update.");
                    if(f[2]==NotesRef&&f[0]==NotesRef&&f[1]==tip)notesSent=true;
                    else if(f[2]=="refs/heads/"+c.State.Branch&&f[1]==c.Head)branchSent=true;
                    else throw new InitException("Unexpected push ref; only initialized branch and private notes allowed.");
                }
                if(branchSent&&tip is not null&&!notesSent)
                {
                    var remote=await Git.RunAsync(c.Root,"ls-remote","--refs","origin",NotesRef);
                    if(remote.ExitCode!=0||Git.WithoutFinalLf(remote.Output)!=tip+"\t"+NotesRef)
                        throw new InitException("Push branch and notes together: git push --atomic origin HEAD refs/notes/gitpublish:refs/notes/gitpublish");
                }
                return 0;
            default:return 2;
        }
    }

    private const string IncomingNotes="refs/gitpublish/incoming-notes";
    private static async Task Notes(Context c,string action)
    {
        if(action=="fetch")
        {
            await Initialization.Require(c.Root,"fetch","--no-tags","origin","+"+NotesRef+":"+IncomingNotes);
            return;
        }
        string? incoming=await Ref(c.Root,IncomingNotes);
        if(incoming is null)throw new InitException("Fetch private notes first.");
        string? current=await Ref(c.Root,NotesRef);
        if(current==incoming)return;
        if(current is not null&&(await Git.RunAsync(c.Root,"merge-base","--is-ancestor",current,incoming)).ExitCode!=0)
            throw new InitException("Divergent notes require explicit review; automatic merge refused.");
        await Initialization.Require(c.Root,"update-ref",NotesRef,incoming,current??new string('0',incoming.Length));
    }
}
