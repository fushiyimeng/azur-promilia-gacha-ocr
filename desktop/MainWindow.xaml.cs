using System.ComponentModel;
using System.IO;
using System.Media;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

namespace GachaDesktop;

public partial class MainWindow : Window
{
    private readonly string appDirectory = AppContext.BaseDirectory;
    private readonly string stateDirectory = Path.Combine(AppContext.BaseDirectory, "local-state");
    private readonly string pythonSetting = Path.Combine(AppContext.BaseDirectory, "local-state", "python-path.txt");
    private readonly string profilePath = Path.Combine(AppContext.BaseDirectory, "local-state", "capture-profile.json");
    private readonly Brush selectedBackground = new SolidColorBrush(Color.FromRgb(229, 238, 252));
    private History? history;
    private CaptureProfile? defaultProfile;
    private CaptureProfile? captureProfile;
    private string? selectedPython;
    private CancellationTokenSource? cancellation;
    private bool closeWhenDone;
    private bool refreshingAccounts;
    private HistorySnapshot? currentSnapshot;
    private string? previewName;

    public MainWindow()
    {
        InitializeComponent();
        Navigate(OverviewPage, OverviewNav);
        StarFilter.SelectedIndex = 0;
        InitializeCaptureProfile();
        try
        {
            if (File.Exists(pythonSetting)) selectedPython = File.ReadAllText(pythonSetting).Trim();
            history = new History(appDirectory, stateDirectory);
            string active = Path.Combine(stateDirectory, "active-uid.txt");
            string? uid = File.Exists(active) ? File.ReadAllText(active).Trim() : null;
            bool hasAccount = history.Accounts().Contains(uid);
            ApplyHistory(hasAccount ? history.LoadAccount(uid!) : history.Load());
            RefreshAccounts(hasAccount ? uid : null);
        }
        catch (Exception error)
        {
            SourceStatus.Text = "读取失败";
            SourceTitle.Text = "无法加载记录";
            SourceDetails.Text = error.Message;
            AppendLog(error.Message);
        }
        PythonLabel.Text = selectedPython ?? "Python 环境将在开始时自动检测";
    }

    private void InitializeCaptureProfile()
    {
        try
        {
            defaultProfile = CaptureSettings.Read<CaptureProfile>(Path.Combine(appDirectory, "collector", "data", "capture-defaults.json"));
            captureProfile = defaultProfile;
            foreach (string pool in defaultProfile.Pools.Keys)
                PoolChecks.Children.Add(new CheckBox { Content = pool, IsChecked = true, Margin = new Thickness(0, 2, 15, 3) });
            if (File.Exists(profilePath))
            {
                var saved = CaptureSettings.Read<CaptureProfile>(profilePath);
                captureProfile = new CaptureProfile(
                    new(defaultProfile.Delays.Concat(saved.Delays).GroupBy(pair => pair.Key).ToDictionary(group => group.Key, group => group.Last().Value)),
                    new(defaultProfile.Points.Concat(saved.Points).GroupBy(pair => pair.Key).ToDictionary(group => group.Key, group => group.Last().Value)),
                    new(defaultProfile.Pools.Concat(saved.Pools).GroupBy(pair => pair.Key).ToDictionary(group => group.Key, group => group.Last().Value)));
            }
        }
        catch (Exception error)
        {
            CaptureStatus.Text = "读取采集设置失败";
            AppendLog(error.Message);
        }
    }

