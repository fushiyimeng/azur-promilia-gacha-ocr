using System.IO;
using System.Text.RegularExpressions;

namespace GachaDesktop;

internal sealed record PrivacySettings(bool ShowFullUid);

/// <summary>UID 脱敏与导出脱敏。默认不显示完整 UID；导出始终脱敏。</summary>
internal static class UidPrivacy
{
    private static readonly string FileName = Path.Combine(AppContext.BaseDirectory, "local-state", "privacy.json");
    private static readonly Regex UidText = new(@"(?i)(\bUID\s*[:：=]?\s*)(\d{4,32})", RegexOptions.Compiled);

    internal static bool ShowFullUid { get; private set; }

    internal static void Initialize()
    {
        try
        {
            if (File.Exists(FileName))
                ShowFullUid = CaptureSettings.Read<PrivacySettings>(FileName).ShowFullUid;
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or System.Text.Json.JsonException)
        {
        }
    }

    internal static void Save(bool showFullUid)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(FileName)!);
        CaptureSettings.Write(FileName, new PrivacySettings(showFullUid));
        ShowFullUid = showFullUid;
    }

    /// <summary>只保留前 3 位和后 2 位，中间用 * 代替。</summary>
    internal static string Mask(string? uid)
    {
        if (string.IsNullOrEmpty(uid)) return uid ?? "";
        if (uid.Length <= 5) return new string('*', uid.Length);
        return uid[..3] + new string('*', uid.Length - 5) + uid[^2..];
    }

    internal static string Display(string? uid) => ShowFullUid ? uid ?? "" : Mask(uid);

    /// <summary>Windows 文件名不允许 *，导出文件名用全角星号。</summary>
    internal static string MaskForFile(string? uid) => Mask(uid).Replace('*', '＊');

    /// <summary>日志等自由文本里的 UID 脱敏（设置显示完整 UID 时仍保持原文）。</summary>
    internal static string MaskText(string text, string? knownUid = null)
    {
        if (ShowFullUid || string.IsNullOrEmpty(text)) return text;
        return SanitizeForExport(text, knownUid);
    }

    /// <summary>导出内容始终脱敏，不受「显示完整 UID」设置影响。</summary>
    internal static string SanitizeForExport(string text, string? knownUid = null)
    {
        if (string.IsNullOrEmpty(text)) return text;
        if (!string.IsNullOrEmpty(knownUid) && knownUid.Length >= 4)
            text = text.Replace(knownUid, Mask(knownUid));
        return UidText.Replace(text, match => match.Groups[1].Value + Mask(match.Groups[2].Value));
    }
}
