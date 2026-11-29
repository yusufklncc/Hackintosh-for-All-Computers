// A colour of the theme, on something made in code.
//
// Bound to the theme rather than read from it. Read once, a colour is the
// theme's it was read in, and when the system turned from light to dark with
// the window open the rows drawn this way kept dark ink on a dark ground: the
// limits on the Machine pane and the EFI pane's details could not be read.
// XAML's DynamicResource is the same thing, and this is it, from code.
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Documents;
using Avalonia.Markup.Xaml.MarkupExtensions;

namespace Shell.Views;

public static class Paint
{
    static T To<T>(T on, AvaloniaProperty property, string key) where T : AvaloniaObject
    {
        on[!property] = new DynamicResourceExtension(key);
        return on;
    }

    /// <summary>Its ink: a key of the theme dictionaries in App.axaml.</summary>
    public static TextBlock Ink(this TextBlock on, string key) => To(on, TextBlock.ForegroundProperty, key);
    public static Run Ink(this Run on, string key) => To(on, TextElement.ForegroundProperty, key);

    public static Border Ground(this Border on, string key) => To(on, Border.BackgroundProperty, key);
    public static Border Edge(this Border on, string key) => To(on, Border.BorderBrushProperty, key);
}
