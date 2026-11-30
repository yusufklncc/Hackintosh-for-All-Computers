// The USB stick: which way macOS gets onto it, which macOS, which stick.
//
// The three panes this replaced still do the work - RecoveryView fetches and
// shows the network verdict, StickView finds and erases sticks, InstallerView
// makes the image - each in an embedded mode with its own heading and buttons
// hidden. What this adds is the order, and the one button that runs a way to
// the end: a recovery downloaded straight onto the stick instead of into a
// folder that then has to be copied there.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Avalonia.Controls;
using Shell.Engine;

namespace Shell.Views;

/// <summary>One way of getting macOS onto the stick, as a tile.</summary>
public sealed class Way
{
    public string Key { get; init; } = "";
    public string Title { get; init; } = "";
    public string Cost { get; init; } = "";
    public bool Recommended { get; set; }
    public bool Available { get; init; } = true;
    public double Dim => Available ? 1.0 : 0.5;
}

public partial class MediaView : UserControl
{
    // a full installer is 6 to 19 GB; on a slow line that is hours, not a hang
    static readonly TimeSpan Long = TimeSpan.FromHours(8);

    readonly List<Way> _ways =
    [
        new() { Key = "recovery", Title = "Recovery",
                Cost = "About 700 MB. The rest of macOS downloads during the install, "
                     + "so that machine needs a network card macOS drives." },
        new() { Key = "offline", Title = "No network",
                Cost = "Apple's whole installer, 6 to 19 GB, and UnPlugged to start it. "
                     + "Installs with no connection. 16 GB stick or more." },
        new() { Key = "image", Title = "Installer image",
                Cost = OperatingSystem.IsMacOS()
                    ? "From an Install macOS app, with legacy BIOS boot. Makes an image "
                    + "balenaEtcher writes to any stick."
                    : "Needs a Mac: it runs Apple's createinstallmedia.",
                Available = OperatingSystem.IsMacOS() },
    ];

    Task? _loaded;
    Task? _catalog;

    public MediaView()
    {
        InitializeComponent();
        Recovery.Embed();
        Image.Embed();
        Stick.Embed();
        Ways.ItemsSource = _ways;
        Ways.SelectedIndex = 0;
        Ways.SelectionChanged += async (_, _) => { if (!_drawing) await Switch(); };
        Recovery.Changed += () => { Ready(); if (_step < Last) ShowStep(); };
        Stick.Changed += Ready;
        Build.SelectionChanged += (_, _) => { NoteBuild(); Ready(); };
        Go.Click += async (_, _) => await Run();
        Next.Click += (_, _) => { _step++; ShowStep(); };
        StepBack.Click += (_, _) => { _step--; ShowStep(); };
    }

    /// <summary>Raised when a stick was made, for the sidebar's tick.</summary>
    public event Action? StickMade;

    string Chosen => (Ways.SelectedItem as Way)?.Key ?? "recovery";

    public Task Load()
    {
        if (_loaded is { IsFaulted: true }) _loaded = null;
        return _loaded ??= Fill();
    }

    async Task Fill()
    {
        await Task.WhenAll(Recovery.Load(), Stick.Load());
        Recommend();
        await Switch();
        Loading.Say(null);
        Body.IsVisible = true;
        Body.Opacity = 1;
    }

    /// <summary>The EFI the stick gets.</summary>
    public void UseEfi(string folder) => Stick.UseEfi(folder);

    /// <summary>The machine the Machine pane shows has changed: judge again.</summary>
    public async Task MachineChanged()
    {
        await Recovery.Reload();
        Recommend();
        // the list of whole installers says which are past the machine too
        NoteBuild();
        Ready();
    }

    /// <summary>Mark the way this machine's network makes sensible.
    ///
    /// The recovery pane always knew whether the machine being installed could
    /// download during the install, and said so under a button that downloads
    /// anyway. The answer belongs before the choice it decides.</summary>
    void Recommend()
    {
        var verdict = Recovery.Verdict;
        foreach (var w in _ways)
            w.Recommended = (w.Key, verdict) switch
            {
                ("recovery", "ready" or "cable") => true,
                ("offline", "no") => true,
                _ => false,
            };
        var at = Ways.SelectedIndex;
        // before the list is drawn again: emptying it is a change of selection,
        // which counted as somebody's, and the first look never landed where it
        // should have
        var chosen = _switched;
        _drawing = true;
        Ways.ItemsSource = null;
        Ways.ItemsSource = _ways;
        // the first look lands on the recommended way; after that, the choice
        // somebody made stands
        Ways.SelectedIndex = chosen ? at
                           : Math.Max(0, _ways.FindIndex(w => w.Recommended));
        _drawing = false;
        WayNote.Text = verdict switch
        {
            "ready" => "This machine has a network card macOS drives, so recovery can finish.",
            "cable" => "Recovery works on this machine over an Ethernet cable: its Wi-Fi has no macOS driver.",
            "no" => "No driver here takes a network card in this machine, so recovery would most "
                  + "likely boot and have nothing to download with. The no-network way needs none.",
            _ => "Whether this machine can download during the install is not known. "
               + "Open its report on the Machine pane to find out.",
        };
    }

