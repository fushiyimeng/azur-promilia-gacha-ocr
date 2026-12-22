using System.Globalization;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace GachaDesktop;

internal sealed record CaptureProfile(Dictionary<string, double> Delays, Dictionary<string, double[]> Points, Dictionary<string, double[]> Pools, bool KeepOcrLoaded = false, bool? PreloadOcrOnStartup = null);
internal sealed record CaptureRequest(CaptureProfile Profile, string[] SelectedPools);

internal static class CaptureSettings
{
    private static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web) { WriteIndented = true };

    public static T Read<T>(string path) => JsonSerializer.Deserialize<T>(File.ReadAllText(path), Options)
        ?? throw new InvalidDataException(Lang.T("无法读取 {0}。", Path.GetFileName(path)));

    public static void Write<T>(string path, T data)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            File.WriteAllBytes(temporary, JsonSerializer.SerializeToUtf8Bytes(data, Options));
            File.Move(temporary, path, overwrite: true);
        }
        finally { File.Delete(temporary); }
    }
}

internal sealed class DeveloperWindow : Window
{
    private readonly CaptureProfile defaults;
    private readonly Dictionary<string, TextBox[]> delays = new();
    private readonly Dictionary<string, TextBox[]> points = new();
    private readonly Dictionary<string, TextBox[]> pools = new();
    private readonly CheckBox keepOcr = new() { Content = Lang.T("OCR 持续复用"), Margin = new Thickness(0, 6, 0, 0) };
    private readonly CheckBox preloadOcr = new() { Content = Lang.T("启动软件时自动加载 OCR") };
    private readonly TextBlock error = new() { Foreground = new SolidColorBrush(Color.FromRgb(160, 38, 43)), TextWrapping = TextWrapping.Wrap };

    private readonly Dictionary<string, string> DelayLabels = new()
    {
        ["afterF3"] = Lang.T("按 F3 → 开始点击"),
        ["afterObservation"] = Lang.T("打开观测详情 → 查找历史记录"),
        ["afterHistory"] = Lang.T("打开历史记录 → 定位页面"),
        ["afterPool"] = Lang.T("切换卡池 → 截图"),
        ["afterNext"] = Lang.T("点击下一页 → 截图"),
        ["afterScreenshot"] = Lang.T("名称截图 → 下一次操作"),
        ["beforePageOcr"] = Lang.T("全部页码截图 → OCR 识别"),
        ["beforeRecordOcr"] = Lang.T("每个卡池截图完成 → OCR 识别"),
    };

    private readonly Dictionary<string, string> PointLabels = new()
    {
        ["observation"] = Lang.T("进入观测"), ["history"] = Lang.T("观测详情"), ["next"] = Lang.T("下一页"),
        ["pageRegion"] = Lang.T("页码截图区域"), ["recordRegion"] = Lang.T("名称列截图区域"), ["uidRegion"] = Lang.T("UID 截图区域"),
    };

    public CaptureProfile? Result { get; private set; }

    public DeveloperWindow(Window owner, CaptureProfile profile, CaptureProfile defaults, string positionFile)
    {
        this.defaults = defaults;
        Owner = owner;
        Title = Lang.T("开发者模式 · 采集参数");
        Width = 660;
        Height = 550;
        MinWidth = 550;
        MinHeight = 430;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        FontFamily = owner.FontFamily;
        var root = new DockPanel { Margin = new Thickness(16) };
        Content = root;
        var bottom = new DockPanel { Margin = new Thickness(0, 12, 0, 0) };
        DockPanel.SetDock(bottom, Dock.Bottom);
        root.Children.Add(bottom);
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        DockPanel.SetDock(buttons, Dock.Bottom);
        bottom.Children.Add(buttons);
        bottom.Children.Add(error);
        AddButton(buttons, Lang.T("位置辅助"), (_, _) => new PositionHelperWindow(this, positionFile).ShowDialog());
        AddButton(buttons, Lang.T("恢复默认"), (_, _) => Fill(this.defaults));
        AddButton(buttons, Lang.T("取消"), (_, _) => DialogResult = false).IsCancel = true;
        AddButton(buttons, Lang.T("保存"), (_, _) => Save()).IsDefault = true;

        var tabs = new TabControl();
        root.Children.Add(tabs);
        var delayTab = AddTab(tabs, Lang.T("等待时间"), Lang.T("单位为秒，填写 0 或更大的数值，可用小数。"));
        foreach (string key in defaults.Delays.Keys)
            delays.Add(key, AddRow(delayTab, DelayLabels[key], Lang.T("秒")));
        var pointTab = AddTab(tabs, Lang.T("旧版点击点位"), Lang.T("看图采集会自动定位按钮和翻页，以下为旧版坐标配置。"));
        foreach (var entry in defaults.Points.Where(entry => entry.Value.Length == 2))
            points.Add(entry.Key, AddRow(pointTab, PointLabels[entry.Key], "X %", "Y %"));
        foreach (string name in defaults.Pools.Keys)
            pools.Add(name, AddRow(pointTab, Lang.T(name), "X %", "Y %"));
        var regionTab = AddTab(tabs, Lang.T("截图区域"), Lang.T("UID 区域以游戏画面左上角为原点，填写百分比。看图采集会自动定位页码和名称列。"));
        foreach (var entry in defaults.Points.Where(entry => entry.Value.Length == 4))
            points.Add(entry.Key, AddRow(regionTab, PointLabels[entry.Key], Lang.T("左 X %"), Lang.T("上 Y %"), Lang.T("右 X %"), Lang.T("下 Y %")));
        var ocrTab = AddTab(tabs, "OCR", Lang.T("启动时自动加载会同时开启持续复用。仅开启持续复用时，首次采集才加载模型。关闭持续复用后，每次采集单独加载和释放。"));
        preloadOcr.Checked += (_, _) => keepOcr.IsChecked = true;
        keepOcr.Unchecked += (_, _) => preloadOcr.IsChecked = false;
        ocrTab.Children.Add(preloadOcr);
        ocrTab.Children.Add(keepOcr);
        Fill(profile);
    }

