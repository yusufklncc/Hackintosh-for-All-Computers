// What the updater does, done. See Updater.csproj.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using Shell.Engine;

public static class Program
{
    public static string? ShotsTo => null;      // Places asks
    static int _failed;

    static void Check(string what, bool ok, string detail = "")
    {
        Console.WriteLine($"  {(ok ? "ok  " : "FAIL")}  {what}" + (ok ? "" : $"   {detail}"));
        if (!ok) _failed++;
    }

    static string Root = "";
    static int _n;

    static string Dir(string name)
    {
        var d = Path.Combine(Root, $"{++_n}", name);
        Directory.CreateDirectory(d);
        return d;
    }

    static void Put(string path, string text)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, text);
    }

    static string Read(string path) => File.Exists(path) ? File.ReadAllText(path) : "(gone)";

    static (int code, string said) Run(string program, params string[] args)
    {
        var info = new ProcessStartInfo(program, args) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        using var p = Process.Start(info)!;
        var error = p.StandardError.ReadToEndAsync();
        var text = p.StandardOutput.ReadToEnd();
        p.WaitForExit();
        return (p.ExitCode, text + error.Result);
    }

    static readonly bool Win = OperatingSystem.IsWindows(), Mac = OperatingSystem.IsMacOS();
    static string Window => Win ? "HackintoshEFIBuilder.exe" : "HackintoshEFIBuilder";

    // a package, and a program it replaces, in the shape this system has
    static (string package, string target) Set(string where, string version = "new")
    {
        var make = Dir("make");
        var package = Path.Combine(Dir("package"), "package.zip");
        if (Mac)
        {
            void App(string at, string v)
            {
                Put(Path.Combine(at, "Contents/MacOS/HackintoshEFIBuilder"), $"#!/bin/sh\n# {v}\n");
                Run("chmod", "+x", Path.Combine(at, "Contents/MacOS/HackintoshEFIBuilder"));
                Put(Path.Combine(at, "Contents/Resources/EFIBuilderEngine/engine"), v);
                Put(Path.Combine(at, "Contents/Info.plist"), "<plist version=\"1.0\"><dict><key>CFBundleExecutable</key><string>HackintoshEFIBuilder</string><key>CFBundleIdentifier</key><string>test.updater</string></dict></plist>");
                Run("codesign", "--force", "--deep", "-s", "-", at);
            }
            App(Path.Combine(make, "Hackintosh EFI Builder.app"), version);
            Run("ditto", "-c", "-k", make, package);
            var target = Path.Combine(where, "Hackintosh EFI Builder.app");
            App(target, "old");
            return (package, target);
        }
        foreach (var (at, v) in new[] { (make, version), (where, "old") })
        {
            Put(Path.Combine(at, "EFIBuilderEngine", "engine"), v);
            Put(Path.Combine(at, "EFIBuilderEngine", "_internal", $"only-in-{v}"), v);
            Put(Path.Combine(at, Window), v);
        }
        Put(Path.Combine(where, "EFI", "OC", "config.plist"), "the person's");
        ZipFile.CreateFromDirectory(make, package);
        return (package, where);
    }

    static string Engine(string target) => Read(Mac
        ? Path.Combine(target, "Contents/Resources/EFIBuilderEngine/engine")
        : Path.Combine(target, "EFIBuilderEngine", "engine"));

    // a process that has ended, so that the script does not wait
    static int Gone()
    {
        using var p = Process.Start(new ProcessStartInfo(Win ? "cmd" : "/bin/sh", Win ? new[] { "/c", "exit" } : new[] { "-c", ":" }))!;
        p.WaitForExit();
        return p.Id;
    }

    static (int code, string said) Swap(string script) => Win
        ? Run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script)
        : Run("/bin/sh", script);

    static string[] Left(string target) => Directory.GetFileSystemEntries(Mac ? Path.GetDirectoryName(target)! : target)
        .Select(p => Path.GetFileName(p)!).Where(n => n.Contains("-") || n.StartsWith('.')).ToArray();

    static (string script, string failed, string opened, string target) Ready(string name, string? version = null)
    {
        var where = Dir(name);
        var (package, target) = Set(where, version ?? "new");
        var work = Dir("work");
        var failed = Path.Combine(Dir("settings"), "update-failed.txt");
        var opened = Path.Combine(Dir("opened"), "yes");
        var open = Win ? $"[IO.File]::WriteAllText('{opened.Replace("'", "''")}', 'yes')" : $"echo yes > '{opened.Replace("'", "'\\''")}'";
        return (Updater.Script(package, target, work, Gone(), failed, open), failed, opened, target);
    }

    static async Task<int> Main()
    {
        Root = Path.Combine(Path.GetTempPath(), $"updater-tests-{Environment.ProcessId}");
        Directory.CreateDirectory(Root);
        Environment.SetEnvironmentVariable("APPIMAGE", null);
        try
        {
            Swaps();
            WhichIsNewer();
            WhatItReplaces();
            await WhatItBelieves();
            await ADownloadThatStops();
        }
        finally
        {
            try { Directory.Delete(Root, true); } catch (Exception) { }
        }
        Console.WriteLine(_failed == 0 ? "\n  all good" : $"\n  {_failed} failed");
        return _failed == 0 ? 0 : 1;
    }

    static void Swaps()
    {
        // names a person has: spaces, letters of their own, and what a shell would run
        foreach (var name in new[] { "plain", "with spaces", "Çağrı'nın klasörü", "odd $(touch PWNED) `touch PWNED` dir", "a;b&c" })
        {
            var (script, failed, opened, target) = Ready(name);
            var (code, said) = Swap(script);
            Check($"the new program is there, in a folder called {name}", code == 0 && Engine(target) == "new", $"{code} {said} {Engine(target)}");
            Check("  and was opened, with nothing to report", Read(opened).Trim() == "yes" && !File.Exists(failed), Read(failed));
            Check("  and nothing of the swap is left beside it", Left(target).Length == 0, string.Join(", ", Left(target)));
            if (!Mac)
            {
                Check("  and nothing of the old engine is in the new one", Directory.GetFiles(Path.Combine(target, "EFIBuilderEngine", "_internal")).Length == 1);
                Check("  and the person's EFI is as it was", Read(Path.Combine(target, "EFI", "OC", "config.plist")) == "the person's");
            }
            else Check("  and its signature is whole", Run("codesign", "--verify", "--deep", "--strict", target).code == 0);
        }
        Check("nothing in a path was run", !File.Exists("PWNED") && !Directory.GetFiles(Root, "PWNED", SearchOption.AllDirectories).Any());

        // every step that can fail, failing: a command of its own in front of it
        if (Win)
        {
            foreach (var (what, at, with) in new[] {
                ("the copy fails", "Copy-Item -LiteralPath", "throw 'no room'; Copy-Item -LiteralPath"),
                ("the old one cannot be moved", "try { Rename-Item -LiteralPath \"$target\\$n\" \"$n.old", "$i = 20; try { throw 'held'; Rename-Item -LiteralPath \"$target\\$n\" \"$n.old"),
                ("the new one cannot be put in place", "                        Rename-Item -LiteralPath \"$target\\$n.update", "if ($n -like '*.exe') { throw 'stopped' }; Rename-Item -LiteralPath \"$target\\$n.update"),
            })
            {
                var (script, failed, opened, target) = Ready("fails");
                var text = File.ReadAllText(script);
                if (!text.Contains(at)) { Check($"when {what}: the step is in the script", false); continue; }
                File.WriteAllText(script, text.Replace(at, with), new UTF8Encoding(true));
                Swap(script);
                Check($"when {what}, the old program is there and whole", Engine(target) == "old" && Read(Path.Combine(target, Window)) == "old",
                      $"{Engine(target)} {Read(Path.Combine(target, Window))}");
                Check("  and is opened, and says why", Read(opened) == "yes" && Read(failed).Length > 3, Read(failed));
                Check("  and nothing of the swap is left", Left(target).Length == 0, string.Join(", ", Left(target)));
            }
            var bytes = File.ReadAllBytes(Ready("mark").script);
            Check("the script says which encoding it is in, for PowerShell 5.1", bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF);
        }
        else
        {
            var cp = Mac ? "ditto" : "cp";
            foreach (var (what, tool, body) in new[] {
                ("the copy fails", cp, "exit 1"),
                ("the copy is cut short", cp, Mac ? "/bin/mkdir -p \"$2/Contents\"; exit 1" : "/bin/mkdir -p \"$3\"; exit 1"),
                ("the old one cannot be moved", "mv", "case \"$1\" in *.old-*) exec /bin/mv \"$@\";; esac; case \"$2\" in *.old-*) exit 1;; esac; exec /bin/mv \"$@\""),
                ("the new one cannot be put in place", "mv", "case \"$1\" in *.new-*) exit 1;; esac; exec /bin/mv \"$@\""),
            })
            {
                var (script, failed, opened, target) = Ready("fails");
                var bin = Dir("bin");
                Put(Path.Combine(bin, tool), $"#!/bin/sh\n{body}\n");
                Run("chmod", "+x", Path.Combine(bin, tool));
                var was = Environment.GetEnvironmentVariable("PATH");
                Environment.SetEnvironmentVariable("PATH", bin + ":" + was);
                Swap(script);
                Environment.SetEnvironmentVariable("PATH", was);
                Check($"when {what}, the old program is there and whole", Engine(target) == "old"
                      && (Mac || Read(Path.Combine(target, Window)) == "old"), Engine(target));
                Check("  and is opened, and says why", Read(opened).Trim() == "yes" && Read(failed).Length > 3, Read(failed));
                Check("  and nothing of the swap is left", Left(target).Length == 0, string.Join(", ", Left(target)));
            }
            if (Mac)
            {
                // a copy that said it went well and did not
                var (script, failed, opened, target) = Ready("damaged");
                var bin = Dir("bin");
                Put(Path.Combine(bin, "ditto"), "#!/bin/sh\n/usr/bin/ditto \"$@\" && echo more >> \"$2/Contents/Resources/EFIBuilderEngine/engine\"\n");
                Run("chmod", "+x", Path.Combine(bin, "ditto"));
                var was = Environment.GetEnvironmentVariable("PATH");
                Environment.SetEnvironmentVariable("PATH", bin + ":" + was);
                Swap(script);
                Environment.SetEnvironmentVariable("PATH", was);
                Check("a copy whose signature is broken does not replace the old program", Engine(target) == "old"
                      && Read(failed).Contains("not whole"), Engine(target) + Read(failed));
            }
            else
            {
                var dir = Dir("image çağrı");
                var (image, package) = (Path.Combine(dir, "Builder.AppImage"), Path.Combine(Dir("p"), "Builder.AppImage"));
                Put(image, "old");
                Put(package, "new");
                var opened = Path.Combine(dir, "opened");
                Swap(Updater.Script(package, image, Dir("w"), Gone(), Path.Combine(Dir("s"), "failed"), $"echo yes > '{opened}'"));
                Check("an AppImage is replaced, and opened", Read(image) == "new" && File.Exists(opened), Read(image));
                Check("  and the downloaded one is not what was moved", File.Exists(package));
            }
        }
    }

    static void WhichIsNewer()
    {
        DateTimeOffset day(int d) => new(2026, 11, d, 12, 0, 0, TimeSpan.Zero);
        UpdateInfo info(int built, int committed) => new()
        {
            Commit = new string('b', 40), Built = day(built).ToString("o"),
            Committed = committed == 0 ? "" : day(committed).ToString("o"),
        };
        var mine = new string('a', 40);
        Check("an older commit packed again later is not newer", !Updater.Newer(info(29, 10), mine, day(20), day(20)));
        Check("a newer commit is, though mine was built today", Updater.Newer(info(21, 21), mine, day(29), day(20)));
        Check("  in whichever time zone it is written", Updater.Newer(new UpdateInfo
              { Commit = new string('b', 40), Committed = "2026-11-21T02:00:00+03:00" }, mine, day(29), day(20)));
        Check("the same commit is not", !Updater.Newer(new UpdateInfo { Commit = mine, Committed = day(29).ToString("o") }, mine, day(20), day(20)));
        Check("a release that does not say goes by when it was built", Updater.Newer(info(29, 0), mine, day(20), day(20))
              && !Updater.Newer(info(10, 0), mine, day(20), day(20)));
        Check("and so does a build that does not", Updater.Newer(info(29, 10), mine, day(20)) && !Updater.Newer(info(10, 29), mine, day(20)));
        Check("a build that does not know its commit is offered nothing", !Updater.Newer(info(29, 29), null, null));
    }

    static void WhatItReplaces()
    {
        Check("another program's AppImage is not this one's to replace", Updater.Image("/apps/Editor.AppImage", "/tmp/.mount_Editor", "/home/me/builder/") is null);
        Check("  nor one whose mount has a name that begins the same", Updater.Image("/a/B.AppImage", "/tmp/.mount_B", "/tmp/.mount_Builder/usr/bin/") is null);
        Check("  and one with no mount at all", Updater.Image("/a/B.AppImage", null, "/x/") is null);
        if (!Win) Check("  and the one this runs out of is", Updater.Image("/a/B.AppImage", "/tmp/.mount_B", "/tmp/.mount_B/usr/bin/") == "/a/B.AppImage");
        if (Win || Run("id", "-u").said.Trim() == "0") return;
        var outer = Dir("outer");
        var inner = Path.Combine(outer, "inner");
        Directory.CreateDirectory(inner);
        Run("chmod", "555", outer);
        Check("a folder of programs is written inside, so that is what has to be writable", Updater.Writable(inner));
        Run("chmod", "755", outer);
        Run("chmod", "555", inner);
        Check("  and it is not when only what is around it is", !Updater.Writable(inner));
        Run("chmod", "755", inner);
        var app = Path.Combine(outer, "B.app");
        Directory.CreateDirectory(app);
        Run("chmod", "555", outer);
        Check("a .app is replaced whole, so the folder it is in has to be", !Updater.Writable(app));
        Run("chmod", "755", outer);
        Check("  and is", Updater.Writable(app));
    }

    static async Task WhatItBelieves()
    {
        var file = Path.Combine(Dir("f"), "x");
        File.WriteAllText(file, "the package");
        var hash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes("the package"))).ToLowerInvariant();
        Check("the file the release lists is taken", await Updater.Refused(file, new UpdateAsset { Name = "x", Sha256 = hash }) is null);
        Check("  in capitals too", await Updater.Refused(file, new UpdateAsset { Name = "x", Sha256 = hash.ToUpperInvariant() }) is null);
        File.AppendAllText(file, ".");
        Check("one byte more is another file, and is refused", (await Updater.Refused(file, new UpdateAsset { Name = "x", Sha256 = hash }))?.Contains("nothing was changed") == true);
        foreach (var bad in new[] { "", "abc", new string('0', 64) })
            Check($"a release that lists {(bad.Length == 0 ? "no hash" : bad.Length < 64 ? "half a hash" : "another hash")} installs nothing",
                  await Updater.Refused(file, new UpdateAsset { Name = "x", Sha256 = bad }) is not null);
    }

    static async Task ADownloadThatStops()
    {
        var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var port = ((IPEndPoint)listener.LocalEndpoint).Port;
        var held = new List<TcpClient>();
        _ = Task.Run(async () =>
        {
            while (true)
            {
                var c = await listener.AcceptTcpClientAsync();
                held.Add(c);
                await c.GetStream().WriteAsync(Encoding.ASCII.GetBytes("HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\nabc"));
            }
        });
        Updater.Patience = TimeSpan.FromSeconds(2);
        var clock = Stopwatch.StartNew();
        var work = Updater.Download($"http://127.0.0.1:{port}/x", Path.Combine(Dir("stall"), "x"), 1000, (_, _) => { });
        var done = await Task.WhenAny(work, Task.Delay(TimeSpan.FromSeconds(30))) == work;
        Check("a download that stops coming is given up", done && clock.Elapsed < TimeSpan.FromSeconds(20), $"{clock.Elapsed}");
        if (done) Check("  and says so", work.Result?.Contains("nothing came for") == true, work.Result ?? "it was taken as whole");
        listener.Stop();
    }
}