    bool _switched, _drawing;

    async Task Switch()
    {
        var way = Chosen;
        _switched = Body.IsVisible;      // nobody has chosen before it is there to choose from
        Step2.Text = way == "image" ? "2 · FROM WHICH INSTALLER APP" : "2 · WHICH MACOS";
        Recovery.IsVisible = way == "recovery";
        Offline.IsVisible = way == "offline";
        Image.IsVisible = way == "image";
        // the image is a file balenaEtcher writes; it has no stick of its own,
        // so it has two steps and its own button
        Stick.IsVisible = way != "image";
        GoRow.IsVisible = true;
        Stick.OfflineLayout = way == "offline";
        if (way == "image") await Image.Load();
        if (way == "offline") await LoadCatalog();
        Ready();
        ShowStep();
    }

    // ---- the steps -------------------------------------------------------

    /// <summary>Put a step on screen without a click, for the screenshot pass.</summary>
    public void ShowStepForRender(int step) { _step = step; ShowStep(); }

    int _step = 1;
    int Last => Chosen == "image" ? 2 : 3;
    static readonly string[] StepNames = { "How it gets on", "Which macOS", "Which stick" };

    /// <summary>One step on screen, the bar saying which, and the buttons
    /// that fit it: Next until the last, then the one that does the work.</summary>
    void ShowStep()
    {
        _step = Math.Clamp(_step, 1, Last);
        StepWay.IsVisible = _step == 1;
        StepMacos.IsVisible = _step == 2;
        StepStick.IsVisible = _step == 3;
        StepBack.IsEnabled = _step > 1;
        Next.IsVisible = _step < Last;
        Go.IsVisible = _step == Last && Chosen != "image";
        // on the way there, say where the next step goes; at the end, what
        // the button will do (Ready writes that)
        if (_step < Last) GoNote.Text = _step == 1
            ? $"{(Ways.SelectedItem as Way)?.Title}: next, which macOS."
            : Chosen == "recovery" && Recovery.Selected is { } r
                ? $"{r.Titled}{(r.Past ? " - beyond this machine" : "")}: next, which stick."
                : "Next, which stick.";
        else Ready();

        Steps.Children.Clear();
        for (var i = 1; i <= Last; i++)
        {
            var n = i;
            var here = n == _step;
            var chip = new Button
            {
                Content = $"{n}  {(n == 2 && Chosen == "image" ? "Which installer" : StepNames[n - 1])}",
                Padding = new Avalonia.Thickness(12, 5),
            };
            if (here) chip.Classes.Add("accent");
            chip.Click += (_, _) => { _step = n; ShowStep(); };
            Steps.Children.Add(chip);
        }
    }

    Task LoadCatalog() => _catalog is { IsFaulted: false } ? _catalog : _catalog = FillCatalog();

    async Task FillCatalog()
    {
        var engine = Builder.Find(out var missing);
        if (engine is null) { BuildNote.Text = missing; return; }
        BuildNote.Text = "";
        Cataloguing.Say("Reading Apple's catalog of full installers…");
        var (list, complaint) = await Inventory.Offline(engine);
        Cataloguing.Say(null);
        if (list is null) { BuildNote.Text = complaint; _catalog = null; return; }
        Build.ItemsSource = list.Macos;
        // the newest this machine runs, as the recovery list starts with
        var fits = list.Macos.FindIndex(m => !Recovery.Beyond(m.Name));
        Build.SelectedIndex = list.Macos.Count == 0 ? -1 : Math.Max(0, fits);
        NoteBuild();
    }

    void NoteBuild()
    {
        BuildNote.Text = Build.SelectedItem is OfflineChoice c
            ? (Recovery.Beyond(c.Name) ? "Beyond this machine. " : "")
              + $"{c.Detail}. Every build Apple still serves for Intel Macs is listed."
            : "";
    }

