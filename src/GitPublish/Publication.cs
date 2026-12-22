using System.Text;
using System.Text.Json;

internal static class Publication
{
    private const string Notes = "refs/notes/gitpublish";
    // One claim serializes all releases to the initialized repository pair.
    private const string State = "refs/heads/gitpublish-state";
    private static readonly JsonSerializerOptions Json = new(){PropertyNamingPolicy=JsonNamingPolicy.CamelCase,PropertyNameCaseInsensitive=true};
    private sealed record Refs(string? Corporate,string? Notes,string? Public,string? State);
    private sealed record Plan(int Schema,string Branch,string OriginId,string UpstreamId,string Policy,string Scanner,
        Refs Before,string Corporate,string Notes,string Public,string Tree);
    private sealed record StateRecord(int Schema,string Operation,string Owner,string Stage,Plan Plan);
    private sealed record Journal(int Schema,string Operation,string Owner,Plan Plan,string Claim,string PrivatePushed,string Complete);
    private static string PathFor(CommitSafety.Context c)=>Path.Combine(c.Common,"gitpublish","publication.json");
    private static string Pin(Journal j)=>"refs/gitpublish/publication/"+j.Complete;
    private static string Branch(CommitSafety.Context c)=>"refs/heads/"+c.State.Branch;
    private static string Hash(string value)=>Initialization.Hash(Encoding.UTF8.GetBytes(value));
    private static string Id(Plan p)=>Hash(JsonSerializer.Serialize(p,Json));
    private static void Print(object value,bool json)=>Console.WriteLine(JsonSerializer.Serialize(value,new JsonSerializerOptions(Json){WriteIndented=!json}));
    private static InitException Stop(string message)=>new(message,6);
    private static async Task<string?> Probe(string root,string remote,string name)
    {
        var result=await Git.RunAsync(root,"ls-remote","--refs","--",remote,name);
        if(result.ExitCode!=0)throw Stop("Cannot inspect remote ref; recovery may be required.");
        string line=result.Output.Trim();
        if(line.Length==0)return null;
        var f=line.Split('\t');
        if(f.Length!=2||f[1]!=name||!CommitSafety.Oid(f[0]))throw Stop("Unexpected remote ref response.");
        return f[0];
    }
    private static async Task<Refs> Observe(CommitSafety.Context c)
    {
        string pair=Synchronization.Pair(c);
        await Synchronization.PublicUrl(c);
        return new(await Probe(c.Root,"origin",Branch(c)),await Probe(c.Root,"origin",Notes),
            await Probe(pair,"upstream",Branch(c)),await Probe(c.Root,"origin",State));
    }
    private static async Task FastForward(string repo,string? old,string next)
    {
        if(!CommitSafety.Oid(next)||old is not null&&(!CommitSafety.Oid(old)||
            (await Git.RunAsync(repo,"merge-base","--is-ancestor",old,next)).ExitCode!=0))
            throw Stop("Expected ref is not a known ancestor; fetch/review without rewriting history.");
    }
    private static string Scanner(CommitSafety.Context c)
    {
        string file=Path.Combine(c.Common,"gitpublish","scanner.json");
        return File.Exists(file)?Initialization.Hash(File.ReadAllBytes(file)):"";
    }
    private static async Task<Plan> LocalPlan(CommitSafety.Context c,Refs before)
    {
        await Synchronization.Clean(c);
        if(c.State.Branch=="gitpublish-state")throw Stop("Reserved publication branch.");
        string url=await Synchronization.PublicUrl(c);
        if(!(await CommitSafety.Verify(c,false)).Ok)throw Stop("Corporate verification failed.");
        var checkpoint=Synchronization.Load(c);
        var receipt=checkpoint.Receipts.LastOrDefault()??throw Stop("Prepare a release first.");
        if(receipt.Operation!="release"||receipt.Merge!=c.Head||checkpoint.PublicHead!=receipt.PublicCommit||
            await CommitSafety.Ref(Synchronization.Pair(c),"HEAD")!=receipt.PublicCommit)
            throw Stop("Current HEAD is not the prepared integration; review local checkpoint.");
        // A planned release must be a single canonical step over the observed prior upstream tip.
        string pair=Synchronization.Pair(c);
        string parents=await Initialization.Read(pair,"rev-list","--parents","-n","1",receipt.PublicCommit);
        if(before.Public!=receipt.Base||parents!=receipt.PublicCommit+(receipt.Base is null?"":" "+receipt.Base))
            throw Stop("Upstream changed or no unpublished canonical release exists.");
        // Prove the release snapshot equals the eligible private tree, not an import with unresolved local work.
        var eligible=(await Initialization.Tree(c.Root,c.Head)).Where(x=>!c.Policy.IsProtected(x.Key)).ToDictionary(x=>x.Key,x=>x.Value,StringComparer.Ordinal);
        var published=await Initialization.Tree(pair,receipt.PublicCommit);
        if(eligible.Count!=published.Count||eligible.Any(x=>!published.TryGetValue(x.Key,out var v)||v!=x.Value))
            throw Stop("Prepared release does not match the eligible private tree.");
        await Synchronization.ScanPublic(c,pair,receipt.PublicCommit);
        string note=await CommitSafety.Ref(c.Root,Notes)??throw Stop("Private integration note is missing.");
        await FastForward(c.Root,before.Corporate,c.Head);
        await FastForward(c.Root,before.Notes,note);
        await FastForward(pair,before.Public,receipt.PublicCommit);
        var outgoing=await CommitSafety.ReadNotes(c,note);
        foreach(string value in outgoing.Values.Distinct())
            if(await Initialization.Blob(c.Root,value)!="Private\n")throw Stop("Noncanonical private note.");
        foreach(var old in await CommitSafety.ReadNotes(c,before.Notes))
            if(!outgoing.TryGetValue(old.Key,out string? value)||value!=old.Value)throw Stop("Notes would be lost or modified.");
        return new(1,c.State.Branch,Hash(await Initialization.NormalizeRemote(c.Root,c.Origin)),
            Hash(await Initialization.NormalizeRemote(c.Root,url)),c.Policy.Fingerprint,Scanner(c),before,
            c.Head,note,receipt.PublicCommit,await Initialization.Read(pair,"rev-parse",receipt.PublicCommit+"^{tree}"));
    }
    private static async Task<StateRecord> ReadState(CommitSafety.Context c,string oid)
    {
        if(!CommitSafety.Oid(oid))throw Stop("Invalid state object.");
        var tree=await Initialization.Tree(c.Root,oid);
        if(tree.Count!=1||!tree.TryGetValue("state.json",out var entry)||entry.Mode!="100644")throw Stop("Invalid private state tree.");
        var record=JsonSerializer.Deserialize<StateRecord>(await Initialization.Blob(c.Root,entry.Oid),Json)??throw Stop("Invalid private state.");
        if(record.Schema!=1||record.Plan is null||record.Plan.Before is null||record.Plan.Schema!=1||record.Operation!=Id(record.Plan)||!Guid.TryParseExact(record.Owner,"N",out _)||
            record.Stage is not ("claimed" or "private-pushed" or "complete"))
            throw Stop("Invalid private state record.");
        return record;
    }
    private static async Task FetchState(CommitSafety.Context c,string oid)
    {
        // Fetch by private state ref, never into public object storage; do not update tracking refs.
        await Initialization.Require(c.Root,"fetch","--no-tags","--no-write-fetch-head","--refmap=","origin",State);
        if(await Probe(c.Root,"origin",State)!=oid)throw Stop("Private state changed during fetch.");
    }
    internal static async Task GuardNativePush(CommitSafety.Context c)
    {
        string? oid=await Probe(c.Root,"origin",State);
        if(oid is null)return;
        await FetchState(c,oid);
        if((await ReadState(c,oid)).Stage!="complete")throw Stop("A remote publication claim is active; wait for its owner to recover.");
    }
    private static async Task<string> MakeState(CommitSafety.Context c,Plan p,string owner,string stage,string? parent)
    {
        string json=JsonSerializer.Serialize(new StateRecord(1,Id(p),owner,stage,p),Json)+"\n";
        var blob=await Git.RunInputAsync(c.Root,json,"hash-object","-w","--stdin");
        if(blob.ExitCode!=0||!CommitSafety.Oid(blob.Output.Trim()))throw Stop("Cannot create private state blob.");
        var tree=await Git.RunInputAsync(c.Root,"100644 blob "+blob.Output.Trim()+"\tstate.json\n","mktree");
        if(tree.ExitCode!=0||!CommitSafety.Oid(tree.Output.Trim()))throw Stop("Cannot create private state tree.");
        var args=new List<string>{"-c","user.name=GitPublish","-c","user.email=state@gitpublish.invalid","commit-tree",tree.Output.Trim(),"--no-gpg-sign","-m","GitPublish "+stage};
        if(parent is not null)args.AddRange(["-p",parent]);
        string sha=await Initialization.Read(c.Root,args.ToArray());
        if(!CommitSafety.Oid(sha))throw Stop("Cannot create private state commit.");
        return sha;
    }
    private static void Persist(string path,Journal j)
    {
        // Atomic rename after flushing the complete write-ahead record. No remote writes before this.
        string tmp=path+"."+Guid.NewGuid().ToString("N");
        using(var file=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None))
        {
            if(!OperatingSystem.IsWindows())File.SetUnixFileMode(tmp,UnixFileMode.UserRead|UnixFileMode.UserWrite);
            JsonSerializer.Serialize(file,j,Json);file.Flush(true);
        }
        File.Move(tmp,path);
    }
    private static Journal Load(string path)
    {
        if(!File.Exists(path))throw Stop("No local publication journal.");
        var j=JsonSerializer.Deserialize<Journal>(File.ReadAllText(path),Json)??throw Stop("Invalid publication journal.");
        if(j.Schema!=1||j.Plan is null||j.Plan.Before is null||j.Plan.Schema!=1||j.Operation!=Id(j.Plan)||!Guid.TryParseExact(j.Owner,"N",out _)||
            new[]{j.Claim,j.PrivatePushed,j.Complete,j.Plan.Corporate,j.Plan.Notes,j.Plan.Public,j.Plan.Tree}.Any(x=>x is null||!CommitSafety.Oid(x)))
            throw Stop("Invalid publication journal.");
        return j;
    }
    private static async Task ValidateJournal(CommitSafety.Context c,Journal j)
    {
        if(await LocalPlan(c,j.Plan.Before)!=j.Plan)throw Stop("Local plan or destination changed. Preserve journal for review.");
        foreach(var (oid,stage,parent) in new[]{(j.Claim,"claimed",j.Plan.Before.State),(j.PrivatePushed,"private-pushed",j.Claim),(j.Complete,"complete",j.PrivatePushed)})
        {
            var record=await ReadState(c,oid);
            if(record.Operation!=j.Operation||record.Owner!=j.Owner||record.Stage!=stage||record.Plan!=j.Plan||
                await Initialization.Read(c.Root,"rev-list","--parents","-n","1",oid)!=oid+(parent is null?"":" "+parent))
                throw Stop("Journal state object does not match expected operation.");
        }
    }
    private static async Task Push(string repo,string remote,bool atomic,params (string Ref,string? Old,string New)[] updates)
    {
        // Explicit leases implement expected-old CAS; separately require fast-forward for EVERY update.
        // No non-fast-forward or deletion is permitted, even with a lease.
        foreach(var u in updates)await FastForward(repo,u.Old,u.New);
        foreach(var u in updates)
            if(await Probe(repo,remote,u.Ref)!=u.Old)throw Stop("Remote ref changed before push; preserve journal.");
        var args=new List<string>{"push","--no-follow-tags","--recurse-submodules=no","--no-signed"};
        if(atomic)args.Add("--atomic");
        foreach(var u in updates)args.Add("--force-with-lease="+u.Ref+":"+(u.Old??""));
        args.Add(remote);
        foreach(var u in updates)args.Add(u.New+":"+u.Ref);
        if((await Git.RunAsync(repo,args.ToArray())).ExitCode!=0)throw Stop("Remote push rejected or interrupted; inspect recovery status.");
    }
    private static string Stage(Journal j,Refs r)
    {
        var p=j.Plan;
        if(r==p.Before)return "before-claim";
        if(r==(p.Before with {State=j.Claim}))return "claimed";
        if(r==new Refs(p.Corporate,p.Notes,p.Before.Public,j.PrivatePushed))return "private-pushed";
        if(r==new Refs(p.Corporate,p.Notes,p.Public,j.PrivatePushed))return "public-pushed";
        if(r==new Refs(p.Corporate,p.Notes,p.Public,j.Complete))return "complete";
        return "unexpected";
    }
    internal static async Task<int> AuthorizePush(CommitSafety.Context c,string[] args)
    {
        if(args.Length!=2||args[0]!="origin"||args[1]!=c.Origin)throw Stop("Publication may only push to the private origin.");
        var j=Load(PathFor(c));var p=j.Plan;
        if(c.Head!=p.Corporate||await CommitSafety.Ref(c.Root,Notes)!=p.Notes||
            Hash(await Initialization.NormalizeRemote(c.Root,c.Origin))!=p.OriginId||
            Hash(await Initialization.NormalizeRemote(c.Root,await Synchronization.PublicUrl(c)))!=p.UpstreamId||
            Scanner(c)!=p.Scanner||c.Policy.Fingerprint!=p.Policy||c.Branch!=p.Branch)
            throw Stop("Publication hook identity or local refs changed.");
        var current=await Observe(c);
        (string Ref,string? Old,string New)[] expected=Stage(j,current) switch
        {
            "before-claim"=>[(State,p.Before.State,j.Claim)],
            "claimed"=>[(Branch(c),p.Before.Corporate,p.Corporate),(Notes,p.Before.Notes,p.Notes),(State,j.Claim,j.PrivatePushed)],
            "public-pushed"=>[(State,j.PrivatePushed,j.Complete)],
            _=>throw Stop("Publication does not authorize a private push at this stage.")
        };
        var required=expected.Where(x=>x.Old!=x.New).ToDictionary(x=>x.Ref,StringComparer.Ordinal);
        string? row;
        while((row=Console.ReadLine()) is not null)
        {
            var f=row.Split(' ',StringSplitOptions.RemoveEmptyEntries);
            if(f.Length!=4||!required.Remove(f[2],out var change)||f[1]!=change.New||
                f[3]!=(change.Old??new string('0',change.New.Length)))
                throw Stop("Push refspec differs from the exact publication transition.");
            await FastForward(c.Root,change.Old,change.New);
        }
        if(required.Count!=0||await Observe(c)!=current)throw Stop("Publication push did not include exactly the approved transition.");
        return 0;
    }
    private static async Task Resume(CommitSafety.Context c,Journal j)
    {
        await ValidateJournal(c,j);
        var p=j.Plan;
        while(true)
        {
            // Revalidate local refs and effective destinations before every stage.
            var now=await CommitSafety.Open(c.Root,true);
            if(now.Head!=p.Corporate||await CommitSafety.Ref(c.Root,Notes)!=p.Notes||
                await CommitSafety.Ref(Synchronization.Pair(c),"HEAD")!=p.Public||
                Hash(await Initialization.NormalizeRemote(now.Root,now.Origin))!=p.OriginId||
                Hash(await Initialization.NormalizeRemote(now.Root,await Synchronization.PublicUrl(now)))!=p.UpstreamId||
                Scanner(now)!=p.Scanner)throw Stop("Local refs, scanner or destinations changed.");
            string stage=Stage(j,await Observe(now));
            switch(stage)
            {
                case "before-claim":
                    await Push(c.Root,"origin",true,(State,p.Before.State,j.Claim));break;
                case "claimed":
                    await Push(c.Root,"origin",true,(Branch(c),p.Before.Corporate,p.Corporate),(Notes,p.Before.Notes,p.Notes),(State,j.Claim,j.PrivatePushed));break;
                case "private-pushed":
                    await Push(Synchronization.Pair(c),"upstream",false,(Branch(c),p.Before.Public,p.Public));break;
                case "public-pushed":
                    await Push(c.Root,"origin",true,(State,j.PrivatePushed,j.Complete));break;
                case "complete":
                    File.Delete(PathFor(c));
                    await Git.RunAsync(c.Root,"update-ref","-d",Pin(j),j.Complete);return;
                default:throw Stop("Unexpected remote refs; no automatic recovery or claim takeover.");
            }
        }
    }
    public static async Task<int> RunAsync(string[] args)
    {
        bool json=args.Contains("--json");
        try
        {
            string cmd=args[0],root=Environment.CurrentDirectory;
            string? approval=null,backup=null;bool preview=false,resume=false,abandon=false,repo=false,jsonSeen=false;
            for(int i=1;i<args.Length;i++)
                switch(args[i])
                {
                    case "--repo" when !repo&&i+1<args.Length:root=args[++i];repo=true;break;
                    case "--json" when !jsonSeen:jsonSeen=true;break;
                    case "--dry-run" when cmd=="push"&&!preview:preview=true;break;
                    case "--approve" when cmd=="push"&&approval is null&&i+1<args.Length:approval=args[++i];break;
                    case "--backup" when backup is null&&i+1<args.Length:backup=args[++i];break;
                    case "--resume" when cmd=="recover"&&!resume:resume=true;break;
                    case "--abandon" when cmd=="recover"&&!abandon:abandon=true;break;
                    default:throw new InitException("Invalid publication arguments.",2);
                }
            if(cmd=="push"&&preview==(approval is not null)||resume&&abandon||backup is not null&&(preview||cmd=="recover"&&!resume))throw new InitException("Choose exactly one publication action.",2);
            var c=await CommitSafety.Open(root,cmd=="recover");
            if(File.Exists(Path.Combine(c.Common,"gitpublish","sync.pending.json")))
            {
                if(cmd!="recover"||abandon||backup is not null)throw Stop("Resume or inspect the local preparation before publication.");
                await Synchronization.RecoverPreparation(c,resume,json);return 0;
            }
            string path=PathFor(c);
            if(cmd=="recover"&&!resume&&!abandon)
            {
                if(!File.Exists(path)){Print(new{ok=true,incomplete=false},json);return 0;}
                var j=Load(path);await ValidateJournal(c,j);
                Print(new{ok=true,incomplete=true,operation=j.Operation,stage=Stage(j,await Observe(c))},json);return 0;
            }
            if(cmd=="push"&&preview)
            {
                var p=await LocalPlan(c,await Observe(c));
                Print(new{ok=true,planId=Id(p),plan=p,applied=false},json);return 0;
            }
            using var opLock=new FileStream(Path.Combine(c.Common,"gitpublish","sync.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None);
            c=await CommitSafety.Open(root,cmd=="recover");
            Journal journal;
            if(cmd=="push")
            {
                var p=await LocalPlan(c,await Observe(c));
                if(approval!=Id(p))throw new InitException("Plan changed or approval ID is incorrect.");
                if(p.Before.State is string old)
                {
                    await FetchState(c,old);
                    var prior=await ReadState(c,old);
                    if(prior.Stage!="complete"||prior.Plan.OriginId!=p.OriginId||prior.Plan.UpstreamId!=p.UpstreamId||
                        prior.Plan.Branch!=p.Branch||prior.Plan.Policy!=p.Policy)
                        throw Stop("Private claim is active or belongs to a different pairing; no automatic takeover.");
                    if(p.Before.Corporate is null||p.Before.Notes is null||p.Before.Public is null)
                        throw Stop("Previously completed branch or notes disappeared.");
                    await FastForward(c.Root,prior.Plan.Corporate,p.Before.Corporate);
                    await FastForward(c.Root,prior.Plan.Notes,p.Before.Notes);
                    await FastForward(Synchronization.Pair(c),prior.Plan.Public,p.Before.Public);
                }
                string owner=Guid.NewGuid().ToString("N");
                string claim=await MakeState(c,p,owner,"claimed",p.Before.State);
                string pushed=await MakeState(c,p,owner,"private-pushed",claim);
                string complete=await MakeState(c,p,owner,"complete",pushed);
                journal=new(1,Id(p),owner,p,claim,pushed,complete);
                await Initialization.Require(c.Root,"update-ref",Pin(journal),complete,new string('0',complete.Length));
                Persist(path,journal);
            }
            else journal=Load(path);
            if(abandon)
            {
                // Abandon only an untouched operation, with the original entire ref tuple still present.
                await ValidateJournal(c,journal);
                var current=await Observe(c);
                if(current!=journal.Plan.Before)
                {
                    if(current.State is null)throw Stop("Cannot prove no claim was acquired; preserve journal.");
                    await FetchState(c,current.State);
                    _=await ReadState(c,current.State);
                    if(journal.Plan.Before.State is string before)
                        await FastForward(c.Root,before,current.State);
                    var ancestry=await Git.RunAsync(c.Root,"merge-base","--is-ancestor",journal.Claim,current.State);
                    if(ancestry.ExitCode!=1||await Observe(c)!=current)
                        throw Stop("Cannot abandon an acquired or uncertain claim; preserve journal.");
                }
                File.Delete(path);await Git.RunAsync(c.Root,"update-ref","-d",Pin(journal),journal.Complete);Print(new{ok=true,abandoned=true},json);return 0;
            }
            if(backup is not null)
            {
                await ValidateJournal(c,journal);
                await RecoveryCopy.Create(c,backup);
                var restored=await CommitSafety.Open(backup,true);
                await ValidateJournal(restored,Load(PathFor(restored)));
            }
            await Resume(c,journal);
            Print(new{ok=true,applied=true,operation=journal.Operation,canonicalCommit=journal.Plan.Public,privateCommit=journal.Plan.Corporate},json);return 0;
        }
        catch(InitException ex){Print(new{ok=false,error=ex.Message},json);return ex.ExitCode;}
        catch(Exception ex) when(ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException or JsonException or InvalidOperationException or NullReferenceException)
        {Print(new{ok=false,error="Publication stopped; preserve journal and inspect recovery status."},json);return 6;}
    }
}
