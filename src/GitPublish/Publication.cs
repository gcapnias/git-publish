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
    // Missing marker means a legacy/uncertain journal, never proof of no attempt.
    private sealed record Journal(int Schema,string Operation,string Owner,Plan Plan,string Claim,string PrivatePushed,string Complete,bool? ClaimAttempted=null);
    private static string PathFor(CommitSafety.Context c)=>Path.Combine(c.Common,"gitpublish","publication.json");
    private static string Pin(Journal j)=>"refs/gitpublish/publication/"+j.Complete;
    private static string Branch(CommitSafety.Context c)=>"refs/heads/"+c.State.Branch;
    private static string Hash(string value)=>Initialization.Hash(Encoding.UTF8.GetBytes(value));
    private static string Id(Plan p)=>Hash(JsonSerializer.Serialize(p,Json));
    private static void Print(object value,bool json)
    {
        var options=new JsonSerializerOptions(Json){WriteIndented=!json};
        var output=JsonSerializer.SerializeToNode(value,options)!.AsObject();
        output["schemaVersion"]=1;
        Console.WriteLine(output.ToJsonString(options));
    }
    private static InitException Stop(string message)=>new(message,6);
    private static async Task<string?> Probe(string root,string remote,string name)
    {
        var result=await Git.RunAsync(root,"ls-remote","--refs","--",remote,name);
        if(result.ExitCode!=0)throw Stop("Cannot inspect remote ref; recovery may be required.");
        string line=Git.WithoutFinalLf(result.Output);
        if(line.Length==0)return null;
        var f=line.Split('\t');
        if(f.Length!=2||f[1]!=name||!CommitSafety.Oid(f[0]))throw Stop("Unexpected remote ref response.");
        return f[0];
    }
    // Keep M1–M3 public transport isolation in the new publication path too.
    // Nothing in a corporate or paired checkout's config may supply public transport
    // credentials, URL rewrites, redirects or additional push refspecs.
    private static async Task<T> InPublicScratch<T>(CommitSafety.Context c,Func<string,Task<T>> action)
    {
        await Initialization.ValidateScratchRoot(c.Root);
        string scratch=Directory.CreateTempSubdirectory("gitpublish-publish-").FullName;
        bool retain=false;
        try
        {
            if((await Git.RunPublicAsync(scratch,"rev-parse","--git-dir")).ExitCode!=128)
                throw Stop("Public transport directory is not isolated.");
            return await action(scratch);
        }
        catch(GitTerminationException){retain=true;throw;}
        finally{if(!retain)Initialization.DeleteOwned(scratch);}
    }
    private static async Task<Refs> Observe(CommitSafety.Context c)
    {
        string url=await Synchronization.PublicUrl(c);
        string? upstream=await InPublicScratch(c,scratch=>Initialization.Probe(scratch,url,c.State.Branch));
        return new(await Probe(c.Root,"origin",Branch(c)),await Probe(c.Root,"origin",Notes),
            upstream,await Probe(c.Root,"origin",State));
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
        string scanner=Scanner(c);
        string note=await CommitSafety.Ref(c.Root,Notes)??throw Stop("Private integration note is missing.");
        if(!(await CommitSafety.Verify(c,false)).Ok)throw Stop("Corporate verification failed.");
        if(await CommitSafety.Ref(c.Root,Notes)!=note||Scanner(c)!=scanner)
            throw Stop("Notes or scanner changed during verification; rerun preview.");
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
        await FastForward(c.Root,before.Corporate,c.Head);
        await FastForward(c.Root,before.Notes,note);
        await FastForward(pair,before.Public,receipt.PublicCommit);
        var outgoing=await CommitSafety.ReadNotes(c,note);
        foreach(string value in outgoing.Values.Distinct())
            if(await Initialization.Blob(c.Root,value,stripBom:false)!="Private\n")throw Stop("Noncanonical private note.");
        foreach(var old in await CommitSafety.ReadNotes(c,before.Notes))
            if(!outgoing.TryGetValue(old.Key,out string? value)||value!=old.Value)throw Stop("Notes would be lost or modified.");
        if(await CommitSafety.Ref(c.Root,Notes)!=note||Scanner(c)!=scanner)
            throw Stop("Notes or scanner changed during publication planning; rerun preview.");
        return new(1,c.State.Branch,Hash(await Initialization.NormalizeRemote(c.Root,c.Origin)),
            Hash(url),c.Policy.Fingerprint,scanner,before,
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
        var args=new List<string>{"-c","user.name=GitPublish","-c","user.email=state@gitpublish.invalid","-c","i18n.commitEncoding=UTF-8","commit-tree",tree.Output.Trim(),"--no-gpg-sign","-m","GitPublish "+stage};
        if(parent is not null)args.AddRange(["-p",parent]);
        string sha=await Initialization.Read(c.Root,args.ToArray());
        if(!CommitSafety.Oid(sha))throw Stop("Cannot create private state commit.");
        return sha;
    }
    private static void Persist(string path,Journal j,bool replace=false)
    {
        // Atomic rename after flushing the complete write-ahead record. Updates
        // run under sync.lock; a claim push cannot start before its attempt marker
        // is durably installed. Power-loss/directory fsync remains out of scope.
        string tmp=path+"."+Guid.NewGuid().ToString("N");
        using(var file=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None))
        {
            if(!OperatingSystem.IsWindows())File.SetUnixFileMode(tmp,UnixFileMode.UserRead|UnixFileMode.UserWrite);
            JsonSerializer.Serialize(file,j,Json);file.Flush(true);
        }
        File.Move(tmp,path,replace);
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
        if(Load(PathFor(c))!=j||await CommitSafety.Ref(c.Root,Pin(j))!=j.Complete)
            throw Stop("Publication journal or pinned state changed; preserve journal for review.");
        if(await LocalPlan(c,j.Plan.Before)!=j.Plan)throw Stop("Local plan or destination changed. Preserve journal for review.");
        foreach(var (oid,stage,parent) in new[]{(j.Claim,"claimed",j.Plan.Before.State),(j.PrivatePushed,"private-pushed",j.Claim),(j.Complete,"complete",j.PrivatePushed)})
        {
            var record=await ReadState(c,oid);
            if(record.Operation!=j.Operation||record.Owner!=j.Owner||record.Stage!=stage||record.Plan!=j.Plan||
                await Initialization.Read(c.Root,"rev-list","--parents","-n","1",oid)!=oid+(parent is null?"":" "+parent))
                throw Stop("Journal state object does not match expected operation.");
        }
    }
    private static string ShellQuote(string value)=>"'"+value.Replace("'","'\\''")+"'";
    private static string ShellPath(string value)=>ShellQuote(OperatingSystem.IsWindows()?value.Replace('\\','/'):value);

    private static async Task Push(CommitSafety.Context c,Journal j,string expectedStage)
    {
        // Only this in-process path can construct a publication push. The installed
        // native guard always rejects a pending journal: hook stdin alone cannot
        // distinguish an atomic push from a non-atomic one.
        c=await CommitSafety.Open(c.Root,true);
        await ValidateJournal(c,j);
        var p=j.Plan;
        var current=await Observe(c);
        if(Stage(j,current)!=expectedStage)throw Stop("Remote publication stage changed before push.");
        (string Ref,string? Old,string New)[] updates=expectedStage switch
        {
            "before-claim" when j.ClaimAttempted==true=>[(State,p.Before.State,j.Claim)],
            "claimed"=>[(Branch(c),p.Before.Corporate,p.Corporate),(Notes,p.Before.Notes,p.Notes),(State,j.Claim,j.PrivatePushed)],
            "public-pushed"=>[(State,j.PrivatePushed,j.Complete)],
            _=>throw Stop("Publication does not authorize a private push at this stage.")
        };
        foreach(var u in updates)await FastForward(c.Root,u.Old,u.New);
        string? userHook=CommitSafety.PublicationUserHook(c);
        // An owned, one-invocation hook directory avoids any alternate authorization
        // argument or environment token in the installed managed hook. Validate the
        // real Git input, then run the original user hook with that same stream.
        string hooks=Path.Combine(c.Common,"gitpublish","controlled-push-"+Guid.NewGuid().ToString("N"));
        if(Directory.Exists(hooks)||File.Exists(hooks))throw Stop("Controlled hook directory already exists.");
        if(OperatingSystem.IsWindows())Directory.CreateDirectory(hooks);
        else Directory.CreateDirectory(hooks,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute);
        bool retain=false;
        try
        {
            var rows=updates.Where(u=>u.Old!=u.New)
                .Select(u=>u.New+" "+u.New+" "+u.Ref+" "+(u.Old??new string('0',u.New.Length)))
                .Order(StringComparer.Ordinal);
            File.WriteAllText(Path.Combine(hooks,"expected"),string.Join("\n",rows)+"\n",new UTF8Encoding(false));
            // Preserve a snapshot of the exact approved journal across the user hook.
            File.Copy(PathFor(c),Path.Combine(hooks,"journal"));
            string script="#!/bin/sh\nset -eu\numask 077\ndir="+ShellPath(hooks)+"\n"+
                "[ \"$#\" -eq 2 ] && [ \"$1\" = origin ] && [ \"$2\" = "+ShellQuote(c.Origin)+" ] || exit 1\n"+
                "cat > \"$dir/actual\"\nLC_ALL=C sort \"$dir/actual\" > \"$dir/sorted\"\n"+
                "cmp -s \"$dir/expected\" \"$dir/sorted\" || exit 1\n";
            if(userHook is not null)
                script+="user="+ShellPath(userHook)+"\nif [ -x \"$user\" ]; then \"$user\" \"$@\" < \"$dir/actual\" || exit $?; fi\n";
            script+="cmp -s \"$dir/journal\" "+ShellPath(PathFor(c))+" || exit 1\n"+
                "[ \"$(git rev-parse --verify HEAD)\" = "+ShellQuote(p.Corporate)+" ] || exit 1\n"+
                "[ \"$(git rev-parse --verify "+Notes+")\" = "+ShellQuote(p.Notes)+" ] || exit 1\n"+
                "[ \"$(git rev-parse --verify "+Pin(j)+")\" = "+ShellQuote(j.Complete)+" ] || exit 1\n";
            string hook=Path.Combine(hooks,"pre-push");
            File.WriteAllText(hook,script,new UTF8Encoding(false));
            if(!OperatingSystem.IsWindows())File.SetUnixFileMode(hook,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute);
            if(Load(PathFor(c))!=j||await Observe(c)!=current)throw Stop("Journal or remote refs changed before atomic push.");
            var args=new List<string>{"-c","core.hooksPath="+hooks,"push","--atomic","--no-follow-tags","--recurse-submodules=no","--no-signed"};
            foreach(var u in updates)args.Add("--force-with-lease="+u.Ref+":"+(u.Old??""));
            args.Add("origin");
            foreach(var u in updates)args.Add(u.New+":"+u.Ref);
            if((await Git.RunAsync(c.Root,args.ToArray())).ExitCode!=0)
                throw Stop("Remote atomic push rejected or interrupted; inspect recovery status.");
        }
        catch(GitTerminationException){retain=true;throw;}
        finally{if(!retain)Initialization.DeleteOwned(hooks);}
    }
    private static async Task PushPublic(CommitSafety.Context c,Plan p)
    {
        string url=await Synchronization.PublicUrl(c);
        if(Hash(url)!=p.UpstreamId)throw Stop("Public destination changed.");
        await InPublicScratch(c,async scratch=>
        {
            // Clone only the already verified public object store into an owned
            // fresh repository. Never attach corporate objects or reuse paired
            // transport config. Push only the exact approved canonical object.
            string isolated=Path.Combine(scratch,"public");
            await Initialization.RequirePublic(scratch,"clone","--reject-shallow","--no-checkout","--no-local","--no-tags",
                "--single-branch","--branch",c.State.Branch,"--origin","upstream","--template=","--",Synchronization.Pair(c),isolated);
            await Initialization.ValidateIsolation(isolated);
            if(await CommitSafety.Ref(isolated,"HEAD")!=p.Public||
                await Initialization.Read(isolated,"rev-parse",p.Public+"^{tree}")!=p.Tree)
                throw Stop("Prepared public snapshot changed.");
            await FastForward(isolated,p.Before.Public,p.Public);
            if(await Initialization.Probe(scratch,url,c.State.Branch)!=p.Before.Public)
                throw Stop("Upstream changed before push; preserve journal.");
            var result=await Git.RunPublicAsync(scratch,"-C",isolated,"push","--no-follow-tags",
                "--recurse-submodules=no","--no-signed","--force-with-lease="+Branch(c)+":"+(p.Before.Public??""),
                "--",url,p.Public+":"+Branch(c));
            if(result.ExitCode!=0)throw Stop("Public push rejected or interrupted; inspect recovery status.");
            return true;
        });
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
                Hash(await Synchronization.PublicUrl(now))!=p.UpstreamId||
                Scanner(now)!=p.Scanner)throw Stop("Local refs, scanner or destinations changed.");
            string stage=Stage(j,await Observe(now));
            switch(stage)
            {
                case "before-claim":
                    // Even a failed or terminated client can leave an accepting
                    // receive-pack active. Persist before calling any claim push.
                    if(j.ClaimAttempted!=true)
                    {
                        j=j with {ClaimAttempted=true};
                        Persist(PathFor(c),j,replace:true);
                    }
                    await Push(now,j,"before-claim");break;
                case "claimed":
                    await Push(now,j,"claimed");break;
                case "private-pushed":
                    _=CommitSafety.PublicationUserHook(now);
                    await ValidateJournal(now,j);
                    await PushPublic(now,p);break;
                case "public-pushed":
                    await Push(now,j,"public-pushed");break;
                case "complete":
                    await ValidateJournal(now,j);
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
                    case "--repo" when !repo&&i+1<args.Length&&!args[i+1].StartsWith('-'):root=args[++i];repo=true;break;
                    case "--json" when !jsonSeen:jsonSeen=true;break;
                    case "--dry-run" when cmd=="push"&&!preview:preview=true;break;
                    case "--approve" when cmd=="push"&&approval is null&&i+1<args.Length&&!args[i+1].StartsWith('-'):approval=args[++i];break;
                    case "--backup" when backup is null&&i+1<args.Length&&!args[i+1].StartsWith('-'):backup=args[++i];break;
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
                Print(new{ok=true,incomplete=true,operation=j.Operation,claimAttempted=j.ClaimAttempted!=false,stage=Stage(j,await Observe(c))},json);return 0;
            }
            if(cmd=="push"&&preview)
            {
                _=CommitSafety.PublicationUserHook(c);
                var p=await LocalPlan(c,await Observe(c));
                Print(new{ok=true,planId=Id(p),plan=p,applied=false},json);return 0;
            }
            using var opLock=new FileStream(Path.Combine(c.Common,"gitpublish","sync.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None);
            c=await CommitSafety.Open(root,cmd=="recover");
            Journal journal;
            if(cmd=="push")
            {
                _=CommitSafety.PublicationUserHook(c);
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
                journal=new(1,Id(p),owner,p,claim,pushed,complete,ClaimAttempted:false);
                await Initialization.Require(c.Root,"update-ref",Pin(journal),complete,new string('0',complete.Length));
                Persist(path,journal);
            }
            else journal=Load(path);
            if(abandon)
            {
                await ValidateJournal(c,journal);
                var current=await Observe(c);
                // Only an explicitly unattempted journal and unchanged tuple
                // prove that there is no outstanding claim submission.
                // For every other case, require a strictly advanced private
                // state tip, not merely a different corporate/public/notes ref.
                if(journal.ClaimAttempted!=false||current!=journal.Plan.Before)
                {
                    if(current.State is null||current.State==journal.Plan.Before.State)
                        throw Stop("Cannot prove an attempted claim can no longer be acquired; preserve journal.");
                    await FetchState(c,current.State);
                    _=await ReadState(c,current.State);
                    if(journal.Plan.Before.State is string before)
                        await FastForward(c.Root,before,current.State);
                    // Under the required append-only server state policy, this
                    // different tip fences the original expected-old lease.
                    // A claim on its ancestry was acquired and cannot be dropped.
                    var ancestry=await Git.RunAsync(c.Root,"merge-base","--is-ancestor",journal.Claim,current.State);
                    if(ancestry.ExitCode!=1||await Observe(c)!=current)
                        throw Stop("Cannot abandon an acquired or uncertain claim; preserve journal.");
                }
                File.Delete(path);await Git.RunAsync(c.Root,"update-ref","-d",Pin(journal),journal.Complete);Print(new{ok=true,abandoned=true},json);return 0;
            }
            if(backup is not null)
            {
                await ValidateJournal(c,journal);
                // Do not expose a usable recovery journal claiming no attempt: either
                // copy can later submit the same claim. Mark the original uncertain first.
                await RecoveryCopy.Create(c,backup,copyJournal=>
                {
                    if(journal.ClaimAttempted!=true)
                    {
                        journal=journal with {ClaimAttempted=true};
                        Persist(path,journal,replace:true);
                    }
                    Persist(copyJournal,journal);
                });
                var restored=await CommitSafety.Open(backup,true);
                await ValidateJournal(restored,Load(PathFor(restored)));
            }
            await Resume(c,journal);
            Print(new{ok=true,applied=true,operation=journal.Operation,canonicalCommit=journal.Plan.Public,privateCommit=journal.Plan.Corporate},json);return 0;
        }
        catch(InitException ex){if(ex.ExitCode==2)Console.Error.WriteLine("GitPublish: "+ex.Message);else Print(new{ok=false,error=ex.Message},json);return ex.ExitCode;}
        catch(Exception ex) when(ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException or JsonException or InvalidOperationException or NullReferenceException)
        {Print(new{ok=false,error="Publication stopped; preserve journal and inspect recovery status."},json);return 6;}
    }
}
