// Keeping the window and its engine current, from inside the window.
//
// A release here keeps its number while its packages are rebuilt - v1.0.8 is
// OpenCore 1.0.8, however many times it is republished - so "is there an
// update" cannot be answered by comparing numbers. It is answered by the
// commit a package was built from: the release carries update.json, naming
// its commit, when it was built, and the SHA-256 of every file, and this
// build carries its own commit and build time in its assembly metadata.
//
// Installing is the program's own: the package is downloaded by this process,
// so no quarantine mark is put on it and the first-run warnings do not come
// back. It is refused unless its hash is the one update.json names. The swap
// happens after the window has closed, by a short script it leaves behind,
// and it replaces the two programs only - an EFI, a report or anything else a
// person made beside them stays where it is.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;

namespace Shell.Engine;

public sealed class UpdateAsset
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("sha256")] public string Sha256 { get; set; } = "";
    [JsonPropertyName("size")] public long Size { get; set; }
}

public sealed class UpdateInfo
{
    [JsonPropertyName("tag")] public string Tag { get; set; } = "";
    [JsonPropertyName("commit")] public string Commit { get; set; } = "";
    [JsonPropertyName("built")] public string Built { get; set; } = "";
    // when the commit itself was made. "built" is the clock of the machine that
    // made the packages: an old commit built again today is not newer
    [JsonPropertyName("committed")] public string Committed { get; set; } = "";
    [JsonPropertyName("summary")] public List<string> Summary { get; set; } = new();
    [JsonPropertyName("assets")] public List<UpdateAsset> Assets { get; set; } = new();
}

public sealed class UpdateSettings
{
    [JsonPropertyName("check_at_start")] public bool CheckAtStart { get; set; } = true;
}

[JsonSerializable(typeof(UpdateInfo))]
[JsonSerializable(typeof(UpdateSettings))]
public partial class UpdateJson : JsonSerializerContext
{
}

public static class Updater
{
    const string Repo = "yusufklncc/Hackintosh-for-All-Computers";
    public const string ReleasePage = $"https://github.com/{Repo}/releases/latest";
    // "latest" follows whichever tag is newest, so a v1.0.9 is found by a
    // window built as v1.0.8 without anything here naming it
    const string Manifest = $"https://github.com/{Repo}/releases/latest/download/update.json";
    // for testing the whole loop against a local server; nobody else sets it
    static readonly string? Base = Environment.GetEnvironmentVariable("HACKINTOSH_UPDATE_BASE");
    static string ManifestUrl => Base is null ? Manifest : $"{Base}/update.json";
    static string AssetUrl(string tag, string asset) => Base is null
        ? $"https://github.com/{Repo}/releases/download/{tag}/{asset}" : $"{Base}/{asset}";

    static string? Metadata(string key) =>
        Assembly.GetEntryAssembly()?.GetCustomAttributes<AssemblyMetadataAttribute>()
            .FirstOrDefault(a => a.Key == key)?.Value;

    /// <summary>The commit this window was built from, or null for a build
    /// that does not know - then nothing is offered, because "newer" cannot be
    /// told from "different".</summary>
    public static string? Commit
    {
        get
        {
            var version = Assembly.GetEntryAssembly()?
                .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
            var plus = version?.IndexOf('+') ?? -1;
            return plus >= 0 && version!.Length > plus + 7 ? version[(plus + 1)..] : null;
        }
    }

    public static DateTimeOffset? Built =>
        DateTimeOffset.TryParse(Metadata("BuildTime"), out var at) ? at : null;

    /// <summary>When the commit this was built from was made, where that is known.</summary>
    public static DateTimeOffset? Committed =>
        DateTimeOffset.TryParse(Metadata("CommitTime"), out var at) ? at : null;

    /// <summary>A sentence for the About pane: what this build is.</summary>
    public static string Describe() => Commit is { } c
        ? $"This build: {c[..Math.Min(7, c.Length)]}"
          + (Built is { } b ? $", built {b.UtcDateTime:yyyy-MM-dd HH:mm} UTC" : "")
        : "This build does not know which commit it came from, so it cannot tell a newer one.";

    // --- settings -----------------------------------------------------------