    /// <summary>Whether the button can do its job, and if not, why not.</summary>
    void Ready()
    {
        var stick = Stick.Selected;
        (bool ok, string why) = Chosen switch
        {
            "recovery" when Recovery.Selected is null => (false, "Pick a macOS above."),
            "recovery" when stick is null => (false, "Plug in a stick and pick it."),
            "recovery" when !stick.Ready => (false, "That stick has to be erased first - below its name."),
            "recovery" => (true, $"Downloads {Recovery.Selected!.Titled} straight onto "
                               + $"{stick.Where} and copies the EFI beside it."),
            "offline" when Build.SelectedItem is null => (false, "Pick a macOS above."),
            "offline" when stick is null => (false, "Plug in a stick and pick it."),
            "offline" when stick.Fat is not { Length: > 0 } || stick.Exfat is not { Length: > 0 }
                => (false, $"{stick.OfflineWhy}."),
            "offline" => (true, $"OpenCore and the recovery go on {stick.Fat}; the installer "
                              + $"and UnPlugged.command on {stick.Exfat}."),
            _ => (false, ""),
        };
        Go.IsEnabled = ok && !_busy;
        // the bottom line belongs to the step on screen; this is the last one's
        if (_step == Last) GoNote.Text = why;
    }

    /// <summary>Something is being put on a stick: that stick, and one thing.</summary>
    bool _busy;

    void Hold(bool on)
    {
        _busy = on;
        Stick.Held = on;
        Ways.IsEnabled = Steps.IsEnabled = !on;
        StepBack.IsEnabled = !on && _step > 1;
    }

    async Task Run()
    {
        var stick = Stick.Selected;
        if (stick is null || _busy) return;
        Hold(true);
        Go.IsEnabled = false;
        try
        {
            if (Chosen == "recovery") await RunRecovery(stick);
            else if (Chosen == "offline") await RunOffline(stick);
        }
        catch (Exception e)
        {
            Stick.Say("The stick is not finished", e.Message, null);
        }
        finally
        {
            Hold(false);
            Ready();
        }
    }

    async Task RunRecovery(Stick stick)
    {
        // the recovery pane draws its own progress, on the step before this one:
        // neither that nor why it failed was anywhere to be seen from here
        void Tell(string title, string body, string? next) => Stick.Say(title, body, next);
        Recovery.Told += Tell;
        bool fetched;
        try { fetched = await Recovery.FetchTo(stick); }
        finally { Recovery.Told -= Tell; }
        if (!fetched) return;
        Stick.Say($"Copying the EFI onto {stick.Name}…", "", null);
        if (!await Stick.PlaceEfi(stick)) return;
        StickMade?.Invoke();
        Stick.Say($"{stick.Name} is ready",
                  $"{Recovery.Selected!.Titled} and the EFI are on {stick.Where}.",
                  "Boot the machine from it and pick the recovery entry. The rest of "
                  + "macOS downloads during the install.");
    }

    async Task RunOffline(Stick stick)
    {
        if (Build.SelectedItem is not OfflineChoice choice) return;
        var engine = Builder.Find(out var missing);
        if (engine is null) { Stick.Say("No engine", missing, null); return; }
        Stick.Say($"Putting {choice.Titled} on {stick.Name}…", "", null);
        var said = new List<string>();
        var (complaint, code) = await Builder.Stream(engine, line =>
        {
            if (line.Trim().Length == 0) return;
            said.Add(line.TrimEnd());
            Stick.Say($"Putting {choice.Titled} on {stick.Name}…",
                      string.Join("\n", said.TakeLast(8)), null);
        }, Long, "--usb-offline", choice.Build, "--usb-fat", stick.Fat!,
           "--usb-exfat", stick.Exfat!, "--usb-key", stick.Key, "--out", Stick.Efi);
        if (code != 0)
        {
            Stick.Say("The stick is not finished",
                      complaint is { Length: > 0 } ? complaint : string.Join("\n", said.TakeLast(12)),
                      "Press the button again: what was downloaded is kept and it carries on.");
            return;
        }
        StickMade?.Invoke();
        Stick.Say($"{stick.Name} installs {choice.Name} with no network",
                  string.Join("\n", said.TakeLast(6)),
                  string.Join("\n", choice.Steps.Select((s, i) => $"{i + 1}. {s}")));
    }

    // --- for the screenshot pass -------------------------------------------

    public Task<string> ListRecoveries() => Show("recovery", 2, Recovery.ListForRender);
    public Task<string> InstallerState() => Show("image", 2, Image.StateForRender);
    public Task<string> ListSticks() => Show("recovery", 3, Stick.ListForRender);

    async Task<string> Show(string way, int step, Func<Task<string>> then)
    {
        await Load();
        Ways.SelectedIndex = _ways.FindIndex(w => w.Key == way);
        await Switch();
        // after the way, which decides how many steps there are
        ShowStepForRender(step);
        return await then();
    }
}
