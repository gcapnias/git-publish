using System.Security.Cryptography;
using System.Text;

internal sealed class PublicationPolicy
{
    private readonly List<(string Path, bool Directory)> rules = new();
    public string Fingerprint { get; }

    public PublicationPolicy(string text)
    {
        Fingerprint = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text))).ToLowerInvariant();
        foreach (string raw in text.Replace("\r\n", "\n").Split('\n'))
        {
            if (string.IsNullOrWhiteSpace(raw) || raw.StartsWith('#')) continue;
            if (raw != raw.Trim() || !raw.StartsWith('/') || raw.Length < 2)
                throw new InitException("Invalid filter: use anchored literal paths or directory prefixes.", 3);
            bool directory = raw.EndsWith('/');
            string path = raw[1..].TrimEnd('/');
            if (raw.EndsWith("//") || path.Contains('!') || path.Contains('[') || path.Contains(']'))
                throw new InitException("Unsupported filter syntax.", 3);
            ValidatePath(path);
            rules.Add((path, directory));
        }
    }

    public bool IsProtected(string path) =>
        path.Equals(".gitpublishignore", StringComparison.OrdinalIgnoreCase) ||
        path.Equals(".gitpublish", StringComparison.OrdinalIgnoreCase) ||
        path.StartsWith(".gitpublish/", StringComparison.OrdinalIgnoreCase) ||
        rules.Any(r => path.Equals(r.Path, StringComparison.OrdinalIgnoreCase) ||
            (r.Directory && path.StartsWith(r.Path + "/", StringComparison.OrdinalIgnoreCase)));

    public static void ValidatePath(string path)
    {
        if (path.Length == 0 || path.Length > 1024 || path.Any(c => char.IsControl(c) || "\\:*?\"<>|".Contains(c)))
            throw new InitException("Unsupported or ambiguous Git path.", 3);
        foreach (var part in path.Split('/'))
        {
            // Git trees can encode names larger than common filesystem components.
            if (Encoding.UTF8.GetByteCount(part) > 255)
                throw new InitException("Git path component exceeds the 255-byte UTF-8 limit.", 3);
            string stem = part.Split('.')[0].ToUpperInvariant();
            if (part is "" or "." or ".." || part.Equals(".git", StringComparison.OrdinalIgnoreCase) ||
                part.EndsWith('.') || part.EndsWith(' ') ||
                stem is "CON" or "PRN" or "AUX" or "NUL" ||
                (stem.Length == 4 && (stem.StartsWith("COM") || stem.StartsWith("LPT")) &&
                 "123456789¹²³".Contains(stem[3])))
                throw new InitException("Unsupported or ambiguous Git path.", 3);
        }
    }
}

internal class InitException(string message, int exitCode = 4) : Exception(message)
{
    public int ExitCode { get; } = exitCode;
}
