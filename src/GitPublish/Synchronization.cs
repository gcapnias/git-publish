using System.Text;
using System.Text.Json;

internal static class Synchronization
{
    internal sealed record Receipt(string Merge,string PrivateParent,string PublicCommit,string? Base,string? Operation=null);
    internal sealed record Checkpoint(string? PublicHead,List<Receipt> Receipts);
    private sealed record Plan(string PlanId,string Operation,string PrivateHead,string? PublicHead,string? RemoteHead,
        string? NotesHead,int ChangedFiles,List<string> ChangedPaths,bool CanApply,bool NoChange,bool Applied,bool PendingPublication,string? CanonicalCommit,string? IntegrationCommit);
    private sealed record Preparation(int Schema,string Id,string Operation,string PrivateHead,string? PublicHead,string? Remote,
        string? Notes,string Canonical,string Integration,string NextNotes,string Checkpoint,string Config,string Scanner,
        string OriginId,string UpstreamId,string Policy);
    private static readonly JsonSerializerOptions Json=new(){PropertyNamingPolicy=JsonNamingPolicy.CamelCase,PropertyNameCaseInsensitive=true,WriteIndented=true};
    private static string Meta(CommitSafety.Context c,string name)=>Path.Combine(c.Common,"gitpublish",name);
    internal static string Pair(CommitSafety.Context c)=>Meta(c,"public");
    private static string RefName(CommitSafety.Context c)=>"refs/heads/"+c.State.Branch;
    private static string Zero(string oid)=>new('0',oid.Length);
    private static string[] Lines(string s)=>s.Split('\n',StringSplitOptions.RemoveEmptyEntries|StringSplitOptions.TrimEntries);
    private static void Print(object value,bool json)=>Console.WriteLine(JsonSerializer.Serialize(value,new JsonSerializerOptions(Json){WriteIndented=!json}));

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
            if(!CommitSafety.Oid(r.Merge)||!CommitSafety.Oid(r.PrivateParent)||!CommitSafety.Oid(r.PublicCommit)||r.Base!=prior||!merges.Add(r.Merge))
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
                    case "--repo" when !repo&&i+1<args.Length:root=args[++i];repo=true;break;
                    case "--json" when !jsonGiven:jsonGiven=true;break;
                    case "--dry-run" when !preview:preview=true;break;
                    case "--approve" when approve is null&&i+1<args.Length:approve=args[++i];break;
                    case "--message" when cmd=="release"&&!messageGiven&&i+1<args.Length:message=args[++i];messageGiven=true;break;
                    default:throw new InitException("Invalid synchronization arguments.",2);
                }
            if(cmd=="status")
            {
                if(preview||approve is not null||messageGiven)throw new InitException("Invalid status arguments.",2);
                var status=await CommitSafety.Open(root,true);
                var s=Load(status);
                Print(new {ok=true,branch=status.Branch,privateHead=status.Head,publicHead=s.PublicHead,
                    integrationCount=s.Receipts.Count,incomplete=File.Exists(Meta(status,"sync.pending.json"))||File.Exists(Meta(status,"publication.json")),
                    publicationInterrupted=File.Exists(Meta(status,"publication.json")),publicationReady=false},json);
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
            string? remote=await Initialization.Probe(pair,url,c.State.Branch);
            if(cmd=="release"&&remote!=checkpoint.PublicHead)
                throw new InitException("Upstream differs from the accepted checkpoint. Import first or resolve pending publication.");
            if(cmd=="import"&&checkpoint.PublicHead is not null&&remote is null)
                throw new InitException("Upstream branch disappeared; review required.");
            string? notes=await CommitSafety.Ref(c.Root,"refs/notes/gitpublish");
            string scratch=Directory.CreateTempSubdirectory("gitpublish-sync-").FullName;

            try
            {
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
                foreach(var e in eligible.Values)
                {
                    if(protectedBlobs.Contains(e.Oid))throw new InitException("Eligible content duplicates a protected blob.",3);
                    await SecretScanner.Validate(c.Common,c.Root,e);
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
                _=await CommitSafety.Open(root);
                await Recheck(c,checkpoint,url,remote,notes);
                string canonical;
                if(cmd=="release")
                {
                    foreach(var e in eligible.Values.Distinct())
                        await CopyBlob(c.Root,isolated,e.Oid);
                    string publicTree=await BuildTree(isolated,target);
                    var argsCommit=new List<string>{"-c","user.name=GitPublish","-c","user.email=release@gitpublish.invalid",
                        "commit-tree",publicTree,"--no-gpg-sign","-F","-"};
                    if(remote is not null)argsCommit.AddRange(["-p",remote]);
                    var r=await Git.RunInputAsync(isolated,message+"\n",argsCommit.ToArray());
                    if(r.ExitCode!=0||!CommitSafety.Oid(r.Output.Trim()))throw new InitException("Cannot create canonical release.",7);
                    canonical=r.Output.Trim();
                    await Initialization.Require(isolated,"update-ref",RefName(c),canonical,remote??Zero(canonical));
                    await ScanPublic(c,isolated,canonical);
                }
                else canonical=remote!;
                // Prepare exact objects in both stores without changing their working refs.
                await Recheck(c,checkpoint,url,remote,notes);
                await Initialization.Require(c.Root,"fetch","--no-tags","--no-write-fetch-head","--",isolated,RefName(c));
                if(await Initialization.Read(c.Root,"rev-parse",canonical+"^{commit}")!=canonical)
                    throw new InitException("Canonical object transfer failed.",6);
                if(cmd=="import")
                {
                    var materialized=await Reconcile(c,baseline,eligible,incoming,isolated,true);
                    if(Changed(target,materialized).Count!=0)throw new InitException("Reconciled tree changed after approval.",6);
                    integrated=Combine(c,privateTree,materialized);
                }
                string tree=await BuildTree(c.Root,integrated);
                string integration=await Initialization.Read(c.Root,"commit-tree",tree,"-p",c.Head,"-p",canonical,"--no-gpg-sign","-m","GitPublish private integration");
                string nextNotes=await CommitSafety.PrepareNote(c,notes,integration);
                await Initialization.Require(pair,"fetch","--no-tags","--no-write-fetch-head","--",isolated,RefName(c));
                await Recheck(c,checkpoint,url,remote,notes);
                var preparation=new Preparation(1,id,cmd,c.Head,checkpoint.PublicHead,remote,notes,canonical,integration,nextNotes,
                    CheckpointHash(checkpoint),ConfigHash(c),ScannerHash(c),
                    await RemoteId(c,c.Origin),await RemoteId(c,url),c.Policy.Fingerprint);
                // Pin each exact object before publishing the local journal. No working ref has moved.
                await Pin(c.Root,preparation,"integration",integration);
                await Pin(c.Root,preparation,"notes",nextNotes);
                await Pin(pair,preparation,"public",canonical);
                WriteAtomic(Meta(c,"sync.pending.json"),preparation,false);
                await FinishPreparation(c,preparation,true);
                Print(plan with {Applied=true,PendingPublication=cmd=="release",CanonicalCommit=canonical,IntegrationCommit=integration,PublicHead=canonical},json);
                return 0;
            }
            finally{Initialization.DeleteOwned(scratch);}
        }
        catch(InitException ex){Print(new {ok=false,publicationReady=false,error=ex.Message},json);return ex.ExitCode;}
        catch(Exception ex) when(ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException or JsonException or InvalidOperationException)
        {Print(new {ok=false,publicationReady=false,error="Synchronization stopped; inspect local status and preserve any recovery intent."},json);return 4;}
    }

    private static string CheckpointHash(Checkpoint c)=>Initialization.Hash(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(c,Json)));
    private static string ConfigHash(CommitSafety.Context c)=>Initialization.Hash(File.ReadAllBytes(Path.Combine(c.Common,"config")));
    private static string ScannerHash(CommitSafety.Context c)=>File.Exists(Meta(c,"scanner.json"))?Initialization.Hash(File.ReadAllBytes(Meta(c,"scanner.json"))):"";
    private static async Task<string> RemoteId(CommitSafety.Context c,string url)=>Initialization.Hash(Encoding.UTF8.GetBytes(await Initialization.NormalizeRemote(c.Root,url)));
    private static string PinName(Preparation p,string kind)=>"refs/gitpublish/preparation/"+p.Integration+"/"+kind;
    private static async Task Pin(string repo,Preparation p,string kind,string oid)
    {
        string name=PinName(p,kind);
        if(await CommitSafety.Ref(repo,name)!=oid)await Initialization.Require(repo,"update-ref",name,oid,Zero(oid));
    }
    private static Preparation LoadPreparation(CommitSafety.Context c)
    {
        var p=JsonSerializer.Deserialize<Preparation>(File.ReadAllText(Meta(c,"sync.pending.json")),Json)
            ??throw new InitException("Invalid preparation journal.",6);
        if(p.Schema!=1||p.Operation is not ("release" or "import")||
            new[]{p.PrivateHead,p.Canonical,p.Integration,p.NextNotes}.Any(x=>x is null||!CommitSafety.Oid(x))||
            new[]{p.PublicHead,p.Remote,p.Notes}.Any(x=>x is not null&&!CommitSafety.Oid(x)))
            throw new InitException("Unsupported/invalid preparation journal; preserve for review.",6);
        return p;
    }
    private static async Task<string> PreparationStage(CommitSafety.Context c,Preparation p)
    {
        string? head=await CommitSafety.Ref(c.Root,"HEAD"), notes=await CommitSafety.Ref(c.Root,"refs/notes/gitpublish"), pub=await CommitSafety.Ref(Pair(c),"HEAD");
        var checkpoint=Load(c);
        bool original=CheckpointHash(checkpoint)==p.Checkpoint;
        bool completed=checkpoint.PublicHead==p.Canonical&&checkpoint.Receipts.LastOrDefault()==new Receipt(p.Integration,p.PrivateHead,p.Canonical,p.PublicHead,p.Operation)&&
            CheckpointHash(new Checkpoint(p.PublicHead,checkpoint.Receipts.Take(checkpoint.Receipts.Count-1).ToList()))==p.Checkpoint;
        if(head==p.PrivateHead&&notes==p.Notes&&pub==p.PublicHead&&original)return "prepared";
        if(head==p.Integration&&notes==p.Notes&&pub==p.PublicHead&&original)return "integrated";
        if(head==p.Integration&&notes==p.NextNotes&&pub==p.Canonical&&completed)return "complete";
        if(head==p.Integration&&notes==p.NextNotes&&pub==p.Canonical&&original)return "paired";
        if(head==p.Integration&&notes==p.NextNotes&&pub==p.PublicHead&&original)return "noted";
        throw new InitException("Unexpected local preparation refs; preserve journal and working tree.",6);
    }
    private static async Task FinishPreparation(CommitSafety.Context c,Preparation p,bool apply)
    {
        string pair=Pair(c),url=await PublicUrl(c);
        await Clean(c);
        if(p.Policy!=c.Policy.Fingerprint||p.Config!=ConfigHash(c)||p.Scanner!=ScannerHash(c)||
            p.OriginId!=await RemoteId(c,c.Origin)||p.UpstreamId!=await RemoteId(c,url)||
            await Initialization.Probe(pair,url,c.State.Branch)!=p.Remote)
            throw new InitException("Preparation identity, policy, scanner or upstream changed.",6);
        if(await CommitSafety.Ref(c.Root,PinName(p,"integration"))!=p.Integration||
            await CommitSafety.Ref(c.Root,PinName(p,"notes"))!=p.NextNotes||
            await CommitSafety.Ref(pair,PinName(p,"public"))!=p.Canonical)
            throw new InitException("Preparation objects are not pinned as expected.",6);
        var known=Lines(await Initialization.Require(pair,"rev-list",p.Canonical)).ToHashSet(StringComparer.Ordinal);
        var receipt=new Receipt(p.Integration,p.PrivateHead,p.Canonical,p.PublicHead,p.Operation);
        if(!await ValidateReceipt(c,receipt,known))throw new InitException("Prepared integration tree or parents differ.",6);
        if(p.Operation=="release")
        {
            if(p.Remote!=p.PublicHead||await Initialization.Read(pair,"rev-list","--parents","-n","1",p.Canonical)!=p.Canonical+(p.PublicHead is null?"":" "+p.PublicHead)||
                Changed(Eligible(c,await Initialization.Tree(c.Root,p.PrivateHead)),await Initialization.Tree(pair,p.Canonical)).Count!=0)
                throw new InitException("Release snapshot does not match approval.",6);
        }
        else if(p.Remote!=p.Canonical)throw new InitException("Import SHA changed.",6);
        await ScanPublic(c with {Head=p.Integration},pair,p.Canonical);
        var oldNotes=await CommitSafety.ReadNotes(c,p.Notes);
        var next=await CommitSafety.ReadNotes(c,p.NextNotes);
        if(next.Count!=oldNotes.Count+1||!next.TryGetValue(p.Integration,out string? marked)||await Initialization.Blob(c.Root,marked)!="Private\n"||
            oldNotes.Any(x=>!next.TryGetValue(x.Key,out var value)||value!=x.Value)||
            await Initialization.Read(c.Root,"rev-list","--parents","-n","1",p.NextNotes)!=p.NextNotes+(p.Notes is null?"":" "+p.Notes))
            throw new InitException("Prepared notes do not preserve prior notes.",6);
        while(true)
        {
            c=await CommitSafety.Open(c.Root,true);await Clean(c);
            if(p.Config!=ConfigHash(c)||p.Scanner!=ScannerHash(c)||p.Policy!=c.Policy.Fingerprint||
                p.OriginId!=await RemoteId(c,c.Origin)||p.UpstreamId!=await RemoteId(c,await PublicUrl(c)))
                throw new InitException("Preparation configuration changed during recovery.",6);
            if(await Initialization.Probe(pair,url,c.State.Branch)!=p.Remote)throw new InitException("Upstream changed during preparation.",6);
            string stage=await PreparationStage(c,p);
            if(!apply){Print(new{ok=true,incomplete=true,kind="preparation",stage,canonicalCommit=p.Canonical,integrationCommit=p.Integration},true);return;}
            switch(stage)
            {
                case "prepared":
                    string emptyHooks=Path.Combine(c.Common,"gitpublish","preparation-empty-hooks");
                    Directory.CreateDirectory(emptyHooks);
                    if((File.GetAttributes(emptyHooks)&FileAttributes.ReparsePoint)!=0||Directory.EnumerateFileSystemEntries(emptyHooks).Any())
                        throw new InitException("Controlled merge hook directory is not empty.",6);
                    await Initialization.Require(c.Root,"-c","core.hooksPath="+emptyHooks,
                        "-c","filter.lfs.process=","-c","filter.lfs.clean=","-c","filter.lfs.smudge=","-c","filter.lfs.required=false",
                        "merge","--ff-only","--no-overwrite-ignore",p.Integration);
                    break;
                case "integrated":
                    await Initialization.Require(c.Root,"update-ref","refs/notes/gitpublish",p.NextNotes,p.Notes??Zero(p.NextNotes));break;
                case "noted":
                    await Initialization.Require(pair,"update-ref",RefName(c),p.Canonical,p.PublicHead??Zero(p.Canonical));break;
                case "paired":
                    var old=Load(c);WriteAtomic(Meta(c,"sync.json"),new Checkpoint(p.Canonical,[..old.Receipts,receipt]));break;
                case "complete":
                    if(!(await CommitSafety.Verify(c,false)).Ok)throw new InitException("Post-integration verification failed; preserve recovery intent.",6);
                    File.Delete(Meta(c,"sync.pending.json"));
                    await Git.RunAsync(c.Root,"update-ref","-d",PinName(p,"integration"),p.Integration);
                    await Git.RunAsync(c.Root,"update-ref","-d",PinName(p,"notes"),p.NextNotes);
                    await Git.RunAsync(pair,"update-ref","-d",PinName(p,"public"),p.Canonical);
                    return;
            }
        }
    }
    internal static async Task RecoverPreparation(CommitSafety.Context c,bool resume,bool json)
    {
        if(resume)
        {
            using var opLock=new FileStream(Meta(c,"sync.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None);
            c=await CommitSafety.Open(c.Root,true);
            var p=LoadPreparation(c);await FinishPreparation(c,p,true);
            Print(new{ok=true,applied=true,kind="preparation",canonicalCommit=p.Canonical,integrationCommit=p.Integration},json);
        }
        else await FinishPreparation(c,LoadPreparation(c),false);
    }

    internal static async Task Clean(CommitSafety.Context c)
    {
        if(c.Branch!=c.State.Branch)throw new InitException("M3 synchronization is limited to the initialized branch.");
        if((await Initialization.Read(c.Root,"status","--porcelain=v1","--untracked-files=all","--ignore-submodules=none")).Length!=0)
            throw new InitException("Synchronization requires a clean working tree.");
        foreach(string marker in new[]{"MERGE_HEAD","CHERRY_PICK_HEAD","REVERT_HEAD","rebase-merge","rebase-apply","sequencer","BISECT_LOG"})
            if(File.Exists(Path.Combine(c.GitDir,marker))||Directory.Exists(Path.Combine(c.GitDir,marker)))
                throw new InitException("Git operation in progress.");
        var result=await Git.RunAsync(c.Root,"config","--get-regexp","^(filter\\..*\\.(clean|smudge|process)|merge\\..*\\.driver)$");
        if(result.ExitCode!=1&&(result.ExitCode!=0||Lines(result.Output).Any(line=>!line.StartsWith("filter.lfs.",StringComparison.Ordinal))))
            throw new InitException("External filters or merge drivers require review.");
    }
    internal static async Task<string> PublicUrl(CommitSafety.Context c)
    {
        string pair=Pair(c);
        await Initialization.ValidateIsolation(pair);
        string url=await Initialization.ReadSingle(c.Root,"remote","get-url","--all","upstream");
        string normalized=await Initialization.NormalizeRemote(c.Root,url);
        if(Initialization.RemoteEquals(normalized,await Initialization.NormalizeRemote(c.Root,c.Origin))||
            await Initialization.ReadSingle(pair,"remote","get-url","--all","upstream")!=url||
            await Initialization.ReadSingle(pair,"remote","get-url","--push","--all","upstream")!=url)
            throw new InitException("Public destination identity mismatch.",3);
        if(await Initialization.Read(pair,"symbolic-ref","--quiet","HEAD")!=RefName(c))
            throw new InitException("Paired branch changed.");
        var custom=await Git.RunAsync(pair,"config","--get-regexp","^(core\\.hookspath|url\\..*\\.(insteadof|pushinsteadof)|include.*\\.path|filter\\..*\\.(clean|smudge|process)|merge\\..*\\.driver)$");
        if(custom.ExitCode!=1&&(custom.ExitCode!=0||Lines(custom.Output).Any(line=>!line.StartsWith("filter.lfs.",StringComparison.Ordinal))))throw new InitException("Unexpected public configuration.");
        if(await Initialization.Read(pair,"rev-parse","--show-object-format")!=await Initialization.Read(c.Root,"rev-parse","--show-object-format"))throw new InitException("Paired object format differs.");
        return url;
    }
    private static async Task Recheck(CommitSafety.Context c,Checkpoint s,string url,string? remote,string? notes)
    {
        await Clean(c);
        var now=await CommitSafety.Open(c.Root,true);
        if(now.Head!=c.Head||now.Branch!=c.Branch||await PublicUrl(now)!=url||
            await CommitSafety.Ref(Pair(c),"HEAD")!=s.PublicHead||await CommitSafety.Ref(c.Root,"refs/notes/gitpublish")!=notes||
            await Initialization.Probe(Pair(c),url,c.State.Branch)!=remote)
            throw new InitException("Repository, notes or upstream changed; rerun preview.");
    }
    private static async Task ClonePublic(CommitSafety.Context c,string scratch,string isolated,string url,string? remote)
    {
        if(remote is null)
        {
            Directory.CreateDirectory(isolated);
            string format=await Initialization.Read(c.Root,"rev-parse","--show-object-format");
            await Initialization.Require(isolated,"init","--template=","--object-format="+format,"--initial-branch",c.State.Branch);
            await Initialization.Require(isolated,"remote","add","upstream",url);
        }
        else await Initialization.Require(scratch,"clone","--no-checkout","--no-local","--no-tags","--single-branch","--branch",c.State.Branch,"--origin","upstream","--template=","--",url,isolated);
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
        var commits=Lines(await Initialization.Require(c.Root,"rev-list",c.State.PrivateHead+".."+c.Head));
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
    internal static async Task ScanPublic(CommitSafety.Context c,string store,string? head)
    {
        if(head is null)return;
        var protectedBlobs=await ProtectedBlobs(c);
        var commits=Lines(await Initialization.Require(store,"rev-list",head));
        if(commits.Length>1000)throw new InitException("Public history scan limit exceeded.");
        var seen=new HashSet<string>();int count=0;
        foreach(string commit in commits)
        {
            await ScanMetadata(c,await Initialization.Require(store,"cat-file","commit",commit));
            foreach(var pair in await Initialization.Tree(store,commit))
            {
                if(++count>250000)throw new InitException("Public graph tree limit exceeded.");
                if(c.Policy.IsProtected(pair.Key)||protectedBlobs.Contains(pair.Value.Oid))throw new InitException("Protected content in public graph.",3);
                if(seen.Add(pair.Value.Oid))await SecretScanner.Validate(c.Common,store,pair.Value);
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
                string scratch=Directory.CreateTempSubdirectory("gitpublish-text-merge-").FullName;
                try
                {
                    string left=Path.Combine(scratch,"left"),ancestor=Path.Combine(scratch,"base"),right=Path.Combine(scratch,"right");
                    await WriteBlobFile(c.Root,l.Oid,left);
                    await WriteBlobFile(Pair(c),b.Oid,ancestor);
                    await WriteBlobFile(publicStore,r.Oid,right);
                    var merged=await Git.RunAsync(scratch,"merge-file","-p","--",left,ancestor,right);
                    if(merged.ExitCode!=0)throw new InitException("Conflicting eligible edits; review required.",5);
                    await ScanMetadata(c,merged.Output);
                    if(Encoding.UTF8.GetByteCount(merged.Output)>4*1024*1024||merged.Output.StartsWith("version https://git-lfs.github.com/spec/v1"))throw new InitException("Unsupported merged LFS pointer.",3);
                    var hash=await Git.RunInputAsync(c.Root,merged.Output,write?["hash-object","-w","--stdin"]:["hash-object","--stdin"]);
                    if(hash.ExitCode!=0||!CommitSafety.Oid(hash.Output.Trim()))throw new InitException("Cannot hash reconciled text.");
                    selected=new("100644",hash.Output.Trim());
                }
                finally{Initialization.DeleteOwned(scratch);}
            }
            if(selected is not null)result.Add(path,selected);
        }
        return result;
    }
    private static async Task WriteBlobFile(string repo,string oid,string file)
    {
        string data=await Initialization.Blob(repo,oid);
        var hash=await Git.RunInputAsync(repo,data,"hash-object","--stdin");
        if(hash.ExitCode!=0||hash.Output.Trim()!=oid)throw new InitException("Blob cannot be round-tripped losslessly.",3);
        File.WriteAllText(file,data,new UTF8Encoding(false));
    }
    private static async Task CopyBlob(string from,string to,string oid)
    {
        string data=await Initialization.Blob(from,oid);
        var hash=await Git.RunInputAsync(to,data,"hash-object","-w","--stdin");
        if(hash.ExitCode!=0||hash.Output.Trim()!=oid)throw new InitException("Blob cannot be transferred losslessly.",3);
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
            if(tree.ExitCode!=0||!CommitSafety.Oid(tree.Output.Trim()))throw new InitException("Cannot construct Git tree.",7);
            return tree.Output.Trim();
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
    private static void WriteAtomic<T>(string path,T value,bool replace=true)
    {
        string temp=path+"."+Guid.NewGuid().ToString("N");WriteNew(temp,value);File.Move(temp,path,replace);
    }
}