    private void ApplyHistory(HistorySnapshot snapshot)
    {
        currentSnapshot = snapshot;
        PoolView[] pools = history!.MakeViews(snapshot);
        int total = pools.Sum(pool => pool.Draws.Length);
        int gold = pools.Sum(pool => pool.GoldCount);
        double expected = pools.Sum(pool => pool.ExpectedGold);
        TotalValue.Text = total.ToString("N0");
        GoldValue.Text = gold.ToString("N0");
        AverageValue.Text = History.Average(pools.Sum(pool => pool.CompletedPulls), gold);
        ValueTotal.Text = ((long)total * 160).ToString("N0");
        LuckValue.Text = History.Luck(total, gold, expected);
        LuckValue.ToolTip = $"按卡池综合五星概率估算期望 {expected:F1} 金，实际获得 {gold} 金。欧皇降世为实际达到期望的 145% 或以上。";
        PoolList.ItemsSource = pools;
        PoolScope[] scopes = [new("全部卡池", pools), .. pools.Select(pool => new PoolScope(pool.Name, [pool]))];
        SetPoolScopes(PoolFilter, scopes);
        SetPoolScopes(CollectionFilter, scopes);
        SourceStatus.Text = total > 0 ? "已加载" : "暂无记录";
        SourceTitle.Text = previewName ?? (snapshot.Uid is string uid ? $"本地账号 UID {uid}" : total > 0 ? "本地历史记录" : "导入 JSON 或开始采集");
        string date = snapshot.CapturedAt == default ? "本地 JSON 数据" : $"{snapshot.CapturedAt.ToLocalTime():yyyy-MM-dd HH:mm:ss}";
        SourceDetails.Text = $"{date} · 已获取 {pools.Length} 个卡池";
    }

    private static void SetPoolScopes(ComboBox filter, PoolScope[] scopes)
    {
        string? selected = (filter.SelectedItem as PoolScope)?.Name;
        filter.ItemsSource = scopes;
        filter.SelectedItem = scopes.FirstOrDefault(scope => scope.Name == selected) ?? scopes[0];
    }

    private void FilterCollection(object sender, SelectionChangedEventArgs e)
    {
        if (CollectionFilter.SelectedItem is not PoolScope scope || history is null) return;
        int gold = scope.Pools.Sum(pool => pool.GoldCount);
        int limited = scope.Pools.Where(pool => pool.Type.EndsWith("_limited", StringComparison.Ordinal)).Sum(pool => pool.GoldCount);
        CollectionSummary.Text = gold == 0 ? "暂无五星" : $"共 {gold} 金 · 限定池 {limited} 金 · 其他池 {gold - limited} 金";
        CollectionList.ItemsSource = history.Collection(scope.Pools);
    }

    private void ShowArtwork(object sender, RoutedEventArgs e)
    {
        if (((Button)sender).Tag is not CollectionItem { ArtPath: string path } item) return;
        var image = new BitmapImage();
        image.BeginInit();
        image.UriSource = new Uri(path);
        image.DecodePixelHeight = 950;
        image.EndInit();
        var preview = new Window
        {
            Owner = this, Title = $"{item.Name} · 立绘", Width = 680, Height = 720,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Background = new SolidColorBrush(Color.FromRgb(247, 244, 238)),
            Content = new Image { Source = image, Stretch = Stretch.Uniform, Margin = new Thickness(12) },
        };
        preview.ShowDialog();
    }

    private void ShowOverview(object sender, RoutedEventArgs e) => Navigate(OverviewPage, OverviewNav);
    private void ShowCapture(object sender, RoutedEventArgs e) => Navigate(CapturePage, CaptureNav);
    private void ShowRecords(object sender, RoutedEventArgs e) => Navigate(RecordsPage, RecordsNav);

    private void ShowPoolRecords(object sender, RoutedEventArgs e)
    {
        if (((Button)sender).Tag is PoolView pool)
            PoolFilter.SelectedItem = PoolFilter.Items.Cast<PoolScope>().First(scope => scope.Name == pool.Name);
        OpenRecordPage();
    }

    private void ShowCollectionRecords(object sender, RoutedEventArgs e)
    {
        PoolFilter.SelectedItem = CollectionFilter.SelectedItem;
        OpenRecordPage();
    }

    private void OpenRecordPage()
    {
        StarFilter.SelectedIndex = 0;
        NameFilter.Clear();
        Navigate(RecordsPage, RecordsNav);
    }

    private void Navigate(UIElement page, Button item)
    {
        foreach (UIElement candidate in new UIElement[] { OverviewPage, CapturePage, RecordsPage })
            candidate.Visibility = candidate == page ? Visibility.Visible : Visibility.Collapsed;
        foreach (Button button in new[] { OverviewNav, CaptureNav, RecordsNav })
            button.Background = button == item ? selectedBackground : Brushes.Transparent;
    }

