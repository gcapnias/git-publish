using System.Text;
using System.Text.Json;

internal static class Synchronization
{
    internal sealed record Receipt(string Merge,string PrivateParent,string PublicCommit,string? Base);
    internal sealed record Checkpoint(string? PublicHead,List<Receipt> Receipts);
    private sealed record Plan(string PlanId,string Operation,string PrivateHead,string? PublicHead,string? RemoteHead,
        string? NotesHead,int ChangedFiles,List<string> ChangedPaths,bool CanApply,bool NoChange,bool Applied,bool PendingPublication,string? CanonicalCommit,string? IntegrationCommit);
    private static readonly JsonSerializerOptions Json=new(){PropertyNamingPolicy=JsonNamingPolicy.CamelCase,PropertyNameCaseInsensitive=true,WriteIndented=true};
    private static string Meta(CommitSafety.Context c,string name)=>Path.Combine(c.Common,"gitpublish",name);
    private static string Pair(CommitSafety.Context c)=>Meta(c,"public");
    private static string RefName(CommitSafety.Context c)=>"refs/heads/"+c.State.Branch;
    private static string Zero(string oid)=>new('0',oid.Length);
    private static string[] Lines(string s)=>s.Split('\n',StringSplitOptions.RemoveEmptyEntries);
    private static void Print(object value,bool json)
    {
        var options=new JsonSerializerOptions(Json){WriteIndented=!json};
        var output=JsonSerializer.SerializeToNode(value,options)!.AsObject();
        output["schemaVersion"]=1;
        Console.WriteLine(output.ToJsonString(options));
    }

    internal static Checkpoint Load(CommitSafety.Context c)
    {
        string file=Meta(c,"sync.json");
        if(!File.Exists(file))return new(c.State.PublicHead,[]);
        var state=JsonSerializer.Deserialize<Checkpoint>(File.ReadAllText(file),Json)??throw new InitException("Invalid synchronization state.");
        if(state.Receipts is null||state.Receipts.Count==0||state.Receipts.Count>1000)throw new InitException("Invalid synchronization receipts.");
        string? prior=c.State.PublicHead;
        var merges=new HashSet<string>();
        foreach(var r in state.Receipts)
        {
            if(r is null||!CommitSafety.Oid(r.Merge)||!CommitSafety.Oid(r.PrivateParent)||!CommitSafety.Oid(r.PublicCommit)||r.Base!=prior||!merges.Add(r.Merge))
                throw new InitException("Invalid synchronization receipt chain.");
            prior=r.PublicCommit;
        }
        if(state.PublicHead!=prior)throw new InitException("Invalid synchronization checkpoint.");
        return state;
    }

