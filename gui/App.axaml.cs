using System;
using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Markup.Xaml;
using Avalonia.Media;
using Avalonia.Media.Imaging;
using Avalonia.Styling;
using Avalonia.Threading;
using Shell.Views;

namespace Shell;

public partial class App : Application
{
    public override void Initialize() => AvaloniaXamlLoader.Load(this);

    public override void OnFrameworkInitializationCompleted()
    {
        if (ApplicationLifetime is IClassicDesktopStyleApplicationLifetime desktop)
        {
            var window = new MainWindow();
            desktop.MainWindow = window;
            if (Program.ShotsTo is { } folder)
            {
                RequestedThemeVariant = Variant(Program.ShotsFrom ?? Program.ShotsTheme);
                DispatcherTimer.RunOnce(() => _ = Shots(window, folder, desktop), TimeSpan.FromSeconds(8));
            }
            else if (Program.RenderTo is { } into)
                // long enough for the engine to answer and the first frame to
                // settle; a picture taken mid-layout is a picture of nothing
                DispatcherTimer.RunOnce(() => Capture(window, into, desktop),
                                        TimeSpan.FromSeconds(8));
        }
        base.OnFrameworkInitializationCompleted();
    }

    void Capture(MainWindow window, string into,
                 IClassicDesktopStyleApplicationLifetime desktop)
    {
        ReportTypefaces();
        var engine = Shell.Engine.Builder.Find(out var missing);
        Console.WriteLine("engine: " + (engine?.Where ?? "not found - " + missing));
        // both themes, because both are shipped and only one of them is the one
        // being looked at when a colour is chosen
        Save(window, into);
        RequestedThemeVariant = ThemeVariant.Dark;
        DispatcherTimer.RunOnce(() =>
        {
            Save(window, into.Replace(".png", "-dark.png", StringComparison.Ordinal));
            RequestedThemeVariant = ThemeVariant.Light;
            // and the other pane, with an engine actually running in it: a
            // picture of an empty transcript would prove nothing
            _ = window.ShowBuilder();
            // waited for rather than timed: probing a machine takes as long as
            // that machine takes, and on Windows that is a good deal longer
            // than a number picked here would have guessed
            WhenAsked(window, async () =>
            {
                Console.WriteLine(window.BuilderState());
                Save(window, into.Replace(".png", "-builder.png", StringComparison.Ordinal));
                // and then all the way through, answering the way the machine
                // suggests. A pane that draws the first question and cannot
                // finish a build has not been tested, only photographed.
                try
                {
                    Console.WriteLine("drive: " + await window.DriveBuilder());
                    // the end of it too: the cards a finished build shows are
                    // read back from the folder, a moment after it is written
                    await System.Threading.Tasks.Task.Delay(TimeSpan.FromSeconds(3));
                    Save(window, into.Replace(".png", "-built.png", StringComparison.Ordinal));
                    // and back: the second question again, the first answered
                    // again without asking, as clicking its chip does
                    Console.WriteLine("back: " + await window.BuilderBackTo(2));
                    Save(window, into.Replace(".png", "-back.png", StringComparison.Ordinal));
                    foreach (var pane in new[] { "report", "recovery", "installer",
                                                 "stick", "devices", "community",
                                                 "kexts", "about" })
                    {
                        await window.Show(pane);
                        // the report pane's whole job is behind a button, so
                        // the pass presses it rather than photographing it idle
                        if (pane == "report")
                            Console.WriteLine("report: " + await window.TakeReport());
                        // listed, not pressed. Its button downloads 700 MB
                        // from Apple, and what that would prove is that Apple
                        // was up - the pane's own job is to offer the list.
                        if (pane == "recovery")
                            Console.WriteLine("recovery: " + await window.ListRecoveries());
                        // listed, not written to. A build machine has no stick
                        // in it, and the interesting thing is that the pane
                        // says so rather than offering the disk it booted from.
                        if (pane == "stick")
                            Console.WriteLine("stick: " + await window.ListSticks());
                        // asked what it would do, never asked to do it: its
                        // button copies twelve gigabytes and wants a password,
                        // and neither belongs in a build. On a runner that is
                        // not a Mac the answer is that it says so, which is
                        // the half worth proving anyway.
                        if (pane == "installer")
                            Console.WriteLine("installer: " + await window.InstallerState());
                        // one turn of the loop, so what was just loaded is laid
                        // out before its picture is taken
                        await Task.Delay(1200);
                        Save(window, into.Replace(".png", $"-{pane}.png",
                                                  StringComparison.Ordinal));
                    }
                }
                catch (Exception e)
                {
                    // an unobserved exception here is a hang, not a failure,
                    // and a hang tells a build log nothing at all
                    Console.WriteLine("drive: threw " + e);
                }
                desktop.Shutdown();
            });
        }, TimeSpan.FromSeconds(2));
    }

