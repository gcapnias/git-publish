using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal static class Initialization
{
    private static readonly JsonSerializerOptions JsonOptions = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, WriteIndented = true };
    internal sealed record Entry(string Mode, string Oid);
    private sealed record Plan(string PlanId, string Branch, string PrivateHead, string? PublicHead,
        string PolicyFingerprint, string ObjectFormat, int EligibleFiles, int ProtectedFiles, int Differences, string Disposition,
        bool CanApply, bool Applied, string? Message);
    internal sealed record State(string PlanId, string OriginalHash, string ConfiguredHash, string Branch,
        string PrivateHead, string? PublicHead, string PolicyFingerprint, string Disposition);

    public static async Task<int> RunAsync(string[] args)
    {
        if (args.SequenceEqual(new[]{"--help"}))
        {
            Console.WriteLine("git publish init --upstream <url> --dry-run | --approve <plan-id> | --rollback [--repo PATH] [--json]");
            return 0;
        }
        string directory = Environment.CurrentDirectory;
        string? upstream = null, approval = null;
        bool dryRun = false, rollback = false, json = false, repoGiven = false;
        try
        {
            for (int i=0;i<args.Length;i++)
                switch (args[i])
                {
                    case "--repo" when !repoGiven && i+1<args.Length && !args[i+1].StartsWith("-", StringComparison.Ordinal): directory=args[++i]; repoGiven=true; break;
                    case "--upstream" when upstream is null && i+1<args.Length && !args[i+1].StartsWith("-", StringComparison.Ordinal): upstream=args[++i]; break;
                    case "--approve" when approval is null && i+1<args.Length && !args[i+1].StartsWith("-", StringComparison.Ordinal): approval=args[++i]; break;
                    case "--dry-run" when !dryRun: dryRun=true; break;
                    case "--rollback" when !rollback: rollback=true; break;
                    case "--json" when !json: json=true; break;
                    default: throw new InitException("Invalid initialization arguments.",2);
                }
            if (rollback && (upstream is not null || approval is not null || dryRun) || dryRun && approval is not null)
                throw new InitException("Choose preview, approval or rollback, not a combination.",2);
            if (!rollback && upstream is null && !json && !Console.IsInputRedirected)
            {
                Console.Write("Public upstream (HTTPS URL or absolute local bare repository path): ");
                upstream=Console.ReadLine();
            }
            if (!rollback && string.IsNullOrWhiteSpace(upstream))
                throw new InitException("Specify --upstream.",2);
            directory=Path.GetFullPath(directory);
            string root=await Read(directory,"rev-parse","--show-toplevel");
            root=Path.GetFullPath(root);
            string gitDir=Path.Combine(root,".git");
            if (!Directory.Exists(gitDir) || (File.GetAttributes(gitDir)&FileAttributes.ReparsePoint)!=0)
                throw new InitException("M1 requires a standard corporate checkout, not a linked worktree.");
            string common=Path.GetFullPath(await Read(root,"rev-parse","--path-format=absolute","--git-common-dir"));
            if (!SamePath(common,gitDir)) throw new InitException("Unexpected Git common directory.");
            if (rollback)
            {
                Rollback(root,gitDir);
                Print(new { applied=false, rolledBack=true, message="Configuration restored; isolated pair retained in private rollback archive." },json);
                return 0;
            }
            string destination=Path.Combine(gitDir,"gitpublish");
            if (Directory.Exists(destination) || File.Exists(destination) ||
                Directory.EnumerateDirectories(gitDir,"gitpublish-stage-*").Any())
                throw new InitException("Existing or interrupted initialization: review or use init --rollback.");
            string configPath=Path.Combine(gitDir,"config");
            byte[] config=File.ReadAllBytes(configPath);
            string configHash=Hash(config);
            await Preflight(root,gitDir);
            await ValidateScratchRoot(root);
            string branch=await RequireBranch(root);
            string p=await Read(root,"rev-parse","--verify","HEAD^{commit}");
            string origin=await ReadSingle(root,"remote","get-url","--all","origin");
            string originPush=await ReadSingle(root,"remote","get-url","--push","--all","origin");
            string privateIdentity=await NormalizeRemote(root,origin);
            if (!string.Equals(privateIdentity,await NormalizeRemote(root,originPush),StringComparison.Ordinal))
                throw new InitException("Corporate origin fetch/push destinations differ.",3);
            string publicIdentity=await NormalizeRemote(root,upstream!);
            if (PossiblySameRemote(privateIdentity,publicIdentity))
                throw new InitException("Private and public destinations must differ.",3);
            var all=await Tree(root,p);
            if (!all.TryGetValue(".gitpublishignore",out var policyEntry) || policyEntry.Mode!="100644")
                throw new InitException("A committed regular .gitpublishignore is required.",3);
            var policy=new PublicationPolicy(await Blob(root,policyEntry.Oid));
            var eligible=all.Where(kv=>!policy.IsProtected(kv.Key)).ToDictionary(kv=>kv.Key,kv=>kv.Value,StringComparer.Ordinal);
            var privateBlobs=new HashSet<string>(StringComparer.Ordinal);
            foreach (var pair in eligible) await ValidateBlob(root,pair.Value,privateBlobs);
            string corporateFormat=await Read(root,"rev-parse","--show-object-format");
            var scratch=Directory.CreateTempSubdirectory("gitpublish-init-").FullName;
            bool retainScratch=false;
            try
            {
                // Refuse to contact the upstream if Git discovers any parent repository.
                if((await Git.RunPublicAsync(scratch,"rev-parse","--git-dir")).ExitCode!=128)
                    throw new InitException("Public transport directory is not isolated.");
                string? publicHead=await Probe(scratch,publicIdentity,branch);
                string candidate=Path.Combine(scratch,"public");
                if (publicHead is null)
                {
                    // Even an empty upstream advertises its object format during clone.
                    // Do not guess from init.defaultObjectFormat or the corporate repository.
                    await RequirePublic(scratch,"clone","--reject-shallow","--no-checkout","--no-local","--no-tags",
                        "--origin","upstream","--template=","--",publicIdentity,candidate);
                    if ((await Read(candidate,"for-each-ref","--format=%(refname)")).Length!=0)
                        throw new InitException("Upstream advanced during preview. Retry.");
                    await Require(candidate,"symbolic-ref","HEAD","refs/heads/"+branch);
                }
                else
                {
                    await RequirePublic(scratch,"clone","--reject-shallow","--no-checkout","--no-local","--no-tags","--single-branch",
                        "--branch",branch,"--origin","upstream","--template=","--",publicIdentity,candidate);
                    if (await Read(candidate,"rev-parse","HEAD")!=publicHead)
                        throw new InitException("Upstream advanced during preview. Retry.");
                }
                await ValidateIsolation(candidate);
                if (await RequireBranch(candidate)!=branch)
                    throw new InitException("Public candidate branch changed or is not a branch.");
                string publicFormat=await Read(candidate,"rev-parse","--show-object-format");
                if(publicFormat!=corporateFormat ||
                    (Path.IsPathFullyQualified(publicIdentity) && await Read(publicIdentity,"rev-parse","--show-object-format")!=publicFormat))
                    throw new InitException("Different Git object formats are unsupported.",3);
                // Ask Git for one extra commit to detect overflow without treating a
                // truncated history as safe. Do not scan any public tree until this passes.
                var commits=publicHead is null ? Array.Empty<string>() :
                    (await Read(candidate,"rev-list","--max-count=1001","--all")).Split('\n',StringSplitOptions.RemoveEmptyEntries);
                if (commits.Length>1000) throw new InitException("M1 public history scan limit exceeded.");
                var publicTree=publicHead is null ? new Dictionary<string,Entry>() : await Tree(candidate,publicHead);
                if (publicHead is not null)
                {
                    var publicBlobs=new HashSet<string>(StringComparer.Ordinal);
                    foreach(var commit in commits)
                    {
                        foreach(var pair in await Tree(candidate,commit))
                        {
                            if(policy.IsProtected(pair.Key)) throw new InitException("Public history contains a protected path.");
                            await ValidateBlob(candidate,pair.Value,publicBlobs);
                        }
                    }
                }
                int differences=eligible.Keys.Union(publicTree.Keys).Count(path=>
                    !eligible.TryGetValue(path,out var a)||!publicTree.TryGetValue(path,out var b)||a!=b);
                bool shared=publicHead is not null && (await Git.RunAsync(root,"merge-base","--is-ancestor",publicHead,p)).ExitCode==0;
                string disposition=publicHead is null?"first-release-required":differences!=0?"reconciliation-required":
                    shared?"shared-baseline-candidate":"integration-required";
                bool allowed=publicHead is null||differences==0;
                string id=Hash(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(new[]{root,p,branch,privateIdentity,publicIdentity,publicHead??"",policy.Fingerprint,publicFormat,configHash,disposition})));
                var plan=new Plan(id,branch,p,publicHead,policy.Fingerprint,publicFormat,eligible.Count,all.Count-eligible.Count,differences,disposition,allowed,false,
                    allowed?"Preview only; pairing does not publish or establish a trusted release baseline.":"Different product trees require reviewed reconciliation.");
                if (approval is null)
                {
                    DeleteOwned(scratch);
                    Print(plan,json);
                    return allowed?0:4;
                }
                if (!allowed) throw new InitException("Reconciliation required; pairing refused.");
                if (!string.Equals(approval,id,StringComparison.Ordinal)) throw new InitException("Plan changed or approval ID is incorrect.");
                // Recheck local state and upstream after clone/scan, before any mutation.
                await Preflight(root,gitDir);
                if (await Read(root,"rev-parse","HEAD")!=p || await RequireBranch(root)!=branch ||
                    Hash(File.ReadAllBytes(configPath))!=configHash || await Probe(scratch,publicIdentity,branch)!=publicHead ||
                    await Read(root,"rev-parse","--show-object-format")!=corporateFormat ||
                    (Path.IsPathFullyQualified(publicIdentity) && await Read(publicIdentity,"rev-parse","--show-object-format")!=publicFormat))
                    throw new InitException("Repository or upstream changed; rerun preview.");
                await Apply(root,gitDir,config,scratch,candidate,publicIdentity,plan);
                Print(plan with { Applied=true, Message="Local public pair created; no refs pushed. Baseline integration and release remain disabled." },json);
                return 0;
            }
            catch(GitTerminationException) { retainScratch=true; throw; }
            catch(GitResourceLimitException ex)
            {
                try { DeleteOwned(scratch); }
                catch(Exception cleanup) when(cleanup is IOException or UnauthorizedAccessException)
                {
                    retainScratch=true;
                    throw new GitResourceLimitException(ex.Message+" Owned scratch cleanup incomplete; review private metadata.");
                }
                throw;
            }
            finally { if(!retainScratch) DeleteOwned(scratch); }
        }
        catch(InitException ex)
        {
            if (ex.ExitCode==2) Console.Error.WriteLine(ex.Message);
            else Print(new { applied=false, error=ex.Message },json);
            return ex.ExitCode;
        }
        catch(GitTerminationException ex)
        { Print(new { applied=false, error=ex.Message },json); return 4; }
        catch(GitResourceLimitException ex)
        { Print(new { applied=false, error=ex.Message },json); return 4; }
        catch(Exception ex) when(ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException or JsonException)
        { Print(new { applied=false, error="Initialization stopped due to invalid data or filesystem access; review private metadata." },json); return 4; }
    }

    private static async Task Preflight(string root,string gitDir)
    {
        if ((await Read(root,"status","--porcelain=v1","--untracked-files=all","--ignore-submodules=none")).Length!=0)
            throw new InitException("Corporate checkout must be clean.");
        foreach(string marker in new[]{"MERGE_HEAD","CHERRY_PICK_HEAD","REVERT_HEAD","rebase-merge","rebase-apply","sequencer","BISECT_LOG"})
            if(File.Exists(Path.Combine(gitDir,marker))||Directory.Exists(Path.Combine(gitDir,marker)))
                throw new InitException("Git operation is in progress.");
        if((await Read(root,"for-each-ref","--format=%(refname)","refs/replace/")).Length!=0)
            throw new InitException("Corporate replacement refs are unsupported; review before initialization.",3);
        var remotes=(await Read(root,"remote")).Split('\n',StringSplitOptions.RemoveEmptyEntries);
        if (!remotes.Contains("origin")||remotes.Contains("upstream"))
            throw new InitException("Expected private origin and no pre-existing upstream.",3);
        var config=await Git.RunAsync(root,"config","--get-regexp","^(url\\..*\\.(insteadof|pushinsteadof)|include.*\\.path|remote\\.origin\\.push|extensions\\.worktreeconfig)$");
        if(config.ExitCode!=1) throw new InitException("Existing URL rewrites, includes, push refspecs or worktree config require review.",3);
        var push=await Git.RunAsync(root,"config","--get-all","remote.pushDefault");
        if(push.ExitCode!=1 && (push.ExitCode!=0 || Git.WithoutFinalLf(push.Output)!="origin"))
            throw new InitException("Existing default push remote requires review.",3);
        string branch=await RequireBranch(root);
        var branchPush=await Git.RunAsync(root,"config","--get-all","branch."+branch+".pushRemote");
        if(branchPush.ExitCode!=1 && (branchPush.ExitCode!=0||Git.WithoutFinalLf(branchPush.Output)!="origin"))
            throw new InitException("Existing branch push remote requires review.",3);
    }

    internal static async Task<string> NormalizeRemote(string root,string url)
    {
        if (url.Any(char.IsControl)||url!=url.Trim()) throw new InitException("Invalid remote address.",3);
        // Reject UNC and device namespaces lexically, without touching the share.
        if(url.StartsWith("//",StringComparison.Ordinal) || url.StartsWith("\\",StringComparison.Ordinal) ||
            url.StartsWith("/\\",StringComparison.Ordinal))
            throw new InitException("Network and device remote paths are unsupported; use a local drive or HTTPS.",3);
        if(Path.IsPathFullyQualified(url))
        {
            string path=Path.GetFullPath(url);
            if(OperatingSystem.IsWindows() &&
                (path.Length<3 || !char.IsAsciiLetter(path[0]) || path[1]!=':' || path[2]!=Path.DirectorySeparatorChar ||
                 new DriveInfo(Path.GetPathRoot(path)!).DriveType is not (DriveType.Fixed or DriveType.Removable or DriveType.Ram)))
                throw new InitException("Network and device remote paths are unsupported; use a local drive or HTTPS.",3);
            // Inspect ancestors before descendants so a junction cannot redirect the probe to a share.
            var ancestors=new Stack<DirectoryInfo>();
            for(DirectoryInfo? d=new(path);d is not null;d=d.Parent) ancestors.Push(d);
            foreach(var d in ancestors)
            {
                FileAttributes attributes;
                try { attributes=File.GetAttributes(d.FullName); }
                catch(Exception ex) when(ex is IOException or UnauthorizedAccessException)
                { throw new InitException("Remote must be an existing absolute local bare repository without links.",3); }
                if((attributes&FileAttributes.ReparsePoint)!=0 || (attributes&FileAttributes.Directory)==0)
                    throw new InitException("Remote must be an existing absolute local bare repository without links.",3);
            }
            if(await Read(path,"rev-parse","--is-bare-repository")!="true")
                throw new InitException("Local remote must be bare.",3);
            return Path.TrimEndingDirectorySeparator(path);
        }
        if(url.StartsWith("https://",StringComparison.OrdinalIgnoreCase) &&
            !url.Contains('%') && !url.Contains('\\') && !url.Any(char.IsWhiteSpace) &&
            Uri.TryCreate(url,UriKind.Absolute,out var uri) && uri.Scheme=="https" &&
            uri.UserInfo.Length==0 && uri.Query.Length==0 && uri.Fragment.Length==0 &&
            uri.AbsolutePath.Length>1)
        {
            int pathStart=url.IndexOf('/',"https://".Length);
            // Normalize only the authority. Refuse paths Uri would rewrite or escape.
            if(pathStart>=0 && string.Equals(url[pathStart..],uri.AbsolutePath,StringComparison.Ordinal))
                return uri.GetLeftPart(UriPartial.Authority)+url[pathStart..];
        }
        throw new InitException("M1 supports absolute local bare paths or HTTPS URLs without embedded credentials.",3);
    }
    private static bool SamePath(string a,string b)=>string.Equals(a,b,OperatingSystem.IsWindows()?StringComparison.OrdinalIgnoreCase:StringComparison.Ordinal);
    internal static bool PossiblySameRemote(string a,string b)
    {
        bool localA=Path.IsPathFullyQualified(a),localB=Path.IsPathFullyQualified(b);
        if(localA||localB) return localA&&localB&&SamePath(a,b);
        // Reject likely aliases conservatively, but never use this comparison as proof
        // that two corporate fetch/push endpoints are the same repository.
        static string AliasKey(string value)
        {
            value=value.TrimEnd('/');
            return value.EndsWith(".git",StringComparison.OrdinalIgnoreCase)?value[..^4]:value;
        }
        return string.Equals(AliasKey(a),AliasKey(b),StringComparison.OrdinalIgnoreCase);
    }
    internal static async Task<string?> Probe(string scratch,string remote,string branch)
    {
        string refs=Git.WithoutFinalLf(await RequirePublic(scratch,"ls-remote","--refs","--",remote));
        if(refs.Length==0) return null;
        var rows=refs.Split('\n',StringSplitOptions.RemoveEmptyEntries);
        foreach(var line in rows)
        {
            var fields=line.Split('\t');
            if(fields.Length==2&&fields[1]=="refs/heads/"+branch) return fields[0];
        }
        throw new InitException("Public repository has refs but no matching branch.");
    }
    // ls-tree -r -z and canonical mktree rows use the same byte count:
    // fixed regular-blob prefix, object ID, tab, raw UTF-8 path, NUL/LF.
    internal static long TreeRecordBytes(string oid,string path)=>
        "100644 blob ".Length+oid.Length+1L+Encoding.UTF8.GetByteCount(path)+1;
    internal static void ValidateTreeOutputSize(Dictionary<string,Entry> entries,string error)
    {
        long bytes=0;
        foreach(var pair in entries)
        {
            bytes+=TreeRecordBytes(pair.Value.Oid,pair.Key);
            if(bytes>Git.StdoutLimit)throw new InitException(error);
        }
    }

    internal static async Task<Dictionary<string,Entry>> Tree(string root,string commit)
    {
        var result=new Dictionary<string,Entry>(StringComparer.Ordinal);
        var folded=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        var raw=await Require(root,"ls-tree","-r","-z","--full-tree",commit);
        // Git's stdout byte limit is enforced before decoding the tree.
        foreach(var row in raw.Split('\0',StringSplitOptions.RemoveEmptyEntries))
        {
            int tab=row.IndexOf('\t');
            if(tab<0) throw new InitException("Invalid Git tree.");
            var fields=row[..tab].Split(' ');
            string path=row[(tab+1)..]; PublicationPolicy.ValidatePath(path);
            if(fields.Length!=3||fields[1]!="blob"||fields[0]!="100644")
                throw new InitException("Unsupported Git file mode.",3);
            ValidatePathPrefixes(path,folded);
            result.Add(path,new(fields[0],fields[2]));
        }
        return result;
    }
    // Call with an OrdinalIgnoreCase dictionary shared across the full tree or index.
    internal static void ValidatePathPrefixes(string path,Dictionary<string,string> folded)
    {
        string prefix="";
        foreach(var segment in path.Split('/'))
        {
            prefix=prefix.Length==0?segment:prefix+"/"+segment;
            if(folded.TryGetValue(prefix,out var old)&&old!=prefix)
                throw new InitException("Case-insensitive path collision.",3);
            folded[prefix]=prefix;
        }
    }
    internal static async Task<string> Blob(string repo,string oid,bool stripBom=true)
    {
        if(!long.TryParse(await Read(repo,"cat-file","-s",oid),out long size)||size>4*1024*1024)
            throw new InitException("M1 blob scan limit exceeded.",3);
        try
        {
            string value=await Require(repo,"cat-file","blob",oid);
            // An optional leading UTF-8 BOM is a text-file convention, not a Git metadata convention.
            return stripBom&&value.StartsWith('\uFEFF')?value[1..]:value;
        }
        catch(DecoderFallbackException) { throw new InitException("Unsupported non-UTF-8 Git blob.",3); }
    }
    internal static async Task ValidateBlob(string repo,Entry e,HashSet<string> validated,
        Func<string,Task>? additionalValidation=null)
    {
        if(validated.Contains(e.Oid)) return;
        string value=await Blob(repo,e.Oid);
        if(value.Contains('\0')||value.StartsWith("version https://git-lfs.github.com/spec/v1")||value.Contains("PRIVATE_SENTINEL")||System.Text.RegularExpressions.Regex.IsMatch(value,@"-----BEGIN [A-Z ]*PRIVATE KEY-----"))
            throw new InitException("Unsupported or suspicious eligible content.",3);
        // Additional validation receives the exact normalized text already checked.
        // Cache only after every requested validator has succeeded.
        if(additionalValidation is not null)await additionalValidation(value);
        validated.Add(e.Oid);
        // This is a conservative text check, not a general secret scanner.
    }
    internal static async Task ValidateScratchRoot(string root)
    {
        // Check before creating anything or making a public transport request. A Git
        // discovery ceiling isolates configuration, but does not keep scratch out of
        // the corporate worktree (including ignored paths and the private Git dir).
        string temporaryRoot=Path.GetFullPath(Path.GetTempPath());
        string corporateRoot=Path.TrimEndingDirectorySeparator(root);
        for(DirectoryInfo? d=new(temporaryRoot);d is not null;d=d.Parent)
        {
            if(!d.Exists || (d.Attributes&FileAttributes.ReparsePoint)!=0 ||
                SamePath(Path.TrimEndingDirectorySeparator(d.FullName),corporateRoot))
                throw new InitException("Temporary directory must exist outside the corporate checkout without links. Set TMPDIR or TMP/TEMP to a safe location.");
        }
        // Also refuse Git discovery through platform-dependent directory aliases
        // (e.g. Windows short names); never use this probe for public transport.
        if((await Git.RunAsync(temporaryRoot,"rev-parse","--git-dir")).ExitCode!=128)
            throw new InitException("Temporary directory must be outside any Git repository. Set TMPDIR or TMP/TEMP to a safe location.");
    }

    internal static async Task ValidateIsolation(string candidate)
    {
        string gitDir=Path.Combine(candidate,".git"),objects=Path.Combine(gitDir,"objects");
        if(!Directory.Exists(gitDir)||!Directory.Exists(objects)||
            (File.GetAttributes(candidate)&FileAttributes.ReparsePoint)!=0||
            (File.GetAttributes(gitDir)&FileAttributes.ReparsePoint)!=0||
            (File.GetAttributes(objects)&FileAttributes.ReparsePoint)!=0||
            File.Exists(Path.Combine(objects,"info","alternates"))||File.Exists(Path.Combine(objects,"info","http-alternates"))||
            File.Exists(Path.Combine(gitDir,"info","grafts"))||
            !SamePath(Path.GetFullPath(await Read(candidate,"rev-parse","--path-format=absolute","--git-common-dir")),Path.GetFullPath(gitDir))||
            await Read(candidate,"rev-parse","--is-shallow-repository")!="false"||
            await Read(candidate,"remote")!="upstream")
            throw new InitException("Public object isolation failed.");
        // Check the actual store as well as asking clone to reject shallow sources.
        // Missing historical commits must never be treated as a successful scan.
        if(await Read(candidate,"rev-parse","--is-shallow-repository")!="false")
            throw new InitException("Shallow public history is unsupported.");
    }

    private static async Task Apply(string root,string gitDir,byte[] old,string scratch,string candidate,string url,Plan plan)
    {
        string config=Path.Combine(gitDir,"config"), target=Path.Combine(gitDir,"gitpublish"), lockPath=config+".lock";
        string stage=Path.Combine(gitDir,"gitpublish-stage-"+Guid.NewGuid().ToString("N"));
        // Exclusive Git config lock; stage and retain only our own private data.
        using var locked=new FileStream(lockPath,FileMode.CreateNew,FileAccess.Write,FileShare.None);
        bool ownsLock=true, retainStage=false;
        try
        {
            if(Hash(File.ReadAllBytes(config))!=Hash(old)||Directory.Exists(target)) throw new InitException("Local config changed.");
            Directory.CreateDirectory(stage);
            if(!OperatingSystem.IsWindows()) File.SetUnixFileMode(stage,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute);
            string newConfig=Path.Combine(stage,"config.new");
            File.WriteAllBytes(newConfig,old);
            File.WriteAllBytes(Path.Combine(stage,"config.original"),old);
            if(!OperatingSystem.IsWindows()) File.SetUnixFileMode(Path.Combine(stage,"config.original"),UnixFileMode.UserRead|UnixFileMode.UserWrite);
            foreach(var item in new[]{("remote.upstream.url",url),("remote.upstream.fetch","+refs/heads/*:refs/remotes/upstream/*"),
                  ("remote.upstream.pushurl","gitpublish-disabled://private-checkout"),("remote.pushDefault","origin")})
                await Require(root,"config","--file",newConfig,item.Item1,item.Item2);
            byte[] changed=File.ReadAllBytes(newConfig);
            File.Delete(newConfig);
            // Clone only the already verified public store, never corporate objects.
            await RequirePublic(scratch,"clone","--reject-shallow","--no-checkout","--no-local","--no-tags","--origin","upstream","--template=","--",candidate,Path.Combine(stage,"public"));
            string paired=Path.Combine(stage,"public");
            await Require(paired,"remote","set-url","upstream",url);
            if(plan.PublicHead is null)await Require(paired,"symbolic-ref","HEAD","refs/heads/"+plan.Branch);
            await ValidateIsolation(paired);
            if(await RequireBranch(paired)!=plan.Branch)
                throw new InitException("Paired public branch changed or is not a branch.");
            if(await Read(paired,"rev-parse","--show-object-format")!=plan.ObjectFormat)
                throw new InitException("Paired public object format changed.",3);
            if(plan.PublicHead is null && (await Read(paired,"for-each-ref","--format=%(refname)")).Length!=0)
                throw new InitException("Paired empty repository contains unexpected refs.");
            if(plan.PublicHead is not null && await Read(paired,"rev-parse","HEAD")!=plan.PublicHead)
                throw new InitException("Paired public tip changed.");
            File.WriteAllText(Path.Combine(stage,"state.json"),JsonSerializer.Serialize(new State(plan.PlanId,Hash(old),Hash(changed),plan.Branch,
                plan.PrivateHead,plan.PublicHead,plan.PolicyFingerprint,plan.Disposition),JsonOptions));
            // Scratch is no longer needed. Refuse before installing the pair if cleanup fails.
            DeleteOwned(scratch);
            // Metadata installed first: a crash before config replacement is detectable and rollbackable.
            Directory.Move(stage,target);
            if(!OperatingSystem.IsWindows()) File.SetUnixFileMode(lockPath,File.GetUnixFileMode(config));
            locked.Write(changed); locked.Flush(true); locked.Dispose();
            File.Move(lockPath,config,true); ownsLock=false;
        }
        catch(GitTerminationException) { retainStage=true; throw; }
        catch(GitResourceLimitException ex)
        {
            try { DeleteOwned(stage); }
            catch(Exception cleanup) when(cleanup is IOException or UnauthorizedAccessException)
            {
                retainStage=true;
                throw new GitResourceLimitException(ex.Message+" Owned staging cleanup incomplete; review private metadata.");
            }
            throw;
        }
        finally
        {
            locked.Dispose();
            if(ownsLock && File.Exists(lockPath)) File.Delete(lockPath);
            if(!retainStage && Directory.Exists(stage)) DeleteOwned(stage);
        }
    }
    private static void Rollback(string root,string gitDir)
    {
        string target=Path.Combine(gitDir,"gitpublish"), config=Path.Combine(gitDir,"config");
        if(!Directory.Exists(target)||(File.GetAttributes(target)&FileAttributes.ReparsePoint)!=0)
            throw new InitException("No managed initialization to roll back.");
        if(File.Exists(Path.Combine(target,"sync.json"))||File.Exists(Path.Combine(target,"sync.pending.json")))throw new InitException("Synchronization exists; rollback requires review.");
        if (CommitSafety.HasManagedHooks(gitDir)) throw new InitException("Uninstall managed hooks before rollback.");
        State s=JsonSerializer.Deserialize<State>(File.ReadAllText(Path.Combine(target,"state.json")),JsonOptions)
            ?? throw new InitException("Invalid initialization state.");
        byte[] old=File.ReadAllBytes(Path.Combine(target,"config.original"));
        if(Hash(old)!=s.OriginalHash) throw new InitException("Backup integrity failed.");
        string lockPath=config+".lock";
        using var locked=new FileStream(lockPath,FileMode.CreateNew,FileAccess.Write,FileShare.None);
        bool ownsLock=true;
        try
        {
            string current=Hash(File.ReadAllBytes(config));
            if(current!=s.ConfiguredHash&&current!=s.OriginalHash)
                throw new InitException("Git config changed after initialization; refusing to overwrite it.");
            if(current==s.ConfiguredHash)
            {
                if(!OperatingSystem.IsWindows()) File.SetUnixFileMode(lockPath,File.GetUnixFileMode(config));
                locked.Write(old);locked.Flush(true);locked.Dispose();
                File.Move(lockPath,config,true); ownsLock=false;
            }
            else { locked.Dispose(); File.Delete(lockPath); ownsLock=false; }
            Directory.Move(target,Path.Combine(gitDir,"gitpublish-rollback-"+Guid.NewGuid().ToString("N")));
        }
        finally {locked.Dispose(); if(ownsLock && File.Exists(lockPath)) File.Delete(lockPath);}
    }
    internal static void DeleteOwned(string path)
    {
        for(int attempt=0;;attempt++)
        {
            if(!Directory.Exists(path)) return;
            try
            {
                // Git pack files are read-only on Windows. Retry only owned paths,
                // after confirmed Git shutdown, for transient sharing violations.
                if(OperatingSystem.IsWindows())
                    foreach(string file in Directory.EnumerateFiles(path,"*",SearchOption.AllDirectories))
                        File.SetAttributes(file,FileAttributes.Normal);
                Directory.Delete(path,true);
                return;
            }
            catch(Exception ex) when(OperatingSystem.IsWindows() && attempt<5 &&
                (ex is IOException or UnauthorizedAccessException))
            { Thread.Sleep(200*(attempt+1)); }
        }
    }
    internal static async Task<string> RequirePublic(string scratch,params string[] args)
    {
        var r=await Git.RunPublicAsync(scratch,args);
        if(r.ExitCode!=0) throw new InitException(args[0]=="clone"
            ? "Isolated public clone failed; shallow history is unsupported. Verify complete history, anonymous access and TLS trust."
            : "Isolated public Git operation failed; verify anonymous access and TLS trust.",7);
        return r.Output;
    }
    internal static async Task<string> Require(string dir,params string[] args)
    {
        var r=await Git.RunAsync(dir,args);
        if(r.ExitCode!=0) throw new InitException("Git operation failed; verify access and repository state.",7);
        return r.Output;
    }
    private static async Task<string> RequireBranch(string dir)=>
        await Git.ReadBranchAsync(dir)??throw new InitException("Unsupported or detached branch.");
    internal static async Task<string> Read(string dir,params string[] args)=>Git.WithoutFinalLf(await Require(dir,args));
    internal static async Task<string> ReadSingle(string dir,params string[] args)
    {
        string s=await Read(dir,args);
        if(s.Length==0||s.Contains('\n')||s.Contains('\r')) throw new InitException("Multiple or invalid remote addresses.",3);
        return s;
    }
    internal static string Hash(byte[] value)=>Convert.ToHexString(SHA256.HashData(value)).ToLowerInvariant();
    private static void Print<T>(T data,bool json)
    {
        if(json)
        {
            var output=JsonSerializer.SerializeToNode(data,JsonOptions)!.AsObject();
            output["schemaVersion"]=1;
            Console.WriteLine(output.ToJsonString(JsonOptions));
        }
        else
        {
            using var doc=JsonDocument.Parse(JsonSerializer.Serialize(data,JsonOptions));
            foreach(var prop in doc.RootElement.EnumerateObject()) Console.WriteLine($"{prop.Name}: {prop.Value}");
        }
    }
}
