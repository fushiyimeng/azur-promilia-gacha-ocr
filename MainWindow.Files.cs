using System.IO;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;

namespace GachaDesktop;

public partial class MainWindow
{
    private sealed record AccountChoice(string Label, string? Uid, bool Preview = false)
    {
        public override string ToString() => Label;
    }

    private void RefreshAccounts(string? uid, bool preview = false)
    {
        refreshingAccounts = true;
        try
        {
            var choices = new List<AccountChoice> { new(Lang.T("原有记录"), null) };
            choices.AddRange(history!.Accounts().Select(id => new AccountChoice(UidPrivacy.Display(id), id)));
            if (preview) choices.Add(new AccountChoice(Lang.T("当前预览"), null, true));
            AccountPicker.ItemsSource = choices;
            AccountPicker.SelectedItem = choices.First(choice => choice.Preview == preview && (preview || choice.Uid == uid));
        }
        finally { refreshingAccounts = false; }
    }

    private void SwitchAccount(object sender, SelectionChangedEventArgs e)
    {
        if (refreshingAccounts || history is null || AccountPicker.SelectedItem is not AccountChoice { Preview: false } choice) return;
        try
        {
            var snapshot = choice.Uid is string uid ? history.LoadAccount(uid) : history.Load();
            RememberAccount(choice.Uid);
            previewName = null;
            ApplyHistory(snapshot);
            RefreshAccounts(choice.Uid);
        }
        catch (Exception error) { ShowFileError(error); }
    }

    private void RememberAccount(string? uid)
    {
        Directory.CreateDirectory(stateDirectory);
        File.WriteAllText(Path.Combine(stateDirectory, "active-uid.txt"), uid ?? "");
    }

    private void ImportRecords(object sender, RoutedEventArgs e)
    {
        if (history is null) return;
        var dialog = new OpenFileDialog { Title = Lang.T("导入一个或多个卡池记录"), Filter = Lang.T("JSON 记录|*.json"), Multiselect = true };
        if (dialog.ShowDialog(this) != true) return;
        try
        {
            var (snapshot, _) = history.Import(dialog.FileNames);
            previewName = snapshot.Uid is string uid ? Lang.T("导入预览 · UID {0}", UidPrivacy.Display(uid)) : Lang.T("导入预览");
            ApplyHistory(snapshot);
            RefreshAccounts(null, preview: true);
            CollectionFilter.SelectedIndex = 0;
            Navigate(OverviewPage, OverviewNav);
        }
        catch (Exception error) { ShowFileError(error); }
    }

    private void SaveCurrentAccount(object sender, RoutedEventArgs e)
    {
        if (history is null || currentSnapshot is null) return;
        var snapshot = currentSnapshot;
        string? uid = PromptUid(Lang.T("将当前记录保存到该 UID 的本地文件夹。"), snapshot.Uid ?? "");
        if (uid is null) return;
        if (history.Accounts().Contains(uid) && MessageBox.Show(this, Lang.T("覆盖 UID {0} 中这次记录包含的卡池？", UidPrivacy.Display(uid)),
            Lang.T("保存到本地记录"), MessageBoxButton.OKCancel, MessageBoxImage.Question) != MessageBoxResult.OK) return;
        try
        {
            Directory.CreateDirectory(stateDirectory);
            using var fileLock = new FileStream(Path.Combine(stateDirectory, "capture.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
            SaveToAccount(snapshot, uid, snapshot.Pools.Keys);
        }
        catch (Exception error) { ShowFileError(error); }
    }

    private void SaveToAccount(HistorySnapshot snapshot, string uid, IEnumerable<string> pools)
    {
        var saved = history!.SaveAccount(snapshot, uid, pools);
        RememberAccount(uid);
        previewName = null;
        ApplyHistory(saved);
        RefreshAccounts(uid);
    }

    private string? PromptUid(string hint, string initial)
    {
        bool maskedInitial = !UidPrivacy.ShowFullUid && History.ValidUid(initial);
        string shown = maskedInitial ? UidPrivacy.Mask(initial) : initial;
        var field = new TextBox { Text = shown, MaxLength = 32, Margin = new Thickness(0, 10, 0, 8), Padding = new Thickness(5) };
        var error = new TextBlock { Foreground = System.Windows.Media.Brushes.Firebrick };
        var confirm = new Button { Content = Lang.T("保存"), IsDefault = true, Padding = new Thickness(13, 5, 13, 5) };
        var cancel = new Button { Content = Lang.T("取消"), IsCancel = true, Padding = new Thickness(13, 5, 13, 5), Margin = new Thickness(8, 0, 0, 0) };
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 9, 0, 0) };
        buttons.Children.Add(confirm);
        buttons.Children.Add(cancel);
        var content = new StackPanel { Margin = new Thickness(16) };
        content.Children.Add(new TextBlock { Text = hint, TextWrapping = TextWrapping.Wrap });
        content.Children.Add(field);
        content.Children.Add(error);
        content.Children.Add(buttons);
        var dialog = new Window { Title = Lang.T("账号 UID"), Width = 400, SizeToContent = SizeToContent.Height,
            ResizeMode = ResizeMode.NoResize, Owner = this, WindowStartupLocation = WindowStartupLocation.CenterOwner, Content = content };
        dialog.Loaded += (_, _) => { field.Focus(); field.SelectAll(); };
        confirm.Click += (_, _) =>
        {
            string entered = field.Text.Trim();
            if ((maskedInitial && entered == shown) || History.ValidUid(entered)) dialog.DialogResult = true;
            else error.Text = Lang.T("请输入纯数字 UID。");
        };
        if (dialog.ShowDialog() != true) return null;
        string value = field.Text.Trim();
        return maskedInitial && value == shown ? initial : value;
    }

