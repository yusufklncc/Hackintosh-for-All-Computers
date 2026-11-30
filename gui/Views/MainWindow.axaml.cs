using System.Threading.Tasks;
using Avalonia.Controls;
using Shell.Engine;

namespace Shell.Views;

public partial class MainWindow : Window
{
    public MainWindow()
    {
        InitializeComponent();
        foreach (var nav in new[] { ToMachine, ToBuilder, ToStick, ToDevices,
                                    ToKexts, ToAbout })
            nav.IsCheckedChanged += async (_, _) => await Swap();
        // a report opened on the Machine pane is the machine everything else is
        // about: the table, the builder's answers and the stick's advice
        ReportPart.Switched += async _ =>
        {
            BuilderPane.MachineChanged();
            await MachineInfo.Reload();
            await StickPane.MachineChanged();
            await DevicesPane.MachineChanged(ToDevices.IsChecked == true);
        };
        _ = Standing();
        UpdateNote.Click += async (_, _) => { ToAbout.IsChecked = true; await Swap(); };
        AboutPane.UpdateFound += found => UpdateNote.IsVisible = found || AboutPane.UpdateFailed;
        UpdateNote.IsVisible = AboutPane.UpdateFailed;
        // the way through: each pane hands on to the next, and the sidebar
        // ticks what has been done
        MachineInfo.BuildRequested += async () => { ToBuilder.IsChecked = true; await Swap(); };
        BuilderPane.StickRequested += async () =>
        {
            if (BuilderPane.BuiltAt is { } efi) StickPane.UseEfi(efi);
            ToStick.IsChecked = true;
            await Swap();
        };
        MachineInfo.Read += () => MachineDone.IsVisible = true;
        BuilderPane.Built += () =>
        {
            EfiDone.IsVisible = true;
            if (BuilderPane.BuiltAt is { } efi) StickPane.UseEfi(efi);
        };
        StickPane.StickMade += () => StickDone.IsVisible = true;
        // once, at the start, unless switched off or drawing a screenshot: a
        // render pass asking GitHub would make every build depend on it
        if (Program.RenderTo is null && Program.ShotsTo is null && Updater.Settings.CheckAtStart)
            _ = AboutPane.CheckForUpdate(quiet: true);
    }

    /// <summary>The numbers under the nav, read from the tree rather than typed here.
    ///
    /// They were typed here once - "OpenCore 1.0.6", "41 kexts" - and the tree
    /// said 1.0.5 and 42. A number nobody can check is a number nobody should
    /// believe.</summary>
    async Task Standing()
    {
        var engine = Builder.Find(out _);
        if (engine is null) return;
        var (about, _) = await Inventory.Facts(engine);
        if (about is null) return;
        Version.Text = about.OpenCore is { } v ? $"OpenCore {v}" : "OpenCore, version unread";
        StandingFacts.Text = $"{about.Configs} configs\n{about.Kexts} kexts vendored\n"
                           + (about.Offline ? "builds with no network" : "");
    }

    /// <summary>Switch panes, and let the one being shown read what it needs.</summary>
    async Task Swap()
    {
        MachinePane.IsVisible = ToMachine.IsChecked == true;
        BuilderPane.IsVisible = ToBuilder.IsChecked == true;
        StickPane.IsVisible = ToStick.IsChecked == true;
        DevicesPane.IsVisible = ToDevices.IsChecked == true;
        KextsPane.IsVisible = ToKexts.IsChecked == true;
        AboutPane.IsVisible = ToAbout.IsChecked == true;
        // read on first sight rather than at startup: opening the program
        // should not wait on three documents nobody has asked for yet
        if (ToStick.IsChecked == true) await StickPane.Load();
        if (ToDevices.IsChecked == true) await DevicesPane.Load();
        if (ToKexts.IsChecked == true) await KextsPane.Load();
        if (ToAbout.IsChecked == true) await AboutPane.Load();
    }

    /// <summary>Switch to the builder and start one, for the screenshot pass.</summary>
    public async Task ShowBuilder()
    {
        ToBuilder.IsChecked = true;
        await BuilderPane.StartForRender();
    }

    public string BuilderState() => BuilderPane.State();

    public Task<string> TakeReport() => ReportPart.TakeForRender();

    public Task<string> ListRecoveries() => StickPane.ListRecoveries();

    public Task<string> ListSticks() => StickPane.ListSticks();
    public Task<string> InstallerState() => StickPane.InstallerState();

    public Task<string> DriveBuilder() => BuilderPane.DriveToEnd();

    /// <summary>Go back to a question of the finished run, for the screenshot pass.</summary>
    public Task<string> BuilderBackTo(int question) => BuilderPane.BackForRender(question);

    /// <summary>The builder's question, waited for; "" when none came.</summary>
    public Task<string> BuilderAsks(string question, int seconds = 120) =>
        BuilderPane.WaitFor(question, seconds);

    /// <summary>Open the transcript, for the theme check.</summary>
    public void BuilderDetails() => BuilderPane.OpenDetails();

    /// <summary>Answer the open question with the option whose label starts so.</summary>
    public bool BuilderAnswers(string label) => BuilderPane.AnswerForShots(label);

    /// <summary>Show one pane by name, for the screenshot pass.</summary>
    public async Task Show(string pane)
    {
        var nav = pane switch
        {
            // the parts that were panes of their own are shown where they live now
            "report" => ToMachine,
            "recovery" or "installer" or "stick" => ToStick,
            "devices" or "community" => ToDevices, "kexts" => ToKexts,
            "about" => ToAbout,
            "builder" => ToBuilder, _ => ToMachine,
        };
        nav.IsChecked = true;
        await Swap();
        // the community registry is a tab of Compatible Hardware, not a pane
        if (pane is "devices" or "community") DevicesPane.ShowCommunity(pane == "community");
    }
}
