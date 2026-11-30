// The panes, pressed. See Window.csproj.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Documents;
using Avalonia.Controls.Primitives;
using Avalonia.Headless;
using Avalonia.Interactivity;
using Avalonia.Threading;
using Shell.Engine;
using Shell.Views;

static class Tests
{
    static int _failed;
    static string _dir = "";
    const BindingFlags All = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;

    static void Check(string what, bool ok, string detail = "")
    {
        Console.WriteLine($"  {(ok ? "ok  " : "FAIL")}  {what}" + (ok ? "" : $"   {detail}"));
        if (!ok) _failed++;
    }

    static T Part<T>(object of, string name) where T : class
    {
        for (var t = of.GetType(); t is not null; t = t.BaseType)
        {
            if (t.GetField(name, All) is { } f) return (T)f.GetValue(of)!;
            if (t.GetProperty(name, All) is { } p) return (T)p.GetValue(of)!;
        }
        throw new InvalidOperationException($"{of.GetType().Name} has no {name}");
    }

    static string Text(object of, string name) => Part<TextBlock>(of, name).Text ?? "";

    // whether somebody looking would see it: itself and everything it is in
    static bool Seen(Control c)
    {
        for (StyledElement? x = c; x is not null; x = x.Parent)
            if (x is Control { IsVisible: false }) return false;
        return true;
    }