    private void ExportRecords(object sender, RoutedEventArgs e)
    {
        if (currentSnapshot is null) return;
        var dialog = new SaveFileDialog { Title = Lang.T("导出抽卡记录或完整页面"), FileName = $"{Lang.T("抽卡记录")}{(currentSnapshot.Uid is string uid ? "-" + UidPrivacy.MaskForFile(uid) : "")}",
            Filter = Lang.T("Excel 工作簿|*.xlsx|CSV 表格|*.csv|纯文本|*.txt|JSON 记录|*.json|高清完整页面|*.png") };
        if (dialog.ShowDialog(this) != true) return;
        try
        {
            var visibleRows = (RecordTable.ItemsSource as RecordRow[] ?? []);
            if (dialog.FilterIndex == 5)
            {
                if (OverviewPage.Visibility == Visibility.Visible)
                {
                    double offset = OverviewPage.VerticalOffset;
                    string originalTitle = SourceTitle.Text;
                    if (currentSnapshot.Uid is string titleUid)
                        SourceTitle.Text = UidPrivacy.SanitizeForExport(originalTitle, titleUid);
                    try
                    {
                        OverviewPage.ScrollToTop();
                        OverviewPage.UpdateLayout();
                        RecordExport.OverviewPng(dialog.FileName, OverviewContent);
                    }
                    finally { SourceTitle.Text = originalTitle; OverviewPage.ScrollToVerticalOffset(offset); }
                }
                else if (RecordsPage.Visibility == Visibility.Visible)
                    RecordExport.RecordsPng(dialog.FileName, visibleRows, (PoolFilter.SelectedItem as PoolScope)?.DisplayName ?? Lang.T("全部卡池"), UidPrivacy.Mask(currentSnapshot.Uid), NameFilter.Text, (StarFilter.SelectedItem as ComboBoxItem)?.Content?.ToString() ?? Lang.T("全部"));
                else
                    RecordExport.TextPagePng(dialog.FileName, Lang.T("抽卡采集"), UidPrivacy.SanitizeForExport(CaptureStatus.Text, currentSnapshot.Uid), UidPrivacy.SanitizeForExport(CaptureLog.Text, currentSnapshot.Uid));
            }
            else
            {
                var snapshot = currentSnapshot;
                if (RecordsPage.Visibility == Visibility.Visible)
                {
                    var filtered = visibleRows.GroupBy(row => row.Pool).ToDictionary(group => group.Key,
                        group => group.Select(row => new Draw(row.Name, row.Star)).ToArray());
                    if (filtered.Count == 0 && dialog.FilterIndex == 4)
                        throw new InvalidOperationException(Lang.T("当前筛选没有可导出的 JSON 记录。"));
                    snapshot = snapshot with { Pools = filtered };
                }
                RecordExport.Data(dialog.FileName, dialog.FilterIndex, snapshot,
                    RecordsPage.Visibility == Visibility.Visible ? visibleRows : null);
            }
            MessageBox.Show(this, Lang.T("导出完成。"), Lang.T("导出"));
        }
        catch (Exception error) { ShowFileError(error); }
    }

    private void ShowFileError(Exception error) => MessageBox.Show(this, error.Message, Lang.T("记录文件"), MessageBoxButton.OK, MessageBoxImage.Warning);
}