    /// <summary>Say which faces actually got used.
    ///
    /// A font that failed to load falls back to whatever the system has, and
    /// the window still looks reasonable - which is the problem. This prints
    /// what was resolved so a build can fail on it instead of a person
    /// squinting at a screenshot.</summary>
    void ReportTypefaces()
    {
        foreach (var (key, weight) in new[]
                 {
                     ("Sans", FontWeight.Normal), ("Sans", FontWeight.SemiBold),
                     ("Mono", FontWeight.Normal),
                 })
        {
            var family = (FontFamily)Resources[key]!;
            var found = FontManager.Current.TryGetGlyphTypeface(
                new Typeface(family, FontStyle.Normal, weight), out var face);
            // numbers on both sides: the enum prints 600 as "DemiBold", which
            // is a name for the weight and not the one that was asked for
            Console.WriteLine($"typeface {key}/{(int)weight} -> " +
                              (found ? $"{face!.FamilyName} {(int)face.Weight}"
                                     : "NOT FOUND"));
        }
    }

    /// <summary>Run this once the builder has a question up, or give up.</summary>
    static void WhenAsked(MainWindow window, Func<Task> then, int secondsLeft = 90)
    {
        DispatcherTimer.RunOnce(() =>
        {
            if (secondsLeft <= 0 || window.BuilderState().Contains("asking"))
                _ = then();
            else
                WhenAsked(window, then, secondsLeft - 1);
        }, TimeSpan.FromSeconds(1));
    }

    /// <summary>The pictures the README and the site show, one per pane.
    ///
    /// A pane that did not get where its picture needs it to be ends the run
    /// with a message and a code, so a picture of a half-drawn pane is never
    /// the one that is kept.</summary>
    async Task Shots(MainWindow window, string folder, IClassicDesktopStyleApplicationLifetime desktop)
    {
        // wherever the pointer happens to be over the window, it lights nothing
        window.IsHitTestVisible = false;
        var suffix = Program.ShotsTheme == "light" ? "-light.png" : ".png";
        async Task Take(string name)
        {
            await Task.Delay(1200);
            Save(window, System.IO.Path.Combine(folder, name + suffix), 2);
        }
        try
        {
            if (Program.ShotsFrom is not null)
            {
                // filled first, every pane that draws itself from code, and the
                // theme changed under them
                _ = window.ShowBuilder();
                if ((await window.BuilderAsks("Use what was detected")).Length == 0
                    || !window.BuilderAnswers("Use it")
                    || (await window.BuilderAsks("Which macOS")).Length == 0)
                    throw new InvalidOperationException("the builder did not ask which macOS: " + window.BuilderState());
                window.BuilderDetails();
                await Task.Delay(1200);
                RequestedThemeVariant = Variant(Program.ShotsTheme);
                await Take("builder");
                await window.Show("machine");
                await Take("machine");
                desktop.Shutdown(0);
                return;
            }
            await Take("machine");
            _ = window.ShowBuilder();
            if ((await window.BuilderAsks("Use what was detected")).Length == 0
                || !window.BuilderAnswers("Use it")
                || (await window.BuilderAsks("Which macOS")).Length == 0)
                throw new InvalidOperationException("the builder did not ask which macOS: " + window.BuilderState());
            await Take("builder");
            if (!window.BuilderAnswers("Ventura"))
                throw new InvalidOperationException("Ventura was not offered");
            var ended = await window.DriveBuilder();
            if (!ended.StartsWith("rc=0 Written", StringComparison.Ordinal))
                throw new InvalidOperationException("the build did not finish: " + ended);
            await Task.Delay(3000);
            await Take("built");
            await window.Show("recovery");
            Console.WriteLine(await window.ListRecoveries());
            await Take("usb");
            foreach (var (pane, name) in new[] { ("devices", "hardware"), ("community", "community"),
                                                 ("kexts", "kexts"), ("about", "about") })
            {
                await window.Show(pane);
                await Take(name);
            }
            desktop.Shutdown(0);
        }
        catch (Exception e)
        {
            Console.WriteLine("shots: " + e.Message);
            desktop.Shutdown(1);
        }
    }

    static ThemeVariant Variant(string name) => name == "light" ? ThemeVariant.Light : ThemeVariant.Dark;

    static void Save(MainWindow window, string into, int scale = 1)
    {
        var size = new PixelSize(Math.Max(1, (int)window.ClientSize.Width) * scale,
                                 Math.Max(1, (int)window.ClientSize.Height) * scale);
        using var bitmap = new RenderTargetBitmap(size, new Vector(96 * scale, 96 * scale));
        bitmap.Render(window);
        bitmap.Save(into);
        Console.WriteLine($"wrote {into} at {size.Width}x{size.Height}");
    }
}