    static void Press(object of, string button) =>
        Part<Button>(of, button).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));

    static async Task<bool> Until(Func<bool> done, int seconds = 25)
    {
        var clock = Stopwatch.StartNew();
        while (!done() && clock.Elapsed.TotalSeconds < seconds) await Task.Delay(20);
        return done();
    }

    static string Transcript(object builder) => string.Join("\n", Part<StackPanel>(builder, "Transcript").Children
        .OfType<TextBlock>().Select(t => t.Inlines is { Count: > 0 } i ? string.Concat(i.OfType<Run>().Select(r => r.Text)) : t.Text));

    static int _n;

    static void Start(string mode)
    {
        _dir = Path.Combine(Path.GetTempPath(), $"window-tests-{Environment.ProcessId}", $"{++_n}");
        Directory.CreateDirectory(_dir);
        foreach (var s in new[] { "STICK-A", "STICK-B" }) Directory.CreateDirectory(Path.Combine(_dir, s));
        Environment.SetEnvironmentVariable("FAKE_DIR", _dir);
        Environment.SetEnvironmentVariable("FAKE", mode);
        Shell.Program.MachineFile = null;
    }

    static void Let(string flag) => File.WriteAllText(Path.Combine(_dir, flag), "");

    static List<string> Calls() => File.Exists(Path.Combine(_dir, "calls"))
        ? File.ReadAllLines(Path.Combine(_dir, "calls")).ToList() : new();

    static string File_(string name)
    {
        var p = Path.Combine(_dir, name);
        File.WriteAllText(p, "{}");
        return p;
    }

    public static int Main()
    {
        Shell.Program.RenderTo = "nothing";      // no check for an update, no machine of this one's
        var python = new[] { "python3", "python" }.First(p =>
        {
            try
            {
                using var x = Process.Start(new ProcessStartInfo(p, "--version") { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false })!;
                x.WaitForExit();
                return x.ExitCode == 0;
            }
            catch (Exception) { return false; }
        });
        Builder.StandIn = new Located(python, new[] { Path.Combine(AppContext.BaseDirectory, "engine", "fake.py") }, "a stand-in");
        AppBuilder.Configure<Shell.App>().UseHeadless(new AvaloniaHeadlessPlatformOptions()).SetupWithoutStarting();
        var over = new CancellationTokenSource();
        Dispatcher.UIThread.Post(async () =>
        {
            foreach (var test in new Func<Task>[] { ADownload, ADownloadThatFails, AnotherStickMeanwhile, TheEfiThatWasBuilt,
                Stopped, AReportThatIsNot, TheTablesBesideAReport, ReadingsOutOfOrder, AnotherMachine, AnEngineThatDies, WhatIsMarked, TheRealEngine })
                try { await test(); }
                catch (Exception e) { Check(test.Method.Name, false, e.ToString()); }
            over.Cancel();
        });
        Dispatcher.UIThread.MainLoop(over.Token);
        try { Directory.Delete(Path.GetDirectoryName(_dir)!, true); } catch (Exception) { }
        Console.WriteLine(_failed == 0 ? "\n  all good" : $"\n  {_failed} failed");
        return _failed == 0 ? 0 : 1;
    }

    static async Task<(MediaView pane, StickView stick)> Media()
    {
        var pane = new MediaView();
        await pane.Load();
        pane.ShowStepForRender(3);
        return (pane, Part<StickView>(pane, "Stick"));
    }

    static async Task ADownload()
    {
        Start("");
        var (pane, stick) = await Media();
        Press(pane, "Go");
        await Until(() => Text(stick, "ResultText").Contains("700"));
        Check("a download onto a stick shows how far it is, on the step it was started from",
              Text(stick, "ResultText").Contains("10.0 / 700.0 MB") && Seen(Part<Control>(stick, "ResultText")), Text(stick, "ResultText"));
        Check("  and cannot be started a second time", !Part<Button>(pane, "Go").IsEnabled);
        Check("  nor its stick, its EFI or its way changed under it", !Part<Control>(stick, "Which").IsEnabled
              && !Part<Control>(stick, "PickEfi").IsEnabled && !Part<Control>(pane, "Ways").IsEnabled && !Part<Control>(stick, "Erase").IsEnabled);
        Check("  and what would close the window knows something is running", Builder.Busy);
        Let("download-may-end");
        await Until(() => Text(stick, "ResultTitle").Contains("is ready"));
        Check("  and the end of it is shown there too", Text(stick, "ResultTitle") == "STICK-A is ready", Text(stick, "ResultTitle"));
        Check("  and everything can be used again", Part<Control>(stick, "Which").IsEnabled && Part<Button>(pane, "Go").IsEnabled && !Builder.Busy);
        Check("  and each thing it did names the stick by what it is", Calls().Where(c => c.Contains("--recovery\"") || c.Contains("--usb-place"))
              .All(c => c.Contains("key-of-STICK-A")) && Calls().Any(c => c.Contains("--usb-place")), string.Join("\n", Calls()));
    }

    static async Task ADownloadThatFails()
    {
        Start("fail");
        Let("download-may-end");
        var (pane, stick) = await Media();
        Press(pane, "Go");
        await Until(() => Text(stick, "ResultTitle") == "Nothing was fetched" && Part<Button>(pane, "Go").IsEnabled);
        Check("a download that fails says so where it was started", Text(stick, "ResultTitle") == "Nothing was fetched"
              && Text(stick, "ResultText").Contains("no route to host") && Seen(Part<Control>(stick, "ResultText")),
              $"{Text(stick, "ResultTitle")} / {Text(stick, "ResultText")}");
        Check("  and copies no EFI", !Calls().Any(c => c.Contains("--usb-place")));
        Start("full");
        Let("download-may-end");
        (pane, stick) = await Media();
        var made = false;
        pane.StickMade += () => made = true;
        Press(pane, "Go");
        await Until(() => Text(stick, "ResultTitle").Contains("not copied") && Part<Button>(pane, "Go").IsEnabled);
        Check("an EFI that could not be copied is not a stick that is ready", Text(stick, "ResultTitle") == "The EFI was not copied"
              && Text(stick, "ResultText").Contains("the stick is full") && !made, $"{Text(stick, "ResultTitle")} / {made}");
    }

    static async Task AnotherStickMeanwhile()
    {
        Start("");
        var (pane, stick) = await Media();
        Press(pane, "Go");
        await Until(() => Text(stick, "ResultText").Contains("700"));
        Part<SelectingItemsControl>(stick, "Which").SelectedIndex = 1;      // as a list that was read again does
        await Task.Delay(50);
        Check("another stick selected while one is written does not free the button", !Part<Button>(pane, "Go").IsEnabled);
        Press(pane, "Go");
        Let("download-may-end");
        await Until(() => Text(stick, "ResultTitle").Contains("is ready"));
        var place = Calls().Where(c => c.Contains("--usb-place")).ToList();
        Check("  and the EFI goes on the one it was started for", place.Count == 1 && place[0].Contains("STICK-A") && !place[0].Contains("STICK-B"),
              string.Join("\n", place));
        Check("  and the download was made once", Calls().Count(c => c.Contains("\"--recovery\"")) == 1);
    }

    static async Task TheEfiThatWasBuilt()
    {
        Start("");
        Let("download-may-end");
        var window = new MainWindow();
        var builder = Part<BuilderView>(window, "BuilderPane");
        var media = Part<MediaView>(window, "StickPane");
        var elsewhere = Path.Combine(_dir, "elsewhere", "EFI");
        builder.GetType().GetField("_out", All)!.SetValue(builder, elsewhere);
        Press(builder, "Begin");
        await Until(() => builder.BuiltAt is not null);
        Check("the builder says where the EFI is", builder.BuiltAt == elsewhere, builder.BuiltAt ?? "nowhere");
        Press(builder, "ToStick");
        await media.Load();
        Check("the stick gets the EFI that was just built, wherever it was put", Part<StickView>(media, "Stick").Efi == elsewhere,
              Part<StickView>(media, "Stick").Efi);
        media.ShowStepForRender(3);
        Press(media, "Go");
        await Until(() => Text(Part<StickView>(media, "Stick"), "ResultTitle").Contains("is ready"));
        Check("  and that is the one it is copied from", Calls().Any(c => c.Contains("--usb-place") && c.Contains("elsewhere")), string.Join("\n", Calls()));
    }

    static async Task Stopped()
    {
        foreach (var (mode, written) in new[] { ("asks", false), ("asks-after", true) })
        {
            Start(mode);
            var b = new BuilderView();
            var at = Path.Combine(_dir, "EFI");
            b.GetType().GetField("_out", All)!.SetValue(b, at);
            Press(b, "Begin");
            await Until(() => b.GetType().GetField("_open", All)!.GetValue(b) is not null);
            Press(b, "Stop");
            await Task.Delay(50);
            Check(written ? "stopped at a question after the EFI was written, it says the EFI is written, and where"
                          : "stopped before anything is written, it says so",
                  written ? Text(b, "StandbyText").Contains(at) && !Text(b, "StandbyText").Contains("Nothing was written")
                          : Text(b, "StandbyText").StartsWith("Nothing was written"), Text(b, "StandbyText"));
        }
    }

    static async Task AReportThatIsNot()
    {
        foreach (var mode in new[] { "", "on-stdout" })
        {
            Start(mode);
            var r = new ReportView();
            string? switched = "never";
            r.Switched += s => switched = s;
            var took = await r.Switch(File_("bad.json"));
            Check($"a file that is not a report does not become the machine{(mode.Length > 0 ? ", wherever the engine says so" : "")}",
                  !took && Shell.Program.MachineFile is null && switched == "never", $"{took} {Shell.Program.MachineFile}");
            Check("  and the engine's reason is what is shown", Text(r, "ResultText").Contains("this is not a hardware report"), Text(r, "ResultText"));
        }
        Start("");
        var good = new ReportView();
        Check("  and one that is, does", await good.Switch(File_("good.json")) && Shell.Program.MachineFile!.EndsWith("good.json"));
        Start("");
        Shell.Program.MachineFile = File_("bad.json");
        var m = new MachineView();
        await m.Reload();
        Check("the Machine pane says why a report was refused", Text(m, "TroubleText").Contains("this is not a hardware report"), Text(m, "TroubleText"));
    }

    static async Task TheTablesBesideAReport()
    {
        foreach (var beside in new[] { true, false })
        {
            Start("");
            Shell.Program.MachineFile = File_("good.json");
            if (beside)
            {
                Directory.CreateDirectory(Path.Combine(_dir, "ACPI"));
                File.WriteAllText(Path.Combine(_dir, "ACPI", "DSDT.aml"), "DSDT");
            }
            var b = new BuilderView();
            Press(b, "Begin");
            await Until(() => b.BuiltAt is not null);
            var ran = Calls().First(c => c.Contains("--protocol"));
            Check(beside ? "the ACPI tables saved beside a report are used with it" : "  and none are made up where there are none",
                  ran.Contains("--acpi-tables") == beside, ran);
        }
    }

    static async Task ReadingsOutOfOrder()
    {
        Start("slow");
        var m = new MachineView();
        var first = m.Reload();
        await Until(() => Calls().Count > 0);
        Shell.Program.MachineFile = File_("good.json");
        await m.Reload();
        var after = Text(m, "MachineName");
        Let("first-may-end");
        await first;
        Check("a report opened while this machine is read is not drawn over by it",
              after.Contains("THE REPORT") && Text(m, "MachineName").Contains("THE REPORT"), $"{after} then {Text(m, "MachineName")}");
    }

    static async Task AnotherMachine()
    {
        Start("");
        var window = new MainWindow();
        var devices = Part<DevicesView>(window, "DevicesPane");
        await devices.Load();
        string Fits() => string.Join(",", Part<System.Collections.IEnumerable>(devices, "_community").Cast<CommunityItem>().Where(x => x.Matches).Select(x => x.Name));
        var before = Fits();
        await Part<ReportView>(window, "ReportPart").Switch(File_("good.json"));
        await Task.Delay(400);
        await devices.Load();
        Check("what fits this machine is what fits the one that is shown now", before == "" && Fits() == "Driver", $"'{before}' then '{Fits()}'");
        Check("  and the builder says which machine it builds for", Text(Part<BuilderView>(window, "BuilderPane"), "StandbyText").Contains("good.json"),
              Text(Part<BuilderView>(window, "BuilderPane"), "StandbyText"));
    }

    static async Task AnEngineThatDies()
    {
        Start("crash");
        var b = new BuilderView();
        Press(b, "Begin");
        await Until(() => Text(b, "StandbyTitle") is not ("Ready" or ""));
        Check("a crash is in the transcript the pane points to", Transcript(b).Contains("PermissionError"), Transcript(b));
        Start("stderr");
        b = new BuilderView();
        Press(b, "Begin");
        Check("an engine that writes a great deal to stderr is not waited on for ever", await Until(() => b.BuiltAt is not null, 30));
        Start("rc");
        b = new BuilderView();
        Press(b, "Begin");
        Check("a line it cannot read ends the run and not the window", await Until(() => Part<Button>(b, "Begin").IsEnabled && Text(b, "StandbyTitle") != "Ready"),
              Text(b, "StandbyTitle"));
        Start("");
        var was = Builder.StandIn;
        Builder.StandIn = new Located(Path.Combine(_dir, "not-there"), Array.Empty<string>(), "nowhere");
        b = new BuilderView();
        Press(b, "Begin");
        Check("  and so does an engine that cannot be started", await Until(() => Part<Button>(b, "Begin").IsEnabled && Transcript(b).Contains("could not be started")),
              Transcript(b));
        Builder.StandIn = was;
    }

    // the two halves together: what the engine writes, in what the pane draws. A
    // field renamed on one side is a column that is empty, and nothing else said so
    static async Task TheRealEngine()
    {
        var root = new DirectoryInfo(AppContext.BaseDirectory);
        while (root is not null && !File.Exists(Path.Combine(root.FullName, "tools", "setup.py"))) root = root.Parent;
        if (root is null) { Check("the engine's source is here to be asked", false); return; }
        var was = Builder.StandIn;
        Builder.StandIn = new Located(was!.Program, new[] { Path.Combine(root.FullName, "tools", "setup.py") }, "the source");
        try
        {
            var report = Path.Combine(root.FullName, "tools", "fixtures", "thinkpad-e570.json");
            var (m, why) = await Builder.Describe(Builder.StandIn, report);
            Check("the engine's description is read whole", m is not null && m.Rows.Count > 6 && m.Profile.Generation == "kaby-lake", why);
            if (m is null) return;
            Check("  every row has its part, its device and its verdict", m.Rows.All(r => r.Part.Length > 0 && r.What.Length > 0 && r.Verdict.Length > 0));
            Check("  and some have their kext and their id", m.Rows.Any(r => r.Kexts.Count > 0 && r.Kexts[0].Bundle.Length > 0) && m.Rows.Any(r => r.Ids.Count > 0));
            Check("  and the macOS range its parts set", m.Macos.Parts.Count > 0 && m.Macos.From is not null);
            Check("what is supported is drawn as that, and what is not, as that",
                  new RowView(new Row { Verdict = "supported" }) is { IsOk: true, IsBad: false }
                  && new RowView(new Row { Verdict = "not supported" }) is { IsOk: false, IsBad: true }
                  && new RowView(new Row { Verdict = "unknown" }) is { IsOk: false, IsBad: false }
                  && new RowView(new Row { Verdict = "third-party driver" }) is { IsOk: false, IsBad: false });
            Shell.Program.MachineFile = report;
            var (r, why2) = await Inventory.Recoveries(Builder.StandIn);
            Check("what can be downloaded is read, with what the machine runs and whether it connects",
                  r is { Choices.Count: > 3 } && r.Network == "ready" && r.NetworkNote.Length > 0 && r.Choices.Any(c => c.Past) && r.Choices.Any(c => !c.Past), why2);
            var (k, why3) = await Inventory.Kexts(Builder.StandIn);
            Check("the kexts are read, with what they claim", k is { Kexts.Count: > 30 } && k.Kexts.Any(x => x.Devices > 0), why3);
            var (c2, why4) = await Inventory.Community(Builder.StandIn);
            Check("the community projects are read, warnings and all", c2 is { Projects.Count: > 20 } && c2.Projects.Any(x => x.Warning.Length > 0)
                  && c2.Projects.Any(x => x.Recipe) && c2.Projects.Any(x => x.Stage == "recommended"), why4);
            var (d, why5) = await Inventory.Devices(Builder.StandIn);
            Check("the devices are read", d is { Devices.Count: > 500 }, why5);
            var (f, why6) = await Inventory.Facts(Builder.StandIn);
            Check("where every answer is from is read", f is { Sources.Count: > 10, Tools.Count: > 4 } && f.Configs > 100, why6);
        }
        finally { Builder.StandIn = was; }
    }

    static async Task WhatIsMarked()
    {
        foreach (var (verdict, want) in new[] { ("ready", "recovery"), ("cable", "recovery"), ("no", "offline"), ("unknown", "") })
        {
            Start(verdict == "ready" ? "" : verdict);
            var pane = new MediaView();
            await pane.Load();
            var marked = string.Join(",", Part<List<Way>>(pane, "_ways").Where(w => w.Recommended).Select(w => w.Key));
            if (want.Length > 0)
                Check($"a machine whose network is '{verdict}' starts on {want}", (Part<SelectingItemsControl>(pane, "Ways").SelectedItem as Way)?.Key == want,
                      (Part<SelectingItemsControl>(pane, "Ways").SelectedItem as Way)?.Key ?? "nothing");
            Check($"a machine whose network is '{verdict}' has {(want.Length > 0 ? want : "nothing")} marked for it", marked == want, marked);
        }
        Start("");
        var chose = new MediaView();
        await chose.Load();
        Part<SelectingItemsControl>(chose, "Ways").SelectedIndex = 1;
        await Task.Delay(100);
        await chose.MachineChanged();
        Check("a way somebody chose stands when the machine changes", (Part<SelectingItemsControl>(chose, "Ways").SelectedItem as Way)?.Key == "offline");
        Start("no");
        var (media, _) = await Media();
        await Until(() => Part<ComboBox>(media, "Build").SelectedItem is not null);
        Check("the first whole installer picked is the newest the machine runs", (Part<ComboBox>(media, "Build").SelectedItem as OfflineChoice)?.Name == "Ventura",
              (Part<ComboBox>(media, "Build").SelectedItem as OfflineChoice)?.Name ?? "none");
        Part<ComboBox>(media, "Build").SelectedIndex = 0;
        Check("  and one past it is said to be", Text(media, "BuildNote").StartsWith("Beyond this machine"), Text(media, "BuildNote"));
        // what is typed before a disk is erased
        Start("");
        var (pane2, stick) = await Media();
        var erase = Part<Button>(stick, "Erase");
        var typed = Part<TextBox>(stick, "Typed");
        Check("the erase button needs the disk's name typed", !erase.IsEnabled);
        typed.Text = "STICK-B";
        await Task.Delay(60);
        Check("  and another disk's is not it", !erase.IsEnabled);
        typed.Text = "STICK-A";
        await Task.Delay(60);
        Check("  and its own is", erase.IsEnabled);
        Part<SelectingItemsControl>(stick, "Which").SelectedIndex = 1;
        await Task.Delay(60);
        Check("  and not for the one selected after", !erase.IsEnabled, typed.Text ?? "");
        Part<SelectingItemsControl>(stick, "Which").SelectedIndex = 0;
        typed.Text = "STICK-A";
        await Task.Delay(60);
        Check("  and it can be typed again", erase.IsEnabled);
        erase.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        await Until(() => Calls().Any(c => c.Contains("--usb-prepare")));
        Check("  and what is sent names the disk by what it is", Calls().Any(c => c.Contains("--usb-prepare") && c.Contains("key-of-STICK-A")),
              string.Join("\n", Calls()));
    }
}