    private static StackPanel AddTab(TabControl tabs, string title, string hint)
    {
        var form = new StackPanel { Margin = new Thickness(12) };
        form.Children.Add(new TextBlock { Text = hint, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 10) });
        tabs.Items.Add(new TabItem { Header = title, Content = new ScrollViewer { Content = form, VerticalScrollBarVisibility = ScrollBarVisibility.Auto } });
        return form;
    }

    private static TextBox[] AddRow(Panel panel, string label, params string[] axes)
    {
        var row = new DockPanel { Margin = new Thickness(0, 3, 0, 4), LastChildFill = false };
        row.Children.Add(new TextBlock { Text = label, Width = 175, VerticalAlignment = VerticalAlignment.Center });
        panel.Children.Add(row);
        return axes.Select(axis =>
        {
            var editor = new TextBox { Width = 72, Padding = new Thickness(5, 2, 5, 2) };
            var field = new StackPanel { Margin = new Thickness(0, 0, 8, 0) };
            System.Windows.Automation.AutomationProperties.SetName(editor, $"{label} {axis}");
            field.Children.Add(new TextBlock { Text = axis, FontSize = 10, Foreground = Brushes.DimGray });
            field.Children.Add(editor);
            row.Children.Add(field);
            return editor;
        }).ToArray();
    }

    private static Button AddButton(Panel panel, string label, RoutedEventHandler click)
    {
        var button = new Button { Content = label, Padding = new Thickness(13, 5, 13, 5), Margin = new Thickness(8, 0, 0, 0) };
        button.Click += click;
        panel.Children.Add(button);
        return button;
    }

    private void Fill(CaptureProfile profile)
    {
        keepOcr.IsChecked = profile.KeepOcrLoaded;
        preloadOcr.IsChecked = profile.KeepOcrLoaded && profile.PreloadOcrOnStartup == true;
        foreach (var entry in delays) entry.Value[0].Text = Format(profile.Delays.GetValueOrDefault(entry.Key, defaults.Delays[entry.Key]));
        CopyValues(points, profile.Points, defaults.Points);
        CopyValues(pools, profile.Pools, defaults.Pools);
        error.Text = "";
    }

    private static string Format(double value) => value.ToString(CultureInfo.CurrentCulture);

    private static void CopyValues(Dictionary<string, TextBox[]> editors, Dictionary<string, double[]> values, Dictionary<string, double[]> fallback)
    {
        foreach (var entry in editors)
        {
            double[] numbers = values.GetValueOrDefault(entry.Key, fallback[entry.Key]);
            for (int i = 0; i < entry.Value.Length; i++) entry.Value[i].Text = Format(numbers[i]);
        }
    }

    private void Save()
    {
        try
        {
            var duration = delays.ToDictionary(entry => entry.Key, entry => Read(entry.Value[0], DelayLabels[entry.Key]));
            var positions = ReadPoints(points, key => PointLabels[key]);
            var poolPositions = ReadPoints(pools, key => key);
            Result = new(duration, positions, poolPositions, keepOcr.IsChecked == true, preloadOcr.IsChecked == true);
            DialogResult = true;
        }
        catch (FormatException failure) { error.Text = failure.Message; }
    }

    private static Dictionary<string, double[]> ReadPoints(Dictionary<string, TextBox[]> editors, Func<string, string> label)
        => editors.ToDictionary(entry => entry.Key, entry =>
        {
            string name = label(entry.Key);
            double[] values = entry.Value.Select(field => Read(field, name, 100)).ToArray();
            if (values.Length == 4 && (values[0] >= values[2] || values[1] >= values[3]))
                throw new FormatException(Lang.T("{0}的右、下边界必须大于左、上边界。", name));
            return values;
        });

    private static double Read(TextBox field, string label, int? maximum = null)
    {
        if (!double.TryParse(field.Text, NumberStyles.Float, CultureInfo.CurrentCulture, out double value) ||
            !double.IsFinite(value) || value < 0 || (maximum is int limit && value > limit))
            throw new FormatException(maximum is int upper
                ? Lang.T("{0}请输入 0 到 {1} 之间的数值。", label, upper)
                : Lang.T("{0}请输入 0 或更大的数值。", label));
        return value;
    }
}