    public static async Task<int> RunAsync(string[] args)
    {
        bool json=args.Contains("--json");
        try
        {
            string cmd=args[0],root=Environment.CurrentDirectory,message="GitPublish release";
            string? approve=null;bool preview=false,repo=false,messageGiven=false,jsonGiven=false;
            for(int i=1;i<args.Length;i++)
                switch(args[i])
                {
                    case "--repo" when !repo&&i+1<args.Length&&!args[i+1].StartsWith('-'):root=args[++i];repo=true;break;
                    case "--json" when !jsonGiven:jsonGiven=true;break;
                    case "--dry-run" when !preview:preview=true;break;
                    case "--approve" when approve is null&&i+1<args.Length&&!args[i+1].StartsWith('-'):approve=args[++i];break;
                    case "--message" when cmd=="release"&&!messageGiven&&i+1<args.Length&&!args[i+1].StartsWith('-'):message=args[++i];messageGiven=true;break;
                    default:throw new InitException("Invalid synchronization arguments.",2);
                }
            if(cmd=="status")
            {
                if(preview||approve is not null||messageGiven)throw new InitException("Invalid status arguments.",2);
                var status=await CommitSafety.Open(root,true);
                var s=Load(status);
                Print(new {ok=true,branch=status.Branch,privateHead=status.Head,publicHead=s.PublicHead,
                    integrationCount=s.Receipts.Count,incomplete=File.Exists(Meta(status,"sync.pending.json")),publicationReady=false},json);
                return 0;
            }
            if(cmd=="diff")
            {
                if(approve is not null)throw new InitException("Diff is preview only.",2);
                cmd="release";preview=true;
            }
            if(preview&&approve is not null||!preview&&approve is null)throw new InitException("Choose --dry-run or --approve PLAN-ID.",2);
            if(string.IsNullOrWhiteSpace(message)||message.Length>1000||message.Any(ch=>char.IsControl(ch)&&ch!='\n'))
                throw new InitException("Invalid release message.",2);
            var c=await CommitSafety.Open(root);
            await Clean(c);
            if(!(await CommitSafety.Verify(c,false)).Ok)throw new InitException("Corporate verification failed; resolve notes or commit classification first.");
            var checkpoint=Load(c);
            string pair=Pair(c);
            string url=await PublicUrl(c);
            await Initialization.ValidateScratchRoot(c.Root);
            string scratch=Directory.CreateTempSubdirectory("gitpublish-sync-").FullName;
            bool retainScratch=false;
            try
            {
                if((await Git.RunPublicAsync(scratch,"rev-parse","--git-dir")).ExitCode!=128)
                    throw new InitException("Public transport directory is not isolated.");
                string? remote=await Initialization.Probe(scratch,url,c.State.Branch);
                if(cmd=="release"&&remote!=checkpoint.PublicHead)
                    throw new InitException("Upstream differs from the accepted checkpoint. Import first or resolve pending publication.");
                if(cmd=="import"&&checkpoint.PublicHead is not null&&remote is null)
                    throw new InitException("Upstream branch disappeared; review required.");
                string? notes=await CommitSafety.Ref(c.Root,"refs/notes/gitpublish");
                string isolated=Path.Combine(scratch,"public");
                await ClonePublic(c,scratch,isolated,url,remote);
                if(checkpoint.PublicHead is not null&&remote!=checkpoint.PublicHead&&
                    (await Git.RunAsync(isolated,"merge-base","--is-ancestor",checkpoint.PublicHead,remote!)).ExitCode!=0)
                    throw new InitException("Upstream history is not a fast-forward of the accepted checkpoint.");
                var privateTree=await Initialization.Tree(c.Root,c.Head);
                var eligible=Eligible(c,privateTree);
                var incoming=remote is null?new Dictionary<string,Initialization.Entry>(StringComparer.Ordinal):await Initialization.Tree(isolated,remote);
                await ScanPublic(c,isolated,remote);
                // Reject protected content before writing even eligible candidate objects to the public store.
                var protectedBlobs=await ProtectedBlobs(c);
                var eligibleBlobs=new HashSet<string>();
                foreach(var e in eligible.Values)
                {
                    if(protectedBlobs.Contains(e.Oid))throw new InitException("Eligible content duplicates a protected blob.",3);
                    await SecretScanner.Validate(c.Common,c.Root,e,eligibleBlobs);
                }
                var baseline=checkpoint.PublicHead is null?new Dictionary<string,Initialization.Entry>(StringComparer.Ordinal):
                    await Initialization.Tree(pair,checkpoint.PublicHead);
                Dictionary<string,Initialization.Entry> target;
                if(cmd=="release")
                {
                    await ScanMetadata(c,message);
                    target=eligible;
                }
                else
                {
                    if(remote is null)throw new InitException("No public commit to import.");
                    target=await Reconcile(c,baseline,eligible,incoming,isolated,false);
                }
                // Validate full merged paths (including cross-tree case collisions) before creating objects.
                if(target.Values.Any(e=>protectedBlobs.Contains(e.Oid)))throw new InitException("Reconciled content duplicates protected content.",3);
                var integrated=Combine(c,privateTree,target);
                ValidatePaths(integrated.Keys);
                ValidatePaths(target.Keys);
                var differences=Changed(cmd=="release"?incoming:eligible,target);
                bool already=remote is not null&&(await Git.RunAsync(c.Root,"merge-base","--is-ancestor",remote,c.Head)).ExitCode==0;
                bool noChange=cmd=="release"?differences.Count==0&&remote is not null:remote==checkpoint.PublicHead&&already;
                // Unrelated matching baseline can be adopted through import, without manufacturing an empty release.
                if(cmd=="release"&&noChange&&!already)throw new InitException("Adopt the equal public baseline with import first.");
                string id=Initialization.Hash(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(new
                {
                    cmd,c.Root,c.Branch,c.Head,publicHead=checkpoint.PublicHead,remote,notes,c.Policy.Fingerprint,
                    message,config=Initialization.Hash(File.ReadAllBytes(Path.Combine(c.Common,"config"))),
                    scanner=File.Exists(Meta(c,"scanner.json"))?Initialization.Hash(File.ReadAllBytes(Meta(c,"scanner.json"))):"",
                    target=target.OrderBy(x=>x.Key,StringComparer.Ordinal).Select(x=>new{x.Key,x.Value.Oid,x.Value.Mode})
                })));
                var plan=new Plan(id,cmd,c.Head,checkpoint.PublicHead,remote,notes,differences.Count,differences,true,noChange,false,false,null,null);
                if(approve is null){Print(plan,json);return 0;}
                if(approve!=id)throw new InitException("Plan changed or approval ID is incorrect.");
                if(noChange){Print(plan with {Applied=false},json);return 0;}
                // Use a cooperative local lock and fail-closed intent; full recovery/remote claim is M4.
                using var opLock=new FileStream(Meta(c,"sync.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None);
                await Recheck(c,checkpoint,url,remote,notes,scratch);
                string canonical;
                if(cmd=="release")
                {
                    foreach(var e in eligible.Values.Distinct())
                        await CopyBlob(c.Root,isolated,e.Oid);
                    string publicTree=await BuildTree(isolated,target);
                    // Git's author.* and committer.* settings take precedence over user.*.
                    // Override all three identities; inherited GIT_* overrides are already stripped by Git.
                    var argsCommit=new List<string>{"-c","user.name=GitPublish","-c","user.email=release@gitpublish.invalid",
                        "-c","author.name=GitPublish","-c","author.email=release@gitpublish.invalid",
                        "-c","committer.name=GitPublish","-c","committer.email=release@gitpublish.invalid",
                        "commit-tree",publicTree,"--no-gpg-sign","-F","-"};
                    if(remote is not null)argsCommit.AddRange(["-p",remote]);
                    var r=await Git.RunInputAsync(isolated,message+"\n",argsCommit.ToArray());
                    if(r.ExitCode!=0||!CommitSafety.Oid(Git.WithoutFinalLf(r.Output)))throw new InitException("Cannot create canonical release.",7);
                    canonical=Git.WithoutFinalLf(r.Output);
                    await Initialization.Require(isolated,"update-ref",RefName(c),canonical,remote??Zero(canonical));
                    await ScanPublic(c,isolated,canonical);
                }
                else canonical=remote!;
                // Inbound fetch is from a public-only store, never from corporate to public.
                await Recheck(c,checkpoint,url,remote,notes,scratch);
                WriteNew(Meta(c,"sync.pending.json"),new {plan=id,operation=cmd,privateHead=c.Head,publicHead=checkpoint.PublicHead,canonical,remote,notes,scratch});
                retainScratch=true;
                await Initialization.Require(c.Root,"fetch","--no-tags","--no-write-fetch-head","--",isolated,RefName(c));
                if(await Initialization.Read(c.Root,"rev-parse",canonical+"^{commit}")!=canonical)
                    throw new InitException("Canonical object transfer failed.",6);
                if(cmd=="import")
                {
                    // Materialize the independently computed merge blobs only in the corporate object store.
                    var materialized=await Reconcile(c,baseline,eligible,incoming,isolated,true);
                    if(Changed(target,materialized).Count!=0)throw new InitException("Reconciled tree changed after approval.",6);
                    target=materialized;
                    integrated=Combine(c,privateTree,target);
                }
                string tree=await BuildTree(c.Root,integrated);
                string integration=await Initialization.Read(c.Root,"commit-tree",tree,"-p",c.Head,"-p",canonical,"--no-gpg-sign","-m","GitPublish private integration");
                var receipt=new Receipt(integration,c.Head,canonical,checkpoint.PublicHead);
                await Recheck(c,checkpoint,url,remote,notes,scratch);
                // Disable hooks only for this controlled fast-forward; explicit verification + note below.
                string emptyHooks=Path.Combine(scratch,"empty-hooks");Directory.CreateDirectory(emptyHooks);
                await Initialization.Require(c.Root,["-c","core.hooksPath="+emptyHooks,..DisabledLfs,
                    "merge","--ff-only","--no-overwrite-ignore",integration]);
                if(await CommitSafety.Ref(c.Root,"HEAD")!=integration)throw new InitException("Private integration ref changed.",6);
                await Clean(c with {Head=integration});
                await CommitSafety.Mark(c with {Head=integration},integration);
                await Initialization.Require(pair,"fetch","--no-tags","--no-write-fetch-head","--",isolated,RefName(c));
                await Initialization.Require(pair,"update-ref",RefName(c),canonical,checkpoint.PublicHead??Zero(canonical));
                var updated=new Checkpoint(canonical,[..checkpoint.Receipts,receipt]);
                WriteAtomic(Meta(c,"sync.json"),updated);
                if(!(await CommitSafety.Verify(c with {Head=integration},false)).Ok)
                    throw new InitException("Post-integration verification failed; preserve recovery intent.",6);
                File.Delete(Meta(c,"sync.pending.json"));retainScratch=false;
                Print(plan with {Applied=true,PendingPublication=cmd=="release",CanonicalCommit=canonical,IntegrationCommit=integration,PublicHead=canonical},json);
                return 0;
            }
            catch(GitTerminationException){retainScratch=true;throw;}
            finally{if(!retainScratch)Initialization.DeleteOwned(scratch);}
        }
        catch(InitException ex){if(ex.ExitCode==2)Console.Error.WriteLine("GitPublish: "+ex.Message);else Print(new {ok=false,publicationReady=false,error=ex.Message},json);return ex.ExitCode;}
        catch(Exception ex) when(ex is GitResourceLimitException or GitTerminationException){Print(new {ok=false,publicationReady=false,error=ex.Message},json);return 4;}
        catch(Exception ex) when(ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException or JsonException or InvalidOperationException)
        {Print(new {ok=false,publicationReady=false,error="Synchronization stopped; inspect local status and preserve any recovery intent."},json);return 4;}
    }

    private static readonly string[] DisabledLfs=["-c","filter.lfs.process=","-c","filter.lfs.clean=",
        "-c","filter.lfs.smudge=","-c","filter.lfs.required=false"];
    private const string FilterPattern=@"filter\..*\.(clean|smudge|process)|merge\..*\.driver";
    private static bool AllowedLfsKey(string key)=>key is "filter.lfs.clean" or "filter.lfs.smudge" or "filter.lfs.process";

    private static async Task CheckConfiguration(string repo,string pattern,string error)
    {
        // NUL-delimited names only: values can contain newlines and must not affect
        // key parsing. Git preserves subsection case; only the exact lfs subsection
        // is neutralized by DisabledLfs.
        var result=await Git.RunAsync(repo,"config","--null","--name-only","--get-regexp",pattern);
        if(result.ExitCode==1&&result.Output.Length==0)return;
        if(result.ExitCode!=0||!result.Output.EndsWith('\0')||
            result.Output[..^1].Split('\0').Any(key=>!AllowedLfsKey(key)))
            throw new InitException(error);
    }
    private static async Task Clean(CommitSafety.Context c)
    {
        if(c.Branch!=c.State.Branch)throw new InitException("M3 synchronization is limited to the initialized branch.");
        // Check before status: status may execute a configured clean/process filter.
        await CheckConfiguration(c.Root,"^("+FilterPattern+")$","External filters or merge drivers require review.");
        if((await Initialization.Read(c.Root,[..DisabledLfs,"status","--porcelain=v1","--untracked-files=all","--ignore-submodules=none"])).Length!=0)
            throw new InitException("Synchronization requires a clean working tree.");
        foreach(string marker in new[]{"MERGE_HEAD","CHERRY_PICK_HEAD","REVERT_HEAD","rebase-merge","rebase-apply","sequencer","BISECT_LOG"})
            if(File.Exists(Path.Combine(c.GitDir,marker))||Directory.Exists(Path.Combine(c.GitDir,marker)))
                throw new InitException("Git operation in progress.");
    }
    private static async Task<string> PublicUrl(CommitSafety.Context c)
    {
        string pair=Pair(c);
        await Initialization.ValidateIsolation(pair);
        await CheckConfiguration(pair,@"^(core\.hookspath|url\..*\.(insteadof|pushinsteadof)|include.*\.path|"+FilterPattern+")$","Unexpected public configuration.");
        string url=await Initialization.ReadSingle(c.Root,"remote","get-url","--all","upstream");
        string normalized=await Initialization.NormalizeRemote(c.Root,url);
        if(Initialization.PossiblySameRemote(normalized,await Initialization.NormalizeRemote(c.Root,c.Origin))||
            await Initialization.ReadSingle(pair,"remote","get-url","--all","upstream")!=url||
            await Initialization.ReadSingle(pair,"remote","get-url","--push","--all","upstream")!=url)
            throw new InitException("Public destination identity mismatch.",3);
        if(await Initialization.Read(pair,"symbolic-ref","--quiet","HEAD")!=RefName(c))
            throw new InitException("Paired branch changed.");
        if(await Initialization.Read(pair,"rev-parse","--show-object-format")!=await Initialization.Read(c.Root,"rev-parse","--show-object-format"))throw new InitException("Paired object format differs.");
        return normalized;
    }
    private static async Task Recheck(CommitSafety.Context c,Checkpoint s,string url,string? remote,string? notes,string scratch)
    {
        await Clean(c);
        var now=await CommitSafety.Open(c.Root,true);
        if(now.Head!=c.Head||now.Branch!=c.Branch||await PublicUrl(now)!=url||
            await CommitSafety.Ref(Pair(c),"HEAD")!=s.PublicHead||await CommitSafety.Ref(c.Root,"refs/notes/gitpublish")!=notes||
            await Initialization.Probe(scratch,url,c.State.Branch)!=remote)
            throw new InitException("Repository, notes or upstream changed; rerun preview.");
    }
    private static async Task ClonePublic(CommitSafety.Context c,string scratch,string isolated,string url,string? remote)
    {
        if(remote is null)
        {
            await Initialization.RequirePublic(scratch,"clone","--reject-shallow","--no-checkout","--no-local","--no-tags","--origin","upstream","--template=","--",url,isolated);
            if((await Initialization.Read(isolated,"for-each-ref","--format=%(refname)")).Length!=0)
                throw new InitException("Upstream advanced during preview. Retry.");
            await Initialization.Require(isolated,"symbolic-ref","HEAD",RefName(c));
        }
        else await Initialization.RequirePublic(scratch,"clone","--reject-shallow","--no-checkout","--no-local","--no-tags","--single-branch","--branch",c.State.Branch,"--origin","upstream","--template=","--",url,isolated);
        await Initialization.ValidateIsolation(isolated);
        if(await CommitSafety.Ref(isolated,"HEAD")!=remote||
            await Initialization.Read(isolated,"rev-parse","--show-object-format")!=await Initialization.Read(c.Root,"rev-parse","--show-object-format"))
            throw new InitException("Upstream advanced or object format differs.");
    }

    private static Dictionary<string,Initialization.Entry> Eligible(CommitSafety.Context c,Dictionary<string,Initialization.Entry> tree)=>
        tree.Where(x=>!c.Policy.IsProtected(x.Key)).ToDictionary(x=>x.Key,x=>x.Value,StringComparer.Ordinal);
    private static Dictionary<string,Initialization.Entry> Combine(CommitSafety.Context c,Dictionary<string,Initialization.Entry> privateTree,Dictionary<string,Initialization.Entry> eligible)
    {
        var result=privateTree.Where(x=>c.Policy.IsProtected(x.Key)).ToDictionary(x=>x.Key,x=>x.Value,StringComparer.Ordinal);
        foreach(var x in eligible)
        {
            if(c.Policy.IsProtected(x.Key)||!result.TryAdd(x.Key,x.Value))throw new InitException("Protected path collision.",3);
        }
        return result;
    }
    private static List<string> Changed(Dictionary<string,Initialization.Entry> a,Dictionary<string,Initialization.Entry> b)=>
        a.Keys.Union(b.Keys,StringComparer.Ordinal).Where(k=>a.GetValueOrDefault(k)!=b.GetValueOrDefault(k)).Order(StringComparer.Ordinal).ToList();

    private static async Task<HashSet<string>> ProtectedBlobs(CommitSafety.Context c)
    {
        var commits=Lines(await Initialization.Require(c.Root,"rev-list","--max-count=1001",c.State.PrivateHead+".."+c.Head));
        if(commits.Length>1000)throw new InitException("History scan limit exceeded.");
        var result=new HashSet<string>();int count=0;
        foreach(string commit in new[]{c.State.PrivateHead}.Concat(commits))
            foreach(var pair in await Initialization.Tree(c.Root,commit))
            {
                if(++count>250000)throw new InitException("History tree limit exceeded.");
                if(c.Policy.IsProtected(pair.Key))result.Add(pair.Value.Oid);
            }
        return result;
    }
    internal static async Task ScanMetadata(CommitSafety.Context c,string text)
    {
        if(text.Contains("PRIVATE_SENTINEL")||text.Contains('\0')||System.Text.RegularExpressions.Regex.IsMatch(text,@"-----BEGIN [A-Z ]*PRIVATE KEY-----"))
            throw new InitException("Suspicious public commit metadata.",3);
        await SecretScanner.ValidateText(c.Common,text);
    }
    private static async Task ScanPublic(CommitSafety.Context c,string store,string? head)
    {
        if(head is null)return;
        var protectedBlobs=await ProtectedBlobs(c);
        var commits=Lines(await Initialization.Require(store,"rev-list","--max-count=1001",head));
        if(commits.Length>1000)throw new InitException("Public history scan limit exceeded.");
        var seen=new HashSet<string>();int count=0;
        foreach(string commit in commits)
        {
            await ScanMetadata(c,await Initialization.Require(store,"cat-file","commit",commit));
            foreach(var pair in await Initialization.Tree(store,commit))
            {
                if(++count>250000)throw new InitException("Public graph tree limit exceeded.");
                if(c.Policy.IsProtected(pair.Key)||protectedBlobs.Contains(pair.Value.Oid))throw new InitException("Protected content in public graph.",3);
                await SecretScanner.Validate(c.Common,store,pair.Value,seen);
            }
        }
    }

    private static async Task<Dictionary<string,Initialization.Entry>> Reconcile(CommitSafety.Context c,
        Dictionary<string,Initialization.Entry> basis,Dictionary<string,Initialization.Entry> local,
        Dictionary<string,Initialization.Entry> incoming,string publicStore,bool write)
    {
        var result=new Dictionary<string,Initialization.Entry>(StringComparer.Ordinal);
        foreach(string path in basis.Keys.Union(local.Keys).Union(incoming.Keys).Order(StringComparer.Ordinal))
        {
            var b=basis.GetValueOrDefault(path);var l=local.GetValueOrDefault(path);var r=incoming.GetValueOrDefault(path);
            Initialization.Entry? selected;
            if(l==r)selected=l;
            else if(l==b)selected=r;
            else if(r==b)selected=l;
            else
            {
                if(b is null||l is null||r is null)throw new InitException("Conflicting eligible additions/deletions; review required.",5);
                // Native textual three-way merge, in a disposable directory containing only eligible bytes.
                await Initialization.ValidateScratchRoot(c.Root);
                string scratch=Directory.CreateTempSubdirectory("gitpublish-text-merge-").FullName;
                bool retain=false;
                try
                {
                    string left=Path.Combine(scratch,"left"),ancestor=Path.Combine(scratch,"base"),right=Path.Combine(scratch,"right");
                    await WriteBlobFile(c.Root,l.Oid,left);
                    await WriteBlobFile(Pair(c),b.Oid,ancestor);
                    await WriteBlobFile(publicStore,r.Oid,right);
                    var merged=await Git.RunAsync(scratch,"merge-file","-p","--",left,ancestor,right);
                    if(merged.ExitCode!=0)throw new InitException("Conflicting eligible edits; review required.",5);
                    await ScanMetadata(c,merged.Output);
                    if(Encoding.UTF8.GetByteCount(merged.Output)>4*1024*1024||merged.Output.TrimStart('\uFEFF').StartsWith("version https://git-lfs.github.com/spec/v1",StringComparison.Ordinal))throw new InitException("Unsupported merged LFS pointer.",3);
                    var hash=await Git.RunInputAsync(c.Root,merged.Output,write?["hash-object","-w","--stdin"]:["hash-object","--stdin"]);
                    if(hash.ExitCode!=0||!CommitSafety.Oid(Git.WithoutFinalLf(hash.Output)))throw new InitException("Cannot hash reconciled text.");
                    selected=new("100644",Git.WithoutFinalLf(hash.Output));
                }
                catch(GitTerminationException){retain=true;throw;}
                finally{if(!retain)Initialization.DeleteOwned(scratch);}
            }
            if(selected is not null)result.Add(path,selected);
        }
        return result;
    }
    private static async Task WriteBlobFile(string repo,string oid,string file)
    {
        string data=await Initialization.Blob(repo,oid,stripBom:false);
        var hash=await Git.RunInputAsync(repo,data,"hash-object","--stdin");
        if(hash.ExitCode!=0||Git.WithoutFinalLf(hash.Output)!=oid)throw new InitException("Blob cannot be round-tripped losslessly.",3);
        File.WriteAllText(file,data,new UTF8Encoding(false));
    }
    private static async Task CopyBlob(string from,string to,string oid)
    {
        string data=await Initialization.Blob(from,oid,stripBom:false);
        var hash=await Git.RunInputAsync(to,data,"hash-object","-w","--stdin");
        if(hash.ExitCode!=0||Git.WithoutFinalLf(hash.Output)!=oid)throw new InitException("Blob cannot be transferred losslessly.",3);
    }
    private static void ValidatePaths(IEnumerable<string> paths)
    {
        var folded=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        var files=new HashSet<string>(paths,StringComparer.OrdinalIgnoreCase);
        foreach(string path in paths)
        {
            PublicationPolicy.ValidatePath(path);
            string prefix="";
            var segments=path.Split('/');
            for(int i=0;i<segments.Length;i++)
            {
                prefix=prefix.Length==0?segments[i]:prefix+"/"+segments[i];
                if(folded.TryGetValue(prefix,out var prior)&&prior!=prefix||i<segments.Length-1&&files.Contains(prefix))throw new InitException("Path or case collision in reconciled tree.",5);
                folded[prefix]=prefix;
            }
        }
    }
    private static async Task<string> BuildTree(string repo,Dictionary<string,Initialization.Entry> entries)
    {
        ValidatePaths(entries.Keys);
        async Task<string> Build(IEnumerable<KeyValuePair<string,Initialization.Entry>> subset)
        {
            var groups=subset.GroupBy(x=>x.Key.Split('/')[0],StringComparer.Ordinal);
            var data=new StringBuilder();
            foreach(var group in groups)
            {
                var files=group.ToList();
                if(files.Count==1&&!files[0].Key.Contains('/'))data.Append("100644 blob ").Append(files[0].Value.Oid).Append('\t').Append(group.Key).Append('\0');
                else
                {
                    string child=await Build(files.Select(x=>new KeyValuePair<string,Initialization.Entry>(x.Key[(x.Key.IndexOf('/')+1)..],x.Value)));
                    data.Append("040000 tree ").Append(child).Append('\t').Append(group.Key).Append('\0');
                }
            }
            var tree=await Git.RunInputAsync(repo,data.ToString(),"mktree","-z");
            if(tree.ExitCode!=0||!CommitSafety.Oid(Git.WithoutFinalLf(tree.Output)))throw new InitException("Cannot construct Git tree.",7);
            return Git.WithoutFinalLf(tree.Output);
        }
        return await Build(entries);
    }
    internal static async Task<bool> ValidateReceipt(CommitSafety.Context c,Receipt r,HashSet<string> knownPublic)
    {
        if(!knownPublic.Contains(r.PublicCommit)||r.Base is not null&&!knownPublic.Contains(r.Base))return false;
        if(r.Base is not null&&(await Git.RunAsync(Pair(c),"merge-base","--is-ancestor",r.Base,r.PublicCommit)).ExitCode!=0)return false;
        string parents=await Initialization.Read(c.Root,"rev-list","--parents","-n","1",r.Merge);
        if(parents!=r.Merge+" "+r.PrivateParent+" "+r.PublicCommit)return false;
        var first=await Initialization.Tree(c.Root,r.PrivateParent);
        var basis=r.Base is null?new Dictionary<string,Initialization.Entry>(StringComparer.Ordinal):await Initialization.Tree(Pair(c),r.Base);
        var incoming=await Initialization.Tree(Pair(c),r.PublicCommit);
        var expected=Combine(c,first,await Reconcile(c,basis,Eligible(c,first),incoming,Pair(c),false));
        var actual=await Initialization.Tree(c.Root,r.Merge);
        return Changed(expected,actual).Count==0;
    }
    private static void WriteNew<T>(string path,T value)
    {
        using var file=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None);
        JsonSerializer.Serialize(file,value,Json);file.Flush(true);
    }
    private static void WriteAtomic<T>(string path,T value)
    {
        string temp=path+"."+Guid.NewGuid().ToString("N");WriteNew(temp,value);File.Move(temp,path,true);
    }
}
