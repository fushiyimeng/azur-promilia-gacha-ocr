using System.Globalization;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace GachaDesktop;

internal sealed record CaptureProfile(Dictionary<string, double> Delays, Dictionary<string, double[]> Points, Dictionary<string, double[]> Pools);
internal sealed record CaptureRequest(CaptureProfile Profile, string[] SelectedPools);

internal static class CaptureSettings
{
    private static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web) { WriteIndented = true };

    public static T Read<T>(string path) => JsonSerializer.Deserialize<T>(File.ReadAllText(path), Options)
        ?? throw new InvalidDataException($"无法读取 {Path.GetFileName(path)}。");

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
    private readonly TextBlock error = new() { Foreground = new SolidColorBrush(Color.FromRgb(160, 38, 43)), TextWrapping = TextWrapping.Wrap };

    private static readonly Dictionary<string, string> DelayLabels = new()
    {
        ["afterF3"] = "按 F3 → 开始点击",
        ["afterObservation"] = "进入观测 → 点击观测详情",
        ["afterHistory"] = "打开观测详情 → 读取 UID",
        ["afterPool"] = "切换卡池 → 截图",
        ["afterNext"] = "点击下一页 → 截图",
        ["afterScreenshot"] = "名称截图 → 下一次操作",
        ["beforePageOcr"] = "全部页码截图 → OCR 识别",
        ["beforeRecordOcr"] = "全部名称截图 → OCR 识别",
    };

    private static readonly Dictionary<string, string> PointLabels = new()
    {
        ["observation"] = "进入观测", ["history"] = "观测详情", ["next"] = "下一页",
        ["pageRegion"] = "页码截图区域", ["recordRegion"] = "名称列截图区域", ["uidRegion"] = "UID 截图区域",
    };

    public CaptureProfile? Result { get; private set; }

    public DeveloperWindow(Window owner, CaptureProfile profile, CaptureProfile defaults, string positionFile)
    {
        this.defaults = defaults;
        Owner = owner;
        Title = "开发者模式 · 采集参数";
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
        AddButton(buttons, "位置辅助", (_, _) => new PositionHelperWindow(this, positionFile).ShowDialog());
        AddButton(buttons, "恢复默认", (_, _) => Fill(this.defaults));
        AddButton(buttons, "取消", (_, _) => DialogResult = false).IsCancel = true;
        AddButton(buttons, "保存", (_, _) => Save()).IsDefault = true;

        var tabs = new TabControl();
        root.Children.Add(tabs);
        var delayTab = AddTab(tabs, "等待时间", "单位为秒，填写 0 或更大的数值，可用小数。");
        foreach (string key in defaults.Delays.Keys)
            delays.Add(key, AddRow(delayTab, DelayLabels[key], "秒"));
        var pointTab = AddTab(tabs, "点击点位", "以主屏幕左上角为原点，X 和 Y 都填写 0–100 的百分比。");
        foreach (var entry in defaults.Points.Where(entry => entry.Value.Length == 2))
            points.Add(entry.Key, AddRow(pointTab, PointLabels[entry.Key], "X %", "Y %"));
        foreach (string name in defaults.Pools.Keys)
            pools.Add(name, AddRow(pointTab, name, "X %", "Y %"));
        var regionTab = AddTab(tabs, "截图区域", "以主屏幕左上角为原点，顺序为左 X、上 Y、右 X、下 Y，单位均为 %。");
        foreach (var entry in defaults.Points.Where(entry => entry.Value.Length == 4))
            points.Add(entry.Key, AddRow(regionTab, PointLabels[entry.Key], "左 X %", "上 Y %", "右 X %", "下 Y %"));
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
            Result = new(duration, positions, poolPositions);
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
                throw new FormatException($"{name}的右、下边界必须大于左、上边界。");
            return values;
        });

    private static double Read(TextBox field, string label, int? maximum = null)
    {
        if (!double.TryParse(field.Text, NumberStyles.Float, CultureInfo.CurrentCulture, out double value) ||
            !double.IsFinite(value) || value < 0 || (maximum is int limit && value > limit))
            throw new FormatException(maximum is int upper
                ? $"{label}请输入 0 到 {upper} 之间的数值。"
                : $"{label}请输入 0 或更大的数值。");
        return value;
    }
}