    private void FilterRecords(object sender, RoutedEventArgs e)
    {
        if (RecordTable is null || PoolFilter?.SelectedItem is not PoolScope scope) return;
        string? star = (StarFilter.SelectedItem as ComboBoxItem)?.Tag as string;
        string search = NameFilter.Text.Trim();
        var rows = scope.Pools.SelectMany(pool => pool.Draws.Select((draw, index) => (pool.Name, Draw: draw, Index: index + 1)))
            .Where(row => (star is null || (row.Draw.Star?.ToString() ?? "?") == star) &&
                row.Draw.Name.Contains(search, StringComparison.OrdinalIgnoreCase))
            .Select(row => new RecordRow(row.Name, row.Index, row.Draw.Name, row.Draw.Star))
            .ToArray();
        RecordTable.ItemsSource = rows;
        MatchingCount.Text = $"{rows.Length} 条记录";
    }

    private void SelectAllCapturePools(object sender, RoutedEventArgs e) => SetCapturePoolChecks(true);
    private void ClearCapturePools(object sender, RoutedEventArgs e) => SetCapturePoolChecks(false);

    private void SetCapturePoolChecks(bool selected)
    {
        foreach (CheckBox check in PoolChecks.Children) check.IsChecked = selected;
    }

    private void EditCaptureProfile(object sender, RoutedEventArgs e)
    {
        if (captureProfile is null || defaultProfile is null) return;
        var editor = new DeveloperWindow(this, captureProfile, defaultProfile, Path.Combine(stateDirectory, "positions.json"));
        if (editor.ShowDialog() != true || editor.Result is null) return;
        try
        {
            CaptureSettings.Write(profilePath, editor.Result);
            captureProfile = editor.Result;
            CaptureStatus.Text = "已保存采集参数。";
        }
        catch (Exception error)
        {
            CaptureStatus.Text = "采集参数保存失败。";
            AppendLog(error.Message);
        }
    }

    private void SelectPython(object sender, RoutedEventArgs e)
    {
        var picker = new OpenFileDialog { Title = "选择原采集环境的 Python", Filter = "Python (python.exe)|python.exe|可执行文件 (*.exe)|*.exe" };
        if (picker.ShowDialog(this) != true) return;
        try
        {
            Directory.CreateDirectory(stateDirectory);
            File.WriteAllText(pythonSetting, picker.FileName);
            selectedPython = picker.FileName;
            PythonLabel.Text = selectedPython;
        }
        catch (Exception error)
        {
            CaptureStatus.Text = "保存 Python 路径失败";
            AppendLog(error.Message);
        }
    }

