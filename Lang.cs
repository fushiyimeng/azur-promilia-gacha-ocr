using System.IO;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace GachaDesktop;

internal static class Lang
{
    internal static readonly string[] Codes = ["zh-CN", "zh-TW", "ja", "ko", "en"];
    internal static readonly string[] Labels = ["简体中文", "繁體中文", "日本語", "한국어", "English"];
    private static readonly string Root = AppContext.BaseDirectory;
    private static readonly string FileName = Path.Combine(Root, "local-state", "language.json");
    private static readonly Dictionary<string, Dictionary<string, string>> Table =
        CaptureSettings.Read<Dictionary<string, Dictionary<string, string>>>(Path.Combine(Root, "bundled", "data", "ui.json"));
    private static readonly Dictionary<string, JsonElement> Items =
        CaptureSettings.Read<Dictionary<string, JsonElement>>(Path.Combine(Root, "collector", "data", "names.json"));
    private static readonly Dictionary<string, string> KoreanNames = Items
        .SelectMany(pair => pair.Value.GetProperty("aliases").EnumerateArray()
            .Append(pair.Value.GetProperty("ko"))
            .Select(value => (Name: value.GetString() ?? "", Canonical: pair.Key)))
        .Where(entry => HasHangul(entry.Name))
        .GroupBy(entry => KoreanKey(entry.Name), entry => entry.Canonical, StringComparer.Ordinal)
        .Where(group => group.Distinct().Count() == 1)
        .ToDictionary(group => group.Key, group => group.First(), StringComparer.Ordinal);
    internal static string Code { get; private set; } = "zh-CN";
    internal static string Game { get; private set; } = "auto";
    internal static FontFamily Font => new(Code switch {
        "en" => "Segoe UI, Microsoft YaHei UI",
        "ja" => "Yu Gothic UI, Meiryo, Microsoft YaHei UI",
        "ko" => "Malgun Gothic, Microsoft YaHei UI",
        "zh-TW" => "Microsoft JhengHei UI, Microsoft YaHei UI",
        _ => "Microsoft YaHei UI"
    });

    internal static void Initialize()
    {
        if (File.Exists(FileName))
        {
            try
            {
                var saved = CaptureSettings.Read<string[]>(FileName);
                if (saved.Length == 2 && Codes.Contains(saved[0]) && (saved[1] == "auto" || Codes.Contains(saved[1])))
                    (Code, Game) = (saved[0], saved[1]);
            }
            catch (Exception ex) when (ex is JsonException or IOException or InvalidDataException or UnauthorizedAccessException) { }
        }
        Apply();
    }

    internal static void Save(string display, string game)
    {
        CaptureSettings.Write(FileName, new[] { display, game });
        (Code, Game) = (display, game);
        Apply();
    }

    private static void Apply()
    {
        foreach (var pair in Table)
            Application.Current.Resources[pair.Value["id"]] = T(pair.Key);
    }

    internal static string T(string key, params object[] args)
    {
        string text = Table.TryGetValue(key, out var entry) ? entry.GetValueOrDefault(Code, key) : key;
        return args.Length == 0 ? text : string.Format(text, args);
    }

    internal static string Item(string name) =>
        Items.TryGetValue(name, out var row) && row.TryGetProperty(Code, out var value)
            && value.GetString() is { Length: > 0 } localized ? localized : name;

    private static bool HasHangul(string name) => name.Any(character => character is >= '가' and <= '힣');

    private static string KoreanKey(string name) => new(name.Normalize(NormalizationForm.FormKC)
        .Where(character => !char.IsWhiteSpace(character) && !char.IsPunctuation(character)).ToArray());

    internal static string CanonicalKoreanName(string name) =>
        HasHangul(name) ? KoreanNames.GetValueOrDefault(KoreanKey(name), name) : name;
}

