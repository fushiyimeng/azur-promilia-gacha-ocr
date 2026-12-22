using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Threading;

namespace GachaDesktop;

internal sealed record PositionHotkey(Key Key, ModifierKeys Modifiers)
{
    public override string ToString() => Modifiers == ModifierKeys.None
        ? Key.ToString()
        : $"{Modifiers.ToString().Replace(", ", " + ")} + {Key}";
}

internal sealed record PositionSample(DateTimeOffset SavedAt, int X, int Y, double PercentX, double PercentY,
    int ScreenWidth, int ScreenHeight)
{
    [JsonIgnore] public bool OnPrimary => X >= 0 && X < ScreenWidth && Y >= 0 && Y < ScreenHeight;
    [JsonIgnore] public string PixelLabel => $"{X}, {Y}";
    [JsonIgnore] public string PercentLabel => FormattableString.Invariant($"{PercentX:0.###}%, {PercentY:0.###}%");
    [JsonIgnore] public string TimeLabel => SavedAt.ToLocalTime().ToString("MM-dd HH:mm:ss", CultureInfo.CurrentCulture);

    public static PositionSample FromPixels(int x, int y, int width, int height) =>
        new(DateTimeOffset.Now, x, y, 100.0 * x / width, 100.0 * y / height, width, height);
}

internal sealed record PositionLog(PositionHotkey Hotkey, PositionSample[] Samples);