    private async void StartCapture(object sender, RoutedEventArgs e)
    {
        if (cancellation is not null) return;
        Navigate(CapturePage, CaptureNav);
        string[] selectedPools = PoolChecks.Children.Cast<CheckBox>().Where(check => check.IsChecked == true)
            .Select(check => (string)check.Content).ToArray();
        if (captureProfile is null || selectedPools.Length == 0)
        {
            CaptureStatus.Text = captureProfile is null ? "采集设置未加载。" : "请至少勾选一个卡池。";
            return;
        }
        var request = new CaptureRequest(captureProfile, selectedPools);
        string fallbackUid = ManualUid.Text.Trim();
        using var stop = new CancellationTokenSource();
        cancellation = stop;
        SetRunning(true);
        CaptureLog.Clear();
        CaptureStatus.Text = "正在检测 Python 采集环境…";
        try
        {
            Directory.CreateDirectory(stateDirectory);
            using var captureLock = new FileStream(Path.Combine(stateDirectory, "capture.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
            history ??= new History(appDirectory, stateDirectory);
            string collector = Path.Combine(appDirectory, "collector");
            PythonCommand python = await CaptureProcess.FindPython(selectedPython, collector, stop.Token);
            PythonLabel.Text = python.Executable;
            string runDirectory = Path.Combine(stateDirectory, "runs", $"{DateTime.Now:yyyyMMdd-HHmmss}-{Guid.NewGuid():N}");
            Directory.CreateDirectory(runDirectory);
            CaptureSettings.Write(Path.Combine(runDirectory, "request.json"), request);
            AppendLog($"采集卡池  {string.Join("、", selectedPools)}");
            AppendLog($"本次采集目录  {runDirectory}");
            CaptureStatus.Text = "正在预热 OCR。请将游戏置于主屏幕前台。";
            int code = await CaptureProcess.Collect(python, collector, runDirectory,
                line => Dispatcher.BeginInvoke(() => ReportCollectorLine(line)), stop.Token);
            if (code != 0) throw new InvalidOperationException($"采集结束，退出代码 {code}。请查看下方日志。");
            stop.Token.ThrowIfCancellationRequested();
            var snapshot = history.ReadCapture(Path.Combine(runDirectory, "by_pool"), selectedPools);
            string uidFile = Path.Combine(runDirectory, "uid.txt");
            string? uid = File.Exists(uidFile) ? File.ReadAllText(uidFile).Trim() : null;
            if (!History.ValidUid(uid))
                uid = History.ValidUid(fallbackUid) ? fallbackUid : PromptUid("未识别到 UID，请输入本次采集的账号 UID。", fallbackUid);
            if (uid is null)
            {
                previewName = "本次采集 · 待保存到账号";
                ApplyHistory(snapshot);
                RefreshAccounts(null, preview: true);
                CaptureStatus.Text = "采集完成。可用「保存到本地记录」补填 UID。";
                return;
            }
            SaveToAccount(snapshot, uid, selectedPools);
            CaptureStatus.Text = $"已保存至 UID {uid}，更新 {selectedPools.Length} 个卡池、{selectedPools.Sum(pool => snapshot.Pools[pool].Length)} 条记录。";
        }
        catch (OperationCanceledException)
        {
            CaptureStatus.Text = "采集已停止。";
        }
        catch (Exception error)
        {
            CaptureStatus.Text = "采集未完成。";
            AppendLog(error.Message);
        }
        finally
        {
            cancellation = null;
            SetRunning(false);
            if (closeWhenDone) Close();
        }
    }

    private void ReportCollectorLine(string line)
    {
        AppendLog(line);
        if (cancellation is null || cancellation.IsCancellationRequested) return;
        if (line.Contains("请在游戏里按 F3", StringComparison.Ordinal))
        {
            CaptureStatus.Text = "等待游戏中的 F3，限时 120 秒。";
            SystemSounds.Asterisk.Play();
        }
        else if (line.Contains("开始自动流程", StringComparison.Ordinal))
            CaptureStatus.Text = "正在采集，请保持游戏在前台。";
        else if (line.Contains("[阶段", StringComparison.Ordinal))
            CaptureStatus.Text = line[line.IndexOf("[阶段", StringComparison.Ordinal)..];
    }

    private void AppendLog(string line)
    {
        CaptureLog.AppendText(line + Environment.NewLine);
        CaptureLog.ScrollToEnd();
    }

    private void SetRunning(bool running)
    {
        StartButton.IsEnabled = !running;
        QuickStart.IsEnabled = !running;
        PythonButton.IsEnabled = !running;
        DeveloperButton.IsEnabled = !running;
        PoolChecks.IsEnabled = !running;
        SelectAllPoolsButton.IsEnabled = !running;
        ClearPoolsButton.IsEnabled = !running;
        ImportButton.IsEnabled = !running;
        SaveAccountButton.IsEnabled = !running;
        AccountPicker.IsEnabled = !running;
        ManualUid.IsEnabled = !running;
        CancelButton.IsEnabled = running;
        CaptureProgress.Visibility = running ? Visibility.Visible : Visibility.Collapsed;
    }

    private void CancelCapture(object sender, RoutedEventArgs e)
    {
        CaptureStatus.Text = "正在停止采集…";
        CancelButton.IsEnabled = false;
        cancellation?.Cancel();
    }

    private void WindowClosing(object? sender, CancelEventArgs e)
    {
        if (cancellation is null) return;
        e.Cancel = true;
        closeWhenDone = true;
        cancellation.Cancel();
    }
}