public partial class MainWindow
{
    private void OpenSettings(object sender, RoutedEventArgs e)
    {
        var panel = new StackPanel { Margin = new Thickness(24) };
        var dialog = new Window
        {
            Owner = this, Title = Lang.T("设置"), Width = 425, SizeToContent = SizeToContent.Height,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, ResizeMode = ResizeMode.NoResize,
            FontFamily = FontFamily, FontSize = 14, Content = panel, Background = Brushes.White
        };
        ComboBox Picker(string title, string[] labels, int selected)
        {
            panel.Children.Add(new TextBlock { Text = Lang.T(title), FontWeight = FontWeights.SemiBold });
            var picker = new ComboBox { ItemsSource = labels, SelectedIndex = selected,
                Padding = new Thickness(8,6,8,6), Margin = new Thickness(0,7,0,18) };
            System.Windows.Automation.AutomationProperties.SetName(picker, Lang.T(title));
            panel.Children.Add(picker);
            return picker;
        }
        var display = Picker("显示语言", Lang.Labels, Array.IndexOf(Lang.Codes, Lang.Code));
        var game = Picker("游戏语言", [Lang.T("自动识别"), .. Lang.Labels], Array.IndexOf(Lang.Codes, Lang.Game)+1);
        var privacyBox = new CheckBox
        {
            Content = Lang.T("显示完整 UID"), IsChecked = UidPrivacy.ShowFullUid,
            Margin = new Thickness(0, 0, 0, 2)
        };
        panel.Children.Add(privacyBox);
        panel.Children.Add(new TextBlock
        {
            Text = Lang.T("默认关闭。关闭时 UID 仅显示前 3 位和后 2 位，中间用 * 代替；导出内容始终脱敏。"),
            TextWrapping = TextWrapping.Wrap, FontSize = 12,
            Foreground = new SolidColorBrush(Color.FromRgb(96,113,138)), Margin = new Thickness(0, 2, 0, 14)
        });
        var hint = new TextBlock { Text = Lang.T("如未找到入口，请手动打开历史记录页后按 F3。"),
            TextWrapping = TextWrapping.Wrap, FontSize = 12,
            Foreground = new SolidColorBrush(Color.FromRgb(96,113,138)), Margin = new Thickness(0,-8,0,16) };
        panel.Children.Add(hint);
        var developer = new Button { Content = Lang.T("开发者模式") + "   ›", Padding = new Thickness(10,8,10,8),
            HorizontalContentAlignment = HorizontalAlignment.Left };
        developer.Click += (_, _) => EditCaptureProfile(dialog, e);
        panel.Children.Add(developer);
        var actions = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right,
            Margin = new Thickness(0,22,0,0) };
        var save = new Button { Content = Lang.T("保存"), IsDefault = true, Style = (Style)Resources["Primary"] };
        actions.Children.Add(new Button { Content = Lang.T("取消"), IsCancel = true, Margin = new Thickness(0,0,10,0),
            Style = (Style)Resources[typeof(Button)] });
        actions.Children.Add(save);
        panel.Children.Add(actions);
        save.Click += (_, _) => dialog.DialogResult = true;
        if (dialog.ShowDialog() != true) return;
        var oldGame = Lang.Game;
        try
        {
            UidPrivacy.Save(privacyBox.IsChecked == true);
            Lang.Save(Lang.Codes[display.SelectedIndex], game.SelectedIndex == 0 ? "auto" : Lang.Codes[game.SelectedIndex-1]);
            FontFamily = Lang.Font;
            if (oldGame != Lang.Game) { ReleaseOcrSession(); StartOcrWarmup(); }
            foreach (CheckBox box in PoolChecks.Children) box.Content = Lang.T((string)box.Tag);
            if (currentSnapshot != null && history != null)
            {
                var previous = AccountPicker.SelectedItem as AccountChoice;
                if (previewName != null) previewName = Lang.T("当前预览");
                ApplyHistory(currentSnapshot);
                RefreshAccounts(previous?.Uid, previous?.Preview == true);
                FilterRecords(this, e);
            }
            // DataGridColumn does not inherit dynamic resource changes from the visual tree.
            string[] headers = ["卡池", "记录序号", "名称", "星级"];
            for (int i = 0; i < headers.Length; i++)
                RecordTable.Columns[i].Header = Lang.T(headers[i]);
            CaptureStatus.Text = Lang.T("等待开始");
            if (selectedPython is null && ocrSession is null)
                PythonLabel.Text = Lang.T("Python 环境将在开始时自动检测");
        }
        catch (Exception error) { ShowFileError(error); }
    }
}