internal sealed class PositionHelperWindow : Window
{
    private const int HotkeyMessage = 0x0312;
    private const uint NoRepeat = 0x4000;
    private const int FirstHotkey = 1;
    private const int SecondHotkey = 2;
    private readonly string stateFile;
    private readonly DispatcherTimer refresh = new() { Interval = TimeSpan.FromMilliseconds(75) };
    private readonly TextBox hotkeyField = new() { IsReadOnly = true, Width = 175, Padding = new Thickness(6, 3, 6, 3) };
    private readonly TextBlock live = new() { FontSize = 16, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 12, 0, 6) };
    private readonly TextBlock status = new() { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 0, 9) };
    private readonly DataGrid history = new() { IsReadOnly = true, AutoGenerateColumns = false, CanUserAddRows = false,
        SelectionMode = DataGridSelectionMode.Single, HeadersVisibility = DataGridHeadersVisibility.Column };
    private HwndSource? source;
    private int registeredId;
    private PositionHotkey? activeHotkey;
    private PositionLog log;

    public PositionHelperWindow(Window owner, string stateFile)
    {
        this.stateFile = stateFile;
        log = new(new PositionHotkey(Key.F8, ModifierKeys.None), []);
        Owner = owner;
        Title = Lang.T("位置辅助");
        Width = 570;
        Height = 420;
        MinWidth = 490;
        MinHeight = 320;
        Topmost = true;
        FontFamily = owner.FontFamily;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        var root = new DockPanel { Margin = new Thickness(14) };
        Content = root;
        var top = new StackPanel();
        DockPanel.SetDock(top, Dock.Top);
        root.Children.Add(top);
        var shortcut = new StackPanel { Orientation = Orientation.Horizontal };
        shortcut.Children.Add(new TextBlock { Text = Lang.T("保存坐标快捷键"), Margin = new Thickness(0, 0, 9, 0), VerticalAlignment = VerticalAlignment.Center });
        shortcut.Children.Add(hotkeyField);
        top.Children.Add(shortcut);
        top.Children.Add(new TextBlock { Text = Lang.T("点快捷键框后按新的键或组合键。把鼠标移到目标位置，按快捷键保存，无需切回本窗口。"),
            TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 0) });
        top.Children.Add(live);
        top.Children.Add(status);
        var bottom = new DockPanel { Margin = new Thickness(0, 8, 0, 0) };
        DockPanel.SetDock(bottom, Dock.Bottom);
        root.Children.Add(bottom);
        var actions = new StackPanel { Orientation = Orientation.Horizontal };
        var copy = new Button { Content = Lang.T("复制选中坐标"), Padding = new Thickness(8, 3, 8, 3), IsEnabled = false };
        var delete = new Button { Content = Lang.T("删除选中坐标"), Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(6, 0, 0, 0), IsEnabled = false };
        actions.Children.Add(copy);
        actions.Children.Add(delete);
        DockPanel.SetDock(actions, Dock.Right);
        bottom.Children.Add(actions);
        bottom.Children.Add(new TextBlock { Text = Lang.T("百分比以主屏幕为基准。"), VerticalAlignment = VerticalAlignment.Center });
        copy.Click += (_, _) => CopyPosition();
        delete.Click += (_, _) => DeletePosition();
        history.SelectionChanged += (_, _) => copy.IsEnabled = delete.IsEnabled = history.SelectedItem is PositionSample;
        AddColumn(Lang.T("时间"), nameof(PositionSample.TimeLabel), 110);
        AddColumn(Lang.T("绝对坐标（px）"), nameof(PositionSample.PixelLabel), 128);
        AddColumn(Lang.T("主屏百分比（X, Y）"), nameof(PositionSample.PercentLabel), 173);
        root.Children.Add(history);

        hotkeyField.PreviewKeyDown += ChooseHotkey;
        System.Windows.Automation.AutomationProperties.SetName(hotkeyField, Lang.T("保存坐标快捷键"));
        SourceInitialized += StartListening;
        Closing += StopListening;
        refresh.Tick += (_, _) =>
        {
            if (TryPosition(out PositionSample? sample))
                live.Text = $"{sample!.PixelLabel} px    ·    {sample.PercentLabel}{(sample.OnPrimary ? "" : "  " + Lang.T("副屏"))}";
        };
    }

    private void AddColumn(string label, string property, double width) => history.Columns.Add(new DataGridTextColumn
    {
        Header = label, Binding = new System.Windows.Data.Binding(property), Width = new DataGridLength(width)
    });

    private void StartListening(object? sender, EventArgs e)
    {
        source = (HwndSource)PresentationSource.FromVisual(this);
        source.AddHook(HandleMessage);
        try
        {
            log = ReadLog();
            ShowHistory();
            if (Register(log.Hotkey)) status.Text = Lang.T("按 {0} 保存坐标。", activeHotkey!);
        }
        catch (Exception error) { status.Text = Lang.T("读取位置记录失败。{0}", error.Message); }
        RefreshHotkeyLabel();
        refresh.Start();
    }

    private void StopListening(object? sender, EventArgs e)
    {
        refresh.Stop();
        if (source is null) return;
        if (registeredId != 0) UnregisterHotKey(source.Handle, registeredId);
        source.RemoveHook(HandleMessage);
    }

    private void ChooseHotkey(object sender, KeyEventArgs e)
    {
        e.Handled = true;
        if (e.IsRepeat) return;
        Key key = e.Key == Key.System ? e.SystemKey : e.Key;
        if (key is Key.None or Key.LeftCtrl or Key.RightCtrl or Key.LeftAlt or Key.RightAlt or Key.LeftShift or Key.RightShift or Key.LWin or Key.RWin) return;
        var requested = new PositionHotkey(key, Keyboard.Modifiers);
        if (!Register(requested)) return;
        RefreshHotkeyLabel();
        try
        {
            UpdateLog(existing => existing with { Hotkey = requested });
            status.Text = Lang.T("已保存快捷键 {0}。把鼠标移到目标位置后即可使用。", requested);
        }
        catch (Exception error) { status.Text = Lang.T("快捷键已生效，但配置写入失败。{0}", error.Message); }
    }

    private bool Register(PositionHotkey hotkey)
    {
        if (hotkey == activeHotkey) return true;
        int id = registeredId == FirstHotkey ? SecondHotkey : FirstHotkey;
        int key = KeyInterop.VirtualKeyFromKey(hotkey.Key);
        // WPF ModifierKeys flags use the same bit assignments as RegisterHotKey.
        if (source is null || key <= 0 || !RegisterHotKey(source.Handle, id, (uint)hotkey.Modifiers | NoRepeat, (uint)key))
        {
            status.Text = activeHotkey is null ? Lang.T("无法使用 {0}，请选另一个快捷键。", hotkey) : Lang.T("无法使用 {0}，仍使用 {1}。", hotkey, activeHotkey);
            return false;
        }
        if (registeredId != 0) UnregisterHotKey(source.Handle, registeredId);
        registeredId = id;
        activeHotkey = hotkey;
        return true;
    }

    private void RefreshHotkeyLabel() => hotkeyField.Text = activeHotkey?.ToString() ?? Lang.T("未设置");

    private IntPtr HandleMessage(IntPtr hwnd, int message, IntPtr wParam, IntPtr lParam, ref bool handled)
    {
        if (message == HotkeyMessage && registeredId != 0 && wParam.ToInt32() == registeredId)
        {
            handled = true;
            SavePosition();
        }
        return IntPtr.Zero;
    }

    private void SavePosition()
    {
        if (!TryPosition(out PositionSample? sample))
        {
            status.Text = Lang.T("无法读取鼠标位置。");
            return;
        }
        try
        {
            UpdateLog(existing => existing with { Samples = [sample!, .. existing.Samples] });
            ShowHistory();
            history.SelectedIndex = 0;
            status.Text = sample!.OnPrimary ? Lang.T("坐标已保存。") : Lang.T("副屏坐标已保存。该百分比超出主屏范围。");
        }
        catch (Exception error) { status.Text = Lang.T("保存坐标失败。{0}", error.Message); }
    }

    private void CopyPosition()
    {
        if (history.SelectedItem is not PositionSample sample) return;
        try
        {
            Clipboard.SetText($"{sample.PixelLabel} px\t{sample.PercentLabel}");
            status.Text = Lang.T("已复制选中坐标。");
        }
        catch (ExternalException error) { status.Text = Lang.T("复制失败。{0}", error.Message); }
    }

    private void DeletePosition()
    {
        if (history.SelectedItem is not PositionSample selected) return;
        try
        {
            UpdateLog(existing => existing with { Samples = existing.Samples.Where(sample => sample != selected).ToArray() });
            ShowHistory();
            status.Text = Lang.T("已删除选中坐标。");
        }
        catch (Exception error) { status.Text = Lang.T("删除坐标失败。{0}", error.Message); }
    }

    private PositionLog ReadLog() => File.Exists(stateFile) ? CaptureSettings.Read<PositionLog>(stateFile) : log;

    private void UpdateLog(Func<PositionLog, PositionLog> update)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(stateFile)!);
        using var fileLock = new FileStream(stateFile + ".lock", FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        var updated = update(ReadLog());
        CaptureSettings.Write(stateFile, updated);
        log = updated;
    }

    private void ShowHistory() => history.ItemsSource = log.Samples;

    private static bool TryPosition(out PositionSample? result)
    {
        int width = GetSystemMetrics(0);
        int height = GetSystemMetrics(1);
        result = width > 0 && height > 0 && GetCursorPos(out NativePoint point)
            ? PositionSample.FromPixels(point.X, point.Y, width, height) : null;
        return result is not null;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativePoint { public int X; public int Y; }

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetCursorPos(out NativePoint point);

    [DllImport("user32.dll")]
    private static extern int GetSystemMetrics(int index);

    [DllImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool RegisterHotKey(IntPtr hwnd, int id, uint modifiers, uint virtualKey);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool UnregisterHotKey(IntPtr hwnd, int id);
}