    static string SettingsFile => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
        "Hackintosh EFI Builder", "settings.json");

    public static UpdateSettings Settings
    {
        get
        {
            try
            {
                return JsonSerializer.Deserialize(File.ReadAllText(SettingsFile),
                                                  UpdateJson.Default.UpdateSettings) ?? new();
            }
            catch (Exception) { return new(); }
        }
        set
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(SettingsFile)!);
                File.WriteAllText(SettingsFile, JsonSerializer.Serialize(value, UpdateJson.Default.UpdateSettings));
            }
            catch (Exception) { /* a setting that cannot be saved is one that resets */ }
        }
    }

    // --- checking -----------------------------------------------------------

    static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(20) };

    static Updater()
    {
        Http.DefaultRequestHeaders.UserAgent.ParseAdd("HackintoshEFIBuilder-updater");
    }

    /// <summary>(newer release or null, what was found). Never throws.</summary>
    public static async Task<(UpdateInfo? newer, string said)> Check()
    {
        if (Commit is null) return (null, Describe());
        UpdateInfo? info;
        try
        {
            var text = await Http.GetStringAsync(ManifestUrl);
            info = JsonSerializer.Deserialize(text, UpdateJson.Default.UpdateInfo);
        }
        catch (TaskCanceledException)
        {
            // A firewall that asks about each new program (LuLu, Little
            // Snitch) holds the connection open until it is answered, and a
            // rebuilt program is a new one to it: no error, only no answer.
            return (null, $"GitHub did not answer within {Http.Timeout.TotalSeconds:0} seconds. "
                        + "If a firewall is asking whether this program may connect, allow it and check again.");
        }
        catch (Exception e)
        {
            return (null, $"Could not ask GitHub: {e.Message}");
        }
        if (info is null || info.Commit.Length == 0)
            return (null, "The release names no commit, so there is nothing to compare.");
        return Newer(info, Commit, Built, Committed)
            ? (info, $"{info.Tag} has a newer build: {info.Commit[..7]}.")
            : (null, $"Up to date: {info.Tag}, built from {info.Commit[..7]}.");
    }

    /// <summary>Whether a release is newer than this build. Different is not
    /// enough: a window built from a later commit than the release must not
    /// be offered the release as an update.</summary>
    public static bool Newer(UpdateInfo info, string? commit, DateTimeOffset? built,
                             DateTimeOffset? committed = null)
    {
        if (commit is null || info.Commit.Length == 0) return false;
        if (commit.StartsWith(info.Commit, StringComparison.OrdinalIgnoreCase)
            || info.Commit.StartsWith(commit, StringComparison.OrdinalIgnoreCase))
            return false;
        // two commits in order say it outright, whenever either was built
        if (committed is { } mine && DateTimeOffset.TryParse(info.Committed, out var theirs))
            return theirs > mine;
        if (built is null || !DateTimeOffset.TryParse(info.Built, out var released)) return true;
        return released > built.Value;
    }

    // --- installing ---------------------------------------------------------

    /// <summary>The release file this system takes, and where it goes.</summary>
    public static (string? asset, string? target, string why) Plan()
    {
        var rid = RuntimeInformation.RuntimeIdentifier;
        if (OperatingSystem.IsMacOS())
        {
            var bundle = Places.Bundle;
            return bundle is null
                ? (null, null, "This is not running from a .app, so there is nothing to replace.")
                : ($"HackintoshEFIBuilder-{rid}.zip", bundle, "");
        }
        if (OperatingSystem.IsLinux() && Image(Environment.GetEnvironmentVariable("APPIMAGE"),
                Environment.GetEnvironmentVariable("APPDIR"), AppContext.BaseDirectory) is { } image)
            return ($"HackintoshEFIBuilder-{rid}.AppImage", image, "");
        return ($"HackintoshEFIBuilder-{rid}.zip", AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar), "");
    }

    /// <summary>The AppImage this runs out of, or null. APPIMAGE is inherited: a
    /// terminal or an editor that is one passes its own on to what it starts, and
    /// that one is not this program's to replace.</summary>
    public static string? Image(string? image, string? mount, string running)
    {
        if (string.IsNullOrEmpty(image) || string.IsNullOrEmpty(mount)) return null;
        var inside = Path.GetFullPath(mount).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        return Path.GetFullPath(running).StartsWith(inside, StringComparison.Ordinal) ? image : null;
    }

    /// <summary>Whether the swap can be made where it is made: beside a .app or an
    /// AppImage, which are replaced as one thing, and inside a folder of programs,
    /// where two of them are.</summary>
    public static bool Writable(string target)
    {
        var one = File.Exists(target) || target.TrimEnd('/').EndsWith(".app", StringComparison.OrdinalIgnoreCase);
        var folder = one ? Path.GetDirectoryName(target.TrimEnd('/'))! : target;
        try
        {
            var probe = Path.Combine(folder, $".update-probe-{Environment.ProcessId}");
            File.WriteAllText(probe, "");
            File.Delete(probe);
            return true;
        }
        catch (Exception) { return false; }
    }

    /// <summary>Where the swap says what went wrong, for the window that opens next.</summary>
    static string FailedFile => Path.Combine(Path.GetDirectoryName(SettingsFile)!, "update-failed.txt");

    /// <summary>What the last swap said when it failed, once, or null.</summary>
    public static string? Failed()
    {
        try
        {
            if (!File.Exists(FailedFile)) return null;
            var said = File.ReadAllText(FailedFile).Trim();
            File.Delete(FailedFile);
            return said.Length > 0 ? said : "it did not say why.";
        }
        catch (Exception) { return null; }
    }

    /// <summary>Download, check and stage an update. Returns (script to run
    /// after the window closes, complaint). progress gets (bytes, total).</summary>
    public static async Task<(string? script, string complaint)> Stage(
        UpdateInfo info, Action<long, long> progress, CancellationToken stop = default)
    {
        var (asset, target, why) = Plan();
        if (asset is null || target is null) return (null, why);
        var listed = info.Assets.FirstOrDefault(a => a.Name == asset);
        if (listed is null) return (null, $"The release has no {asset} for this system.");
        if (!Writable(target))
            return (null, "This program sits somewhere it cannot write to, so it cannot replace "
                        + "itself. The release page has the new package.");

        var work = Path.Combine(Path.GetTempPath(), $"hackintosh-update-{Environment.ProcessId}");
        var file = Path.Combine(work, asset);
        if (await Download(AssetUrl(info.Tag, asset), file, listed.Size, progress, stop) is { } stopped)
            return (null, stopped);

        try
        {
            if (await Refused(file, listed) is { } refused) return (null, refused);
            return (Script(file, target, work), "");
        }
        catch (Exception e)
        {
            return (null, $"The new package could not be unpacked: {e.Message}");
        }
    }

    /// <summary>One file. Why it did not come, or null when it did.</summary>
    public static async Task<string?> Download(string url, string file, long size,
                                               Action<long, long> progress, CancellationToken stop = default)
    {
        try
        {
            var work = Path.GetDirectoryName(file)!;
            if (Directory.Exists(work)) Directory.Delete(work, true);
            Directory.CreateDirectory(work);
            // HttpClient's own limit ends with the headers: a body that stopped
            // coming was waited on for ever. This one starts again at every read.
            using var quiet = CancellationTokenSource.CreateLinkedTokenSource(stop);
            using var response = await Http.GetAsync(url, HttpCompletionOption.ResponseHeadersRead, quiet.Token);
            response.EnsureSuccessStatusCode();
            var total = response.Content.Headers.ContentLength ?? size;
            await using var from = await response.Content.ReadAsStreamAsync(quiet.Token);
            await using var to = File.Create(file);
            var buffer = new byte[1 << 20];
            long done = 0;
            while (true)
            {
                quiet.CancelAfter(Patience);
                var n = await from.ReadAsync(buffer, quiet.Token);
                quiet.CancelAfter(Timeout.InfiniteTimeSpan);
                if (n <= 0) return null;
                await to.WriteAsync(buffer.AsMemory(0, n), quiet.Token);
                done += n;
                progress(done, total);
            }
        }
        catch (OperationCanceledException)
        {
            return $"The download stopped: nothing came for {Patience.TotalSeconds:0} seconds.";
        }
        catch (Exception e)
        {
            return $"The download stopped: {e.Message}";
        }
    }

    /// <summary>How long a download may say nothing. Tests make it shorter.</summary>
    public static TimeSpan Patience = TimeSpan.FromSeconds(60);

    /// <summary>Why a file is not the one the release lists, or null when it is.</summary>
    public static async Task<string?> Refused(string file, UpdateAsset listed)
    {
        await using var check = File.OpenRead(file);
        var got = Convert.ToHexString(await SHA256.HashDataAsync(check)).ToLowerInvariant();
        var want = listed.Sha256.ToLowerInvariant();
        return want.Length == 64 && got == want ? null
            : $"{listed.Name} is not the file the release lists (expected "
            + $"{(want.Length > 12 ? want[..12] : "a hash, and there is none")}, got {got[..12]}); nothing was changed.";
    }

    static string Sh(string text) => "'" + text.Replace("'", "'\\''") + "'";

    /// <summary>Unpack the package and write the script that swaps it in once
    /// this process has gone. Only the programs are replaced.</summary>
    /// <remarks>The new one is put beside the old one, whole, before the old one
    /// moves; the old one is moved and not deleted; and whatever fails puts it back
    /// and opens it. It used to be deleted first, and a full disk left no program.</remarks>
    public static string Script(string package, string target, string work, int? wait = null,
                                string? failed = null, string? open = null)
    {
        var pid = wait ?? Environment.ProcessId;
        failed ??= FailedFile;
        var tag = $"update-{pid}";
        var unpacked = Path.Combine(work, "new");
        Directory.CreateDirectory(Path.GetDirectoryName(failed)!);
        if (OperatingSystem.IsWindows())
        {
            System.IO.Compression.ZipFile.ExtractToDirectory(package, unpacked);
            var script = Path.Combine(work, "update.ps1");
            string Ps(string text) => "'" + text.Replace("'", "''") + "'";
            // with the mark in front: PowerShell 5.1 reads a file without one in the
            // system's code page, and a path with a letter outside it was another path
            File.WriteAllText(script, $$"""
                $ErrorActionPreference = 'Stop'
                $target = {{Ps(target)}}
                $new = {{Ps(unpacked)}}
                $names = 'EFIBuilderEngine', 'HackintoshEFIBuilder.exe'
                try { Wait-Process -Id {{pid}} -Timeout 120 } catch { }
                $moved = @()
                try {
                    foreach ($n in $names) {
                        if (-not (Test-Path -LiteralPath "$new\$n")) { throw "$n is not in the package" }
                        Copy-Item -LiteralPath "$new\$n" "$target\$n.{{tag}}" -Recurse -Force
                        $have = (Get-ChildItem -LiteralPath "$target\$n.{{tag}}" -Recurse -File -Force | Measure-Object Length -Sum).Sum
                        $want = (Get-ChildItem -LiteralPath "$new\$n" -Recurse -File -Force | Measure-Object Length -Sum).Sum
                        if ($have -ne $want) { throw "$n was not copied whole" }
                    }
                    foreach ($n in $names) {
                        if (Test-Path -LiteralPath "$target\$n") {
                            # a scanner holds a file for a moment after it is closed
                            for ($i = 0; ; $i++) {
                                try { Rename-Item -LiteralPath "$target\$n" "$n.old-{{pid}}"; break }
                                catch { if ($i -ge 20) { throw }; Start-Sleep -Milliseconds 500 }
                            }
                            $moved += $n
                        }
                        Rename-Item -LiteralPath "$target\$n.{{tag}}" $n
                    }
                } catch {
                    $why = $_.Exception.Message
                    foreach ($n in $moved) {
                        if (Test-Path -LiteralPath "$target\$n.old-{{pid}}") {
                            if (Test-Path -LiteralPath "$target\$n") { Remove-Item -LiteralPath "$target\$n" -Recurse -Force -ErrorAction SilentlyContinue }
                            Rename-Item -LiteralPath "$target\$n.old-{{pid}}" $n -ErrorAction SilentlyContinue
                        }
                    }
                    [IO.File]::WriteAllText({{Ps(failed)}}, $why)
                }
                foreach ($n in $names) {
                    foreach ($left in "$target\$n.{{tag}}", "$target\$n.old-{{pid}}") {
                        if (Test-Path -LiteralPath $left) { Remove-Item -LiteralPath $left -Recurse -Force -ErrorAction SilentlyContinue }
                    }
                }
                {{open ?? "Start-Process -FilePath \"$target\\HackintoshEFIBuilder.exe\""}}
                """, new System.Text.UTF8Encoding(true));
            return script;
        }

        // what follows is the same on both: the pieces, where each goes, and how
        // one is copied and opened
        string start, copy, check = ":";
        (string from, string to)[] pieces;
        if (OperatingSystem.IsMacOS())
        {
            Directory.CreateDirectory(unpacked);
            // ditto, as the package was made with: a zip library drops the
            // symlinks inside the engine's Python.framework, and the bundle's
            // signature with them
            using (var p = Process.Start("ditto", new[] { "-x", "-k", package, unpacked }))
            {
                p!.WaitForExit();
                if (p.ExitCode != 0) throw new IOException("ditto could not unpack it");
            }
            var app = Directory.GetDirectories(unpacked, "*.app").FirstOrDefault()
                      ?? throw new IOException("no .app in the package");
            pieces = new[] { (app, target.TrimEnd('/')) };
            copy = "ditto";
            check = "codesign --verify --deep --strict";
            start = $"open {Sh(target.TrimEnd('/'))}";
        }
        else if (package.EndsWith(".AppImage", StringComparison.Ordinal))
        {
            pieces = new[] { (package, target) };
            copy = "cp";
            start = $"chmod +x {Sh(target)}; {Sh(target)} >/dev/null 2>&1 &";
        }
        else
        {
            Directory.CreateDirectory(unpacked);
            using (var p = Process.Start("unzip", new[] { "-q", package, "-d", unpacked }))
            {
                p!.WaitForExit();
                if (p.ExitCode != 0) throw new IOException("unzip could not unpack it");
            }
            pieces = new[] { "EFIBuilderEngine", "HackintoshEFIBuilder" }
                .Select(n => (Path.Combine(unpacked, n), Path.Combine(target, n))).ToArray();
            copy = "cp -R";
            start = $"{Sh(Path.Combine(target, "HackintoshEFIBuilder"))} >/dev/null 2>&1 &";
        }
        // in the folder of what it replaces, so that putting it in place is a rename
        string Beside(string to, string word) =>
            Path.Combine(Path.GetDirectoryName(to)!, $".{Path.GetFileName(to)}.{word}-{pid}");
        var sh = new System.Text.StringBuilder();
        void Line(string text) => sh.Append(text).Append('\n');
        Line("#!/bin/sh");
        Line("fail() {");
        foreach (var (_, to) in pieces)
        {
            // only what was moved aside comes back, and over whatever half came in
            Line($"  if [ -e {Sh(Beside(to, "old"))} ]; then rm -rf {Sh(to)}; mv {Sh(Beside(to, "old"))} {Sh(to)}; fi");
            Line($"  rm -rf {Sh(Beside(to, "new"))}");
        }
        Line($"  printf '%s\\n' \"$1\" > {Sh(failed)}");
        Line($"  {open ?? start}");
        Line("  exit 1");
        Line("}");
        Line($"n=0; while kill -0 {pid} 2>/dev/null && [ $n -lt 400 ]; do sleep 0.3; n=$((n+1)); done");
        foreach (var (from, to) in pieces)
        {
            Line($"rm -rf {Sh(Beside(to, "new"))}");
            Line($"{copy} {Sh(from)} {Sh(Beside(to, "new"))} || fail 'the new program could not be copied. There may not be room for it.'");
            Line($"{check} {Sh(Beside(to, "new"))} || fail 'the new program was not whole after it was copied.'");
        }
        foreach (var (_, to) in pieces)
        {
            Line($"if [ -e {Sh(to)} ]; then mv {Sh(to)} {Sh(Beside(to, "old"))} || fail 'the old program could not be moved aside.'; fi");
            Line($"mv {Sh(Beside(to, "new"))} {Sh(to)} || fail 'the new program could not be put in place.'");
        }
        Line(open ?? start);
        foreach (var (_, to) in pieces) Line($"rm -rf {Sh(Beside(to, "old"))}");
        var path = Path.Combine(work, "update.sh");
        File.WriteAllText(path, sh.ToString());
        return path;
    }

    /// <summary>Start the swap script on its own, before the window quits.</summary>
    public static bool Launch(string script)
    {
        try
        {
            var info = OperatingSystem.IsWindows()
                ? new ProcessStartInfo("powershell",
                    new[] { "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", script })
                : new ProcessStartInfo("/bin/sh", new[] { script });
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            return Process.Start(info) is not null;
        }
        catch (Exception) { return false; }
    }
}
