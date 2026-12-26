using System.Text;
using System.Text.Json;

internal static class CommitSafety
{
    private const string NotesRef = "refs/notes/gitpublish";
    private const string NoteText = "Private\n";
    private const int NoteEntryLimit = 100_000;
    internal const int CommitScanLimit = 1000;
    internal const int TreeEntryScanLimit = 250_000;
    private static readonly string[] HookNames = ["pre-commit", "post-commit", "pre-push", "post-rewrite", "pre-merge-commit", "post-merge"];
    private static string LegacyScript(string name) => "#!/bin/sh\n# GitPublish managed hook v1\nexec git publish hook " + name + " \"$@\"\n";
    private static string Script(string name,bool chained)
    {
        string start="#!/bin/sh\n# GitPublish managed hook v2\n";
        string call="git publish hook "+name+" \"$@\"";
        if(!chained)return start+"exec "+call+"\n";
        string user="\"$0.gitpublish-user\"";
        // Pre-push/rewrite carry a stream both hooks must see unchanged.
        if(name is "pre-push" or "post-rewrite")
            return start+"umask 077\ntmp=$(mktemp) || exit 1\ntrap 'rm -f \"$tmp\"' EXIT HUP INT TERM\ncat > \"$tmp\" || exit 1\nif [ -x "+user+" ]; then "+user+" \"$@\" < \"$tmp\" || exit $?; fi\n"+call+" < \"$tmp\"\n";
        return start+"if [ -x "+user+" ]; then "+user+" \"$@\" || exit $?; fi\nexec "+call+"\n";
    }
    internal sealed record Context(string Root, string GitDir, string Common, string? Branch, Initialization.State State, string Head, PublicationPolicy Policy, string Origin);
    internal sealed record Finding(string Commit, string Classification, string? Error);
    internal sealed record Report(bool Ok, bool PublicationReady, string Baseline, string Head, int Repaired, List<Finding> Commits, bool ScannerConfigured,
        [property:System.Text.Json.Serialization.JsonIgnore] int CorporateTreeEntries);
    public static bool HasManagedHooks(string gitDir) => HookNames.Any(n =>
        File.Exists(Path.Combine(gitDir,"hooks",n)) && File.ReadAllText(Path.Combine(gitDir,"hooks",n)).Contains("# GitPublish managed hook"));
    private static void Print(object value, bool json)
    {
        var options=new JsonSerializerOptions {PropertyNamingPolicy=JsonNamingPolicy.CamelCase,WriteIndented=!json};
        var output=JsonSerializer.SerializeToNode(value,options)!.AsObject();
        output["schemaVersion"]=1;
        Console.WriteLine(output.ToJsonString(options));
    }
    internal static bool Oid(string? value) => value is not null && (value.Length is 40 or 64) && value.All(c => c is >= '0' and <= '9' or >= 'a' and <= 'f');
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
                var ctx=await Open(directory,args[1]=="pre-push");
                if(args[1]=="pre-push")
                {
                    if(File.Exists(Path.Combine(ctx.Common,"gitpublish","sync.pending.json")))throw new InitException("Preparation incomplete; recover first.",6);
                    if(File.Exists(Path.Combine(ctx.Common,"gitpublish","publication.json")))
                        throw new InitException("Publication incomplete; native push cannot establish atomicity. Use git publish recover --resume.",6);
                }
                return await Hook(ctx,args[1],args[2..]);
            }
            string? action=cmd is "hooks" or "notes" or "scanner" ? args.ElementAtOrDefault(1) : null;
            bool repair=false, repo=false, jsonSeen=false, chain=false;
            string? executable=null;
            for(int i=action is null?1:2;i<args.Length;i++)
                switch(args[i])
                {
                    case "--repo" when !repo && i+1<args.Length && !args[i+1].StartsWith("-",StringComparison.Ordinal): directory=args[++i];repo=true;break;
                    case "--json" when !jsonSeen:jsonSeen=true;break;
                    case "--repair" when cmd=="verify" && !repair:repair=true;break;
                    case "--chain" when cmd=="hooks" && action=="install" && !chain:chain=true;break;
                    case "--executable" when cmd=="scanner" && executable is null && i+1<args.Length && !args[i+1].StartsWith("-",StringComparison.Ordinal):executable=args[++i];break;
                    default:throw new InitException("Invalid commit safety arguments.",2);
                }
            if(cmd=="hooks" && action is not ("install" or "uninstall") ||
                cmd=="notes" && action is not ("fetch" or "merge") ||
                cmd=="scanner" && (action!="configure"||executable is null)) throw new InitException("Unknown action.",2);
            // Uninstallation must remain possible if policy or HEAD is damaged.
            if(cmd=="hooks" && action=="uninstall")
            {
                var (_,_,common)=await Locate(directory);
                if(File.Exists(Path.Combine(common,"gitpublish","publication.json"))||File.Exists(Path.Combine(common,"gitpublish","sync.pending.json")))throw new InitException("Publication or preparation incomplete; recover before uninstalling hooks.",6);
                ManageHooks(common,false,false);
                Print(new {ok=true, installed=false},json);
                return 0;
            }
            var context=await Open(directory);
            if(cmd=="hooks")
            {
                if(!(await Verify(context,false)).Ok)throw new InitException("Verify or repair existing commits before installing hooks.");
                string approved=Path.Combine(context.Common,"gitpublish","config.approved");
                ManageHooks(context.Common,true,chain);
                if(!File.Exists(approved))File.Copy(Path.Combine(context.Common,"config"),approved,false);
                Print(new {ok=true,installed=true},json);return 0;
            }
            if(cmd=="scanner")
            {
                if(action!="configure"||executable is null)throw new InitException("Specify scanner configure --executable PATH.",2);
                await SecretScanner.Configure(context.Common,executable);
                Print(new {ok=true,scanner="gitleaks"},json);return 0;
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

    private static async Task<(string Root,string GitDir,string Common)> Locate(string directory)
    {
        string root=Path.GetFullPath(await Initialization.Read(Path.GetFullPath(directory),"rev-parse","--show-toplevel"));
        string gitDir=Path.GetFullPath(await Initialization.Read(root,"rev-parse","--absolute-git-dir"));
        string common=Path.GetFullPath(await Initialization.Read(root,"rev-parse","--path-format=absolute","--git-common-dir"));
        if(!Directory.Exists(common)||!Directory.Exists(gitDir)||
            (File.GetAttributes(common)&FileAttributes.ReparsePoint)!=0||(File.GetAttributes(gitDir)&FileAttributes.ReparsePoint)!=0)
            throw new InitException("Unsupported Git directory.");
        if(!File.Exists(Path.Combine(common,"gitpublish","state.json"))) throw new InitException("Initialize first.");
        return (root,gitDir,common);
    }
    internal static async Task<Context> Open(string directory,bool allowPending=false)
    {
        var (root,gitDir,common)=await Locate(directory);
        if(!allowPending&&File.Exists(Path.Combine(common,"gitpublish","sync.pending.json")))throw new InitException("Incomplete preparation; use git publish recover.",6);
        if(!allowPending&&File.Exists(Path.Combine(common,"gitpublish","publication.json")))throw new InitException("Incomplete publication; use git publish recover.",6);
        var state=JsonSerializer.Deserialize<Initialization.State>(File.ReadAllText(Path.Combine(common,"gitpublish","state.json")),
            new JsonSerializerOptions{PropertyNameCaseInsensitive=true})??throw new InitException("Invalid pairing state.");
        if(!Oid(state.PrivateHead)||state.PublicHead is not null&&!Oid(state.PublicHead)||
            !await ConfigMatches(root,common,state.ConfiguredHash))
            throw new InitException("Pairing state or local config changed; review required.");
        string? branch=await Git.ReadBranchAsync(root);
        if(branch is null&&(!Directory.Exists(Path.Combine(gitDir,"rebase-merge"))&&!Directory.Exists(Path.Combine(gitDir,"rebase-apply")) ||
            (await Git.RunAsync(root,"symbolic-ref","--quiet","HEAD")).ExitCode!=1))
            throw new InitException("Detached HEAD is only supported during rebase.");
        if(File.Exists(Path.Combine(common,"info","grafts"))||await Initialization.Read(root,"rev-parse","--is-shallow-repository")!="false")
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
        return new(root,gitDir,common,branch,state,head,policy,originPush);
    }

    private static async Task<bool> ConfigMatches(string root,string common,string expected)
    {
        string config=Path.Combine(common,"config"), approved=Path.Combine(common,"gitpublish","config.approved");
        if(Initialization.Hash(File.ReadAllBytes(config))==expected)return true;
        if(!File.Exists(approved)||Initialization.Hash(File.ReadAllBytes(approved))!=expected)return false;
        async Task<string[]> Canonical(string file)
        {
            string raw=await Initialization.Require(root,"config","--file",file,"--no-includes","--null","--list");
            return raw.Split('\0',StringSplitOptions.RemoveEmptyEntries);
        }
        static string Key(string row)
        {
            int n=row.IndexOf('\n');
            return n<0?row:row[..n];
        }
        static bool SafeTracking(string row)
        {
            int n=row.IndexOf('\n');if(n<0)return false;
            string key=row[..n],value=row[(n+1)..];
            if(!key.StartsWith("branch.",StringComparison.Ordinal))return false;
            int dot=key.LastIndexOf('.');if(dot<=7)return false;
            string branch=key[7..dot],field=key[(dot+1)..];
            return field=="remote"&&value=="origin"||field=="merge"&&value=="refs/heads/"+branch;
        }
        string[] actual=await Canonical(config), expectedEntries=await Canonical(approved);
        var approvedKeys=expectedEntries.Select(Key).ToHashSet(StringComparer.Ordinal);
        var addedKeys=new HashSet<string>(StringComparer.Ordinal);
        // Keep all approved rows (including repeats and their order). Exclude only
        // new safe tracking keys, once each, rather than filtering both snapshots.
        var retained=new List<string>();
        foreach(string row in actual)
        {
            string key=Key(row);
            if(!approvedKeys.Contains(key)&&SafeTracking(row))
            {
                if(!addedKeys.Add(key))return false;
                continue;
            }
            retained.Add(row);
        }
        return retained.SequenceEqual(expectedEntries);
    }
    internal static string? PublicationUserHook(Context c)
    {
        string folder=Path.Combine(c.Common,"hooks");
        string path=Path.Combine(folder,"pre-push"), backup=path+".gitpublish-user";
        if(Directory.Exists(folder)&&(File.GetAttributes(folder)&FileAttributes.ReparsePoint)!=0)
            throw new InitException("Linked hook directory unsupported.",6);
        foreach(string file in new[]{path,backup})
            if(Directory.Exists(file)||File.Exists(file)&&(File.GetAttributes(file)&FileAttributes.ReparsePoint)!=0)
                throw new InitException("Linked or invalid pre-push hook.",6);
        string? text=File.Exists(path)?File.ReadAllText(path):null;
        bool backed=File.Exists(backup);
        if(backed&&text!=Script("pre-push",true)||text==Script("pre-push",true)&&!backed)
            throw new InitException("Interrupted or modified pre-push hook chain; review required.",6);
        bool managed=text==LegacyScript("pre-push")||text==Script("pre-push",false)||text==Script("pre-push",true);
        if(!managed||!OperatingSystem.IsWindows()&&(File.GetUnixFileMode(path)&UnixFileMode.UserExecute)==0)
            throw new InitException("An intact, executable GitPublish pre-push hook is required; install or restore the managed hook before publication.",6);
        return backed?backup:null;
    }

    private static void ManageHooks(string common,bool install,bool chain)
    {
        string folder=Path.Combine(common,"hooks");
        Directory.CreateDirectory(folder);
        if((File.GetAttributes(folder)&FileAttributes.ReparsePoint)!=0)throw new InitException("Linked hook directory unsupported.");
        using var guard=new FileStream(Path.Combine(common,"gitpublish","hooks.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None);
        var changes=new List<(string Path,string Backup,string? Old,bool Chained)>();
        var permissions=new List<string>();
        foreach(string name in HookNames)
        {
            string p=Path.Combine(folder,name), backup=p+".gitpublish-user";
            foreach(string path in new[]{p,backup})
                if(Directory.Exists(path)||File.Exists(path)&&(File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)
                    throw new InitException("Linked or invalid hook.");
            string? old=File.Exists(p)?File.ReadAllText(p):null;
            bool backed=File.Exists(backup);
            bool owned=old==LegacyScript(name)||old==Script(name,false)||old==Script(name,true);
            if(backed&&old!=Script(name,true)||old==Script(name,true)&&!backed)
                throw new InitException("Interrupted or modified hook chain; review required.");
            if(old is not null&&!owned&&(!install||!chain||old.Contains("# GitPublish managed hook")))
                throw new InitException("Existing hook; install --chain explicitly or review.");
            if(install&&old==Script(name,backed))
            {
                permissions.Add(p);
                continue;
            }
            if(!install&&old is null)continue;
            changes.Add((p,backup,old,backed||old is not null&&!owned));
        }
        if(!OperatingSystem.IsWindows())
            foreach(string path in permissions)
            {
                var mode=File.GetUnixFileMode(path);
                if((mode&UnixFileMode.UserExecute)==0)
                    File.SetUnixFileMode(path,mode|UnixFileMode.UserExecute);
            }
        // Each replacement is atomic; a crash between files is detected by the backup/wrapper check.
        foreach(var item in changes)
        {
            string name=Path.GetFileName(item.Path);
            if(install)
            {
                bool newBackup=item.Chained&&!File.Exists(item.Backup);
                if(newBackup)File.Move(item.Path,item.Backup);
                string temp=item.Path+".gitpublish-new-"+Guid.NewGuid().ToString("N");
                try
                {
                    File.WriteAllText(temp,Script(name,item.Chained),new UTF8Encoding(false));
                    if(!OperatingSystem.IsWindows())File.SetUnixFileMode(temp,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute);
                    File.Move(temp,item.Path,true);
                }
                catch { if(newBackup&&!File.Exists(item.Path))File.Move(item.Backup,item.Path);throw; }
                finally {if(File.Exists(temp))File.Delete(temp);}
            }
            else if(item.Chained)File.Move(item.Backup,item.Path,true);
            else File.Delete(item.Path);
        }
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
    private static async Task<string> CleanMergeClassification(Context c,string first,string second,string? expectedTree,string? indexPath=null)
    {
        // Recompute in a disposable object database; never write merge objects into the corporate repository.
        var custom=await Git.RunAsync(c.Root,"config","--get-regexp","^merge\\..*\\.driver$");
        if(custom.ExitCode!=1)return "unsupported-merge-driver";
        await Initialization.ValidateScratchRoot(c.Root);
        string scratch=Directory.CreateTempSubdirectory("gitpublish-merge-").FullName;
        bool retain=false;
        try
        {
            string objects=Path.Combine(scratch,"objects");
            Directory.CreateDirectory(objects);
            string alternate=Path.Combine(c.Common,"objects");
            var computed=await Git.RunIsolatedAsync(c.Root,objects,alternate,"merge-tree","--write-tree","--no-messages",first,second);
            string cleanTree=Git.WithoutFinalLf(computed.Output);
            if(computed.ExitCode!=0||!Oid(cleanTree))return "unsupported-resolved-merge";
            if(indexPath is not null)
            {
                // write-tree can update the index's cache-tree and create objects.
                // Use a bounded copy of the hook's effective index and owned objects.
                var info=new FileInfo(indexPath);
                if(!info.Exists||info.Length>64L*1024*1024)
                    throw new InitException("Staged merge index is missing or exceeds the 64 MiB limit.");
                string copied=Path.Combine(scratch,"index");
                File.Copy(indexPath,copied);
                var staged=await Git.RunIsolatedIndexAsync(c.Root,objects,alternate,copied,"-c","core.splitIndex=false","write-tree");
                expectedTree=Git.WithoutFinalLf(staged.Output);
                if(staged.ExitCode!=0||!Oid(expectedTree))return "unsupported-resolved-merge";
            }
            return cleanTree==expectedTree?"private-merge":"unsupported-resolved-merge";
        }
        catch(GitTerminationException) {retain=true;throw;}
        finally
        {
            if(!retain)
            {
                if(OperatingSystem.IsWindows())
                    foreach(string file in Directory.EnumerateFiles(scratch,"*",SearchOption.AllDirectories))File.SetAttributes(file,FileAttributes.Normal);
                Directory.Delete(scratch,true);
            }
        }
    }

    private static async Task<string> Classification(Context c,string commit)
    {
        var parents=(await Initialization.Read(c.Root,"rev-list","--parents","-n","1",commit)).Split(' ');
        if(parents.Length==3)
            return await CleanMergeClassification(c,parents[1],parents[2],await Initialization.Read(c.Root,"rev-parse",commit+"^{tree}"));
        if(parents.Length!=2) return "unsupported-merge-or-root";
        string diff=await Initialization.Require(c.Root,"diff","--name-only","--no-renames","-z",parents[1],commit,"--");
        return Classify(c.Policy,diff.Split('\0',StringSplitOptions.RemoveEmptyEntries));
    }

    private static string ReadMergeHead(Context c,string path)
    {
        // Git writes a single LF-terminated object ID for a deferred two-parent merge.
        // Multiple parents, damaged metadata and conflicting merges remain unsupported.
        if(new FileInfo(path).Length>c.Head.Length+1)
            throw new InitException("Only a clean two-parent merge is supported.");
        string parent=Git.WithoutFinalLf(new UTF8Encoding(false,true).GetString(File.ReadAllBytes(path)));
        if(!Oid(parent)||parent.Length!=c.Head.Length||parent==c.Head)
            throw new InitException("Invalid or unsupported merge parent.");
        return parent;
    }

    internal static async Task<Dictionary<string,string>> ReadNotes(Context c,string? tip)
    {
        var result=new Dictionary<string,string>(StringComparer.Ordinal);
        if(tip is null)return result;
        string raw=await Initialization.Require(c.Root,"ls-tree","-r","-z",tip);
        foreach(string row in raw.Split('\0',StringSplitOptions.RemoveEmptyEntries))
        {
            int tab=row.IndexOf('\t');if(tab<0)throw new InitException("Malformed note tree.");
            var fields=row[..tab].Split(' ');
            string target=row[(tab+1)..].Replace("/","");
            if(fields.Length!=3||fields[0]!="100644"||fields[1]!="blob"||!Oid(fields[2])||!Oid(target)||!result.TryAdd(target,fields[2]))
                throw new InitException("Malformed note tree.");
        }
        if(result.Count>NoteEntryLimit)throw new InitException("Note scan limit exceeded.");
        return result;
    }
    internal static async Task<string?> Ref(string root,string name)
    {
        var r=await Git.RunAsync(root,"rev-parse","--verify","--quiet",name);
        if(r.ExitCode==1)return null;
        string value=Git.WithoutFinalLf(r.Output);
        if(r.ExitCode!=0||!Oid(value))throw new InitException("Cannot resolve ref.");
        return value;
    }
    internal static async Task<Report> Verify(Context c,bool repair)
    {
        string? notesTip=await Ref(c.Root,NotesRef);
        var notes=await ReadNotes(c,notesTip);
        var commits=Lines(await Initialization.Require(c.Root,"rev-list","--max-count="+(CommitScanLimit+1),"--reverse","--topo-order",c.State.PrivateHead+".."+c.Head));
        if(commits.Length>CommitScanLimit)throw new InitException("M2 commit scan limit exceeded.");
        var findings=new List<Finding>();
        var inspected=new HashSet<string>();
        var protectedBlobs=new HashSet<string>();
        // Avoid retaining every full tree at once. Bound total path inspection per
        // history while preserving the all-history protected-blob check.
        int scanned=0;
        foreach(string commit in new[]{c.State.PrivateHead}.Concat(commits))
        {
            var tree=await Initialization.Tree(c.Root,commit);
            scanned+=tree.Count;
            if(scanned>TreeEntryScanLimit)throw new InitException("Corporate tree inspection limit exceeded.");
            foreach(var pair in tree)
                if(c.Policy.IsProtected(pair.Key))protectedBlobs.Add(pair.Value.Oid);
        }
        string pairRoot=Path.Combine(c.Common,"gitpublish","public");
        await Initialization.ValidateIsolation(pairRoot);
        var sync=Synchronization.Load(c);
        if(c.Branch==c.State.Branch&&sync.Receipts.Count>0)
        {
            // Every receipt must be visited by the bounded classification loop below.
            // A syntactically valid but absent earlier merge must not be silently skipped.
            var inspectedCommits=commits.ToHashSet(StringComparer.Ordinal);
            if(sync.Receipts.Any(r=>!inspectedCommits.Contains(r.Merge))||
                (await Git.RunAsync(c.Root,"merge-base","--is-ancestor",sync.PublicHead!,c.Head)).ExitCode!=0)
                throw new InitException("Accepted integration is missing from corporate history; review reset or rewrite.");
        }
        if(await Ref(pairRoot,"HEAD")!=sync.PublicHead)
            throw new InitException("Paired public head changed outside an approved operation.");
        var knownPublic=new HashSet<string>(StringComparer.Ordinal);
        if(sync.PublicHead is not null)
        {
            var publicCommits=Lines(await Initialization.Require(pairRoot,"rev-list","--max-count="+(CommitScanLimit+1),sync.PublicHead));
            if(publicCommits.Length>CommitScanLimit)throw new InitException("Public history scan limit exceeded.");
            var publicBlobs=new HashSet<string>();
            int scannedPublic=0;
            foreach(string commit in publicCommits)
            {
                knownPublic.Add(commit);
                await Synchronization.ScanMetadata(c,await Initialization.Require(pairRoot,"cat-file","commit",commit));
                var tree=await Initialization.Tree(pairRoot,commit);
                scannedPublic+=tree.Count;
                if(scannedPublic>TreeEntryScanLimit)throw new InitException("Public tree inspection limit exceeded.");
                foreach(var pair in tree)
                {
                    if(c.Policy.IsProtected(pair.Key)||protectedBlobs.Contains(pair.Value.Oid))
                        throw new InitException("Protected path or exact protected blob in public history.");
                    await SecretScanner.Validate(c.Common,pairRoot,pair.Value,publicBlobs);
                }
            }
        }
        foreach(var pair in await Initialization.Tree(c.Root,c.State.PrivateHead))
            if(!c.Policy.IsProtected(pair.Key))
                await SecretScanner.Validate(c.Common,c.Root,pair.Value,inspected);
        foreach(string commit in commits)
        {
            string kind;
            var receipt=sync.Receipts.SingleOrDefault(r=>r.Merge==commit);
            if(receipt is not null)
                kind=await Synchronization.ValidateReceipt(c,receipt,knownPublic)?"private-integration":"unsupported-integration";
            else if(knownPublic.Contains(commit))kind="canonical-public";
            else kind=await Classification(c,commit);
            if(kind=="public"&&SecretScanner.Configured(c.Common))await SecretScanner.ValidateText(c.Common,await Initialization.Require(c.Root,"show","-s","--encoding=UTF-8","--format=%B",commit));
            string? err=null;
            if(kind is not ("private" or "public" or "private-merge" or "private-integration" or "canonical-public"))err="unsupported-classification";
            else if(notes.TryGetValue(commit,out string? note))
            {
                if(kind is not ("private" or "private-merge" or "private-integration")||await Initialization.Blob(c.Root,note,stripBom:false)!=NoteText)err="inconsistent-note";
            }
            else if(kind is "private" or "private-merge" or "private-integration")err="missing-private-note";
            // Scan every intermediate eligible tree, not just HEAD.
            foreach(var pair in await Initialization.Tree(c.Root,commit))
                if(!c.Policy.IsProtected(pair.Key))
                {
                    if(protectedBlobs.Contains(pair.Value.Oid))err="exact-protected-blob";
                    await SecretScanner.Validate(c.Common,c.Root,pair.Value,inspected);
                }
            findings.Add(new(commit,kind,err));
        }
        if(await Ref(c.Root,"HEAD")!=c.Head||await Ref(c.Root,NotesRef)!=notesTip)
            throw new InitException("HEAD or notes changed during verification.");
        int repaired=0;
        if(repair&&findings.All(f=>f.Error is null or "missing-private-note"))
        {
            var missing=findings.Where(f=>f.Error=="missing-private-note").Select(f=>f.Commit).ToArray();
            if(missing.Length>0)
            {
                await AddNotes(c,notesTip,missing);
                if(await Ref(c.Root,"HEAD")!=c.Head)throw new InitException("HEAD changed during repair; rerun verification.");
                for(int i=0;i<findings.Count;i++)
                    if(findings[i].Error=="missing-private-note"){findings[i]=findings[i] with {Error=null};repaired++;}
            }
        }
        return new(findings.All(f=>f.Error is null),false,c.State.PrivateHead,c.Head,repaired,findings,SecretScanner.Configured(c.Common),scanned);
    }
    internal static async Task Mark(Context c,string commit)
    {
        // Retry only on a lost compare-and-swap; no note is force-overwritten.
        for(int i=0;i<4;i++)
        {
            var tip=await Ref(c.Root,NotesRef);
            try {await AddNotes(c,tip,[commit]);return;}
            catch(NotesRaceException) when(i<3){}
        }
    }
    private sealed class NotesRaceException():InitException("Notes changed concurrently; retry verification.") {}
    private static async Task AddNotes(Context c,string? tip,string[] commits)
    {
        var map=await ReadNotes(c,tip);
        var blob=await Git.RunInputAsync(c.Root,NoteText,"hash-object","-w","--stdin");
        if(blob.ExitCode!=0||!Oid(Git.WithoutFinalLf(blob.Output)))throw new InitException("Cannot create note blob.");
        string oid=Git.WithoutFinalLf(blob.Output);bool changed=false;
        foreach(string commit in commits)
        {
            if(map.TryGetValue(commit,out var old))
            {if(old!=oid)throw new InitException("Existing note inconsistent.");}
            else {map.Add(commit,oid);changed=true;}
        }
        if(changed)await WriteNotes(c,map,tip,null);
    }
    private static void ValidateNoteCapacity(Dictionary<string,string> map,int reserveOidLength=0)
    {
        // Reserve one new integration note using the repository's object-format
        // width. No hypothetical commit or note blob needs to be written.
        int reserve=reserveOidLength==0?0:1;
        if(map.Count+reserve>NoteEntryLimit)throw new InitException("Note scan limit exceeded.");
        string reservedOid=new('0',reserveOidLength);
        long bytes=reserve==0?0:Initialization.TreeRecordBytes(reservedOid,reservedOid);
        foreach(var pair in map)
        {
            if(!Oid(pair.Key)||!Oid(pair.Value))throw new InitException("Malformed note tree.");
            bytes+=Initialization.TreeRecordBytes(pair.Value,pair.Key);
            if(bytes>Git.StdoutLimit)throw new InitException("Canonical note tree exceeds the Git output byte limit.");
        }
    }
    internal static void ReserveIntegrationNote(Context c,Dictionary<string,string> map)
        => ValidateNoteCapacity(map,c.Head.Length);
    internal static async Task<string> PrepareNote(Context c,string? current,string target)
    {
        var map=await ReadNotes(c,current);
        if(map.ContainsKey(target))throw new InitException("Integration already has a note before preparation.");
        var blob=await Git.RunInputAsync(c.Root,NoteText,"hash-object","-w","--stdin");
        if(blob.ExitCode!=0||!Oid(Git.WithoutFinalLf(blob.Output)))throw new InitException("Cannot create note blob.");
        map.Add(target,Git.WithoutFinalLf(blob.Output));
        return await BuildNotes(c,map,current,null);
    }
    private static async Task<string> BuildNotes(Context c,Dictionary<string,string> map,string? current,string? incoming)
    {
        // Use the identical capacity calculation as synchronization preview.
        ValidateNoteCapacity(map);
        const string prefix="100644 blob ";
        string input=string.Concat(map.OrderBy(x=>x.Key,StringComparer.Ordinal).Select(x=>prefix+x.Value+"\t"+x.Key+"\n"));
        var tree=await Git.RunInputAsync(c.Root,input,"mktree");
        if(tree.ExitCode!=0||!Oid(Git.WithoutFinalLf(tree.Output)))throw new InitException("Cannot build note tree.");
        var args=new List<string>{"-c","i18n.commitEncoding=UTF-8","commit-tree",Git.WithoutFinalLf(tree.Output),"-m","GitPublish private notes","--no-gpg-sign"};
        if(current is not null)args.AddRange(["-p",current]);
        if(incoming is not null)args.AddRange(["-p",incoming]);
        return await Initialization.Read(c.Root,args.ToArray());
    }
    private static async Task WriteNotes(Context c,Dictionary<string,string> map,string? current,string? incoming)
    {
        string next=await BuildNotes(c,map,current,incoming);
        var update=await Git.RunAsync(c.Root,"update-ref",NotesRef,next,current??new string('0',next.Length));
        if(update.ExitCode!=0)throw new NotesRaceException();
    }

    private static async Task<int> Hook(Context c,string name,string[] args)
    {
        switch(name)
        {
            case "pre-commit":
            case "pre-merge-commit":
                string mergeHeadPath=Path.Combine(c.GitDir,"MERGE_HEAD");
                string? deferredParent=name=="pre-commit"&&File.Exists(mergeHeadPath)?ReadMergeHead(c,mergeHeadPath):null;
                var r=await Git.RunIndexAsync(c.Root,"diff","--cached","--name-only","--no-renames","-z","HEAD","--");
                if(r.ExitCode!=0)throw new InitException("Cannot read staged index.");
                var kind=Classify(c.Policy,r.Output.Split('\0',StringSplitOptions.RemoveEmptyEntries));
                if(name=="pre-commit"&&deferredParent is null&&kind is not ("private" or "public") &&
                    !(kind=="empty"&&((await Classification(c,c.Head)) is "private" or "public" or "private-merge")))
                    throw new InitException("Separate private/public changes; empty or policy changes require review.");
                if((name=="pre-merge-commit"||deferredParent is not null)&&kind=="policy-change")throw new InitException("Policy changes require review.");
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
                    if(!c.Policy.IsProtected(path))await SecretScanner.Validate(c.Common,c.Root,new(fields[0],fields[1]),stagedBlobs);
                }
                if(deferredParent is not null)
                {
                    var effective=await Git.RunIndexAsync(c.Root,"rev-parse","--path-format=absolute","--git-path","index");
                    string indexPath=Git.WithoutFinalLf(effective.Output);
                    if(effective.ExitCode!=0||!Path.IsPathFullyQualified(indexPath)||
                        await CleanMergeClassification(c,c.Head,deferredParent,null,indexPath)!="private-merge")
                        throw new InitException("Manually resolved or modified merge requires review.");
                    var recheck=await Git.RunIndexAsync(c.Root,"ls-files","--stage","-z");
                    if(recheck.ExitCode!=0||recheck.Output!=staged.Output||await Ref(c.Root,"HEAD")!=c.Head||
                        !File.Exists(mergeHeadPath)||ReadMergeHead(c,mergeHeadPath)!=deferredParent)
                        throw new InitException("Staged merge changed during verification; retry.");
                }
                return 0;
            case "post-commit":
            case "post-merge":
                if(c.Head==c.State.PrivateHead)return 0;
                string classification=await Classification(c,c.Head);
                if(classification is "private" or "private-merge")await Mark(c,c.Head);
                if(classification is not ("private" or "public" or "private-merge"))throw new InitException("Commit exists but is unsafe; verify before push.");
                return 0;
            case "post-rewrite":
                // Rewrite note propagation is not trusted. Reclassify actual rewritten commits.
                string? line;
                while((line=Console.ReadLine()) is not null)
                {
                    var fields=line.Split(' ',StringSplitOptions.RemoveEmptyEntries);
                    if(fields.Length<2||!Oid(fields[1]))throw new InitException("Invalid rewrite mapping.");
                    if((await Git.RunAsync(c.Root,"merge-base","--is-ancestor",fields[1],c.Head)).ExitCode!=0)continue;
                    if((await Classification(c,fields[1])) is "private" or "private-merge")await Mark(c,fields[1]);
                }
                return 0;
            case "pre-push":
                if(c.Branch is null||args.Length!=2||args[0]!="origin"||args[1]!=c.Origin)
                    throw new InitException("Corporate checkout may push only to its private origin.");
                await Publication.GuardNativePush(c);
                string? tip=await Ref(c.Root,NotesRef);
                if(!(await Verify(c,false)).Ok||tip!=await Ref(c.Root,NotesRef))throw new InitException("Verification failed or notes changed; run git publish verify.");
                bool notesSent=false, branchSent=false;
                string? update;
                while((update=Console.ReadLine()) is not null)
                {
                    var f=update.Split(' ',StringSplitOptions.RemoveEmptyEntries);
                    if(f.Length!=4||!Oid(f[1])||!Oid(f[3]))throw new InitException("Unexpected push update.");
                    if(f[2]==NotesRef&&f[0]==NotesRef&&f[1]==tip)
                    {
                        if(f[3].Any(ch=>ch!='0')&&(await Git.RunAsync(c.Root,"merge-base","--is-ancestor",f[3],f[1])).ExitCode!=0)
                            throw new InitException("Notes push must fast-forward; fetch and merge first.");
                        var outgoing=await ReadNotes(c,f[1]);
                        foreach(var note in outgoing.Values.Distinct())
                            if(await Initialization.Blob(c.Root,note,stripBom:false)!=NoteText)throw new InitException("Noncanonical outgoing note.");
                        if(f[3].Any(ch=>ch!='0'))
                            foreach(var pair in await ReadNotes(c,f[3]))
                                if(!outgoing.TryGetValue(pair.Key,out var value)||value!=pair.Value)
                                    throw new InitException("Outgoing notes delete or modify an existing private note.");
                        notesSent=true;
                    }
                    else if(f[2]=="refs/heads/"+c.Branch&&f[1]==c.Head)
                    {
                        if(f[3].Any(ch=>ch!='0')&&(await Git.RunAsync(c.Root,"merge-base","--is-ancestor",f[3],f[1])).ExitCode!=0)
                            throw new InitException("Branch push must fast-forward.");
                        branchSent=true;
                    }
                    else throw new InitException("Unexpected push ref; only initialized branch and private notes allowed.");
                }
                if(branchSent&&tip is not null&&!notesSent)
                {
                    var remote=await Git.RunAsync(c.Root,"ls-remote","--refs","origin",NotesRef);
                    if(remote.ExitCode!=0||Git.WithoutFinalLf(remote.Output)!=tip+"\t"+NotesRef)
                        throw new InitException("Push branch and notes together: git push --atomic origin HEAD refs/notes/gitpublish:refs/notes/gitpublish");
                }
                if(await Ref(c.Root,"HEAD")!=c.Head||await Ref(c.Root,NotesRef)!=tip)throw new InitException("Local refs changed during push check.");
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
        var local=await ReadNotes(c,current);var remote=await ReadNotes(c,incoming);
        foreach(var note in local.Values.Concat(remote.Values).Distinct())
            if(await Initialization.Blob(c.Root,note,stripBom:false)!=NoteText)throw new InitException("Noncanonical note; manual review required.");
        if(current is not null)
        {
            var bases=await Git.RunAsync(c.Root,"merge-base","--all",current,incoming);
            if(bases.ExitCode!=0&&bases.ExitCode!=1)throw new InitException("Cannot inspect note ancestry.");
            foreach(string basis in Lines(bases.Output))
                foreach(var pair in await ReadNotes(c,basis))
                    if(!local.TryGetValue(pair.Key,out var a)||a!=pair.Value||!remote.TryGetValue(pair.Key,out var b)||b!=pair.Value)
                        throw new InitException("Note deletion or modification requires manual review.");
        }
        if(current is null||(await Git.RunAsync(c.Root,"merge-base","--is-ancestor",current,incoming)).ExitCode==0)
        {
            await Initialization.Require(c.Root,"update-ref",NotesRef,incoming,current??new string('0',incoming.Length));return;
        }
        if((await Git.RunAsync(c.Root,"merge-base","--is-ancestor",incoming,current)).ExitCode==0)return;
        foreach(var pair in remote)
            if(local.TryGetValue(pair.Key,out var old)&&old!=pair.Value)throw new InitException("Conflicting notes.");
            else local[pair.Key]=pair.Value;
        await WriteNotes(c,local,current,incoming);
    }
}
