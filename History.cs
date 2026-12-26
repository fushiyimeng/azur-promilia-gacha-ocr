using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace GachaDesktop;

internal sealed record Draw(string Name, int? Star);
internal sealed record PityRule([property: JsonPropertyName("hard_pity")] int Limit,
    [property: JsonPropertyName("comprehensive_rate")] double Rate);
internal sealed record PoolRule(string Type, [property: JsonPropertyName("five_star")] PityRule Pity);
internal sealed record HistorySnapshot(DateTimeOffset CapturedAt, Dictionary<string, Draw[]> Pools, string? Uid = null);
internal sealed record CaptureResult(string[] Completed, string[] Empty, string[] Failed);
internal sealed record CollectionItem(string Name, int Count, ImageSource? Portrait, string? ArtPath)
{
    public string DisplayName => Lang.Item(Name);
    public string Initial => Portrait is null ? Name[..1] : "";
    public bool HasArt => ArtPath is not null;
}

internal sealed record ChartRow(string Label, string Initial, ImageSource? Portrait, double Portion, Brush Color);
internal sealed record PoolView(string Name, string Type, Draw[] Draws, int GoldCount, int CompletedPulls, double ExpectedGold, ChartRow[] Rows)
{
    public string DisplayName => Lang.T(Name);
    public string Summary => Lang.T("共 {0} 抽 · {1} 金 · 平均出金 {2}", Draws.Length, GoldCount, History.Average(CompletedPulls, GoldCount));
}

internal sealed record PoolScope(string Name, PoolView[] Pools)
{
    public string DisplayName => Lang.T(Name);
}
internal sealed record RecordRow(string Pool, int Index, string Name, int? Star)
{
    public string DisplayName => Lang.Item(Name);
    public string DisplayPool => Lang.T(Pool);
    public string Rating => Star is int value ? Lang.T("{0} 星", value) : Lang.T("未知");
}

internal sealed class History
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
    private static readonly Brush ShortRound = FrozenBrush(107, 195, 161);
    private static readonly Brush MidRound = FrozenBrush(236, 195, 96);
    private static readonly Brush LongRound = FrozenBrush(239, 138, 146);
    private readonly string bundled;
    private readonly string resources;
    private readonly string currentFile;
    private readonly string accountsDirectory;
    private readonly Dictionary<string, PoolRule> rules;
    private readonly Dictionary<string, string> portraits = new();
    private readonly Dictionary<string, ImageSource> loadedPortraits = new();

    public History(string appDirectory, string stateDirectory)
    {
        bundled = Path.Combine(appDirectory, "bundled");
        resources = Path.Combine(appDirectory, "resources");
        currentFile = Path.Combine(stateDirectory, "records.json");
        accountsDirectory = Path.Combine(stateDirectory, "accounts");
        rules = ReadJson<Dictionary<string, PoolRule>>(Path.Combine(bundled, "data", "卡池规则.json"));
        foreach (string group in new[] { "soul_icons", "avatars" })
        {
            string folder = Path.Combine(resources, group);
            if (!Directory.Exists(folder)) continue;
            foreach (string file in Directory.EnumerateFiles(folder, "*.png"))
            {
                string name = Path.GetFileNameWithoutExtension(file);
                int suffix = name.LastIndexOf('_');
                if (group == "soul_icons" && suffix >= 0) name = name[..suffix];
                portraits[name] = file;
            }
        }
    }

    public HistorySnapshot Load()
    {
        if (!File.Exists(currentFile))
            return new HistorySnapshot(default, new Dictionary<string, Draw[]>());
        return LoadSnapshot(currentFile);
    }

    private HistorySnapshot LoadSnapshot(string path)
    {
        var snapshot = ReadJson<HistorySnapshot>(path);
        foreach (var (pool, records) in snapshot.Pools)
        {
            if (!rules.ContainsKey(pool)) throw new InvalidDataException(Lang.T("无法识别卡池「{0}」。", pool));
            Validate(pool, records, requireRecords: false);
        }
        return snapshot;
    }

    public static bool ValidUid(string? uid) => uid is { Length: >= 1 and <= 32 } && uid.All(char.IsAsciiDigit);

    private string AccountFile(string uid) => ValidUid(uid) ? Path.Combine(accountsDirectory, uid, "records.json")
        : throw new InvalidDataException(Lang.T("UID 必须由 1–32 位数字组成。"));

    public string[] Accounts() => Directory.Exists(accountsDirectory)
        ? Directory.EnumerateDirectories(accountsDirectory).Select(Path.GetFileName).OfType<string>()
            .Where(uid => ValidUid(uid) && File.Exists(AccountFile(uid))).Order(StringComparer.Ordinal).ToArray()
        : [];

    public HistorySnapshot LoadAccount(string uid)
    {
        var snapshot = LoadSnapshot(AccountFile(uid));
        // 兼容旧版为未采集卡池写入的空数组。
        return snapshot with { Uid = uid, Pools = snapshot.Pools.Where(pool => pool.Value.Length > 0).ToDictionary() };
    }

    public HistorySnapshot SaveAccount(HistorySnapshot snapshot, string uid, IEnumerable<string> pools)
    {
        string path = AccountFile(uid);
        var combined = File.Exists(path) ? LoadAccount(uid).Pools : new Dictionary<string, Draw[]>();
        foreach (string pool in pools)
        {
            if (snapshot.Pools[pool] is { Length: > 0 } rows) combined[pool] = rows;
        }
        var saved = new HistorySnapshot(snapshot.CapturedAt, combined, uid);
        CaptureSettings.Write(path, saved);
        return saved;
    }

    public (HistorySnapshot Snapshot, CaptureResult Result) ReadCapture(string runDirectory, string[] selectedPools)
    {
        var result = ReadJson<CaptureResult>(Path.Combine(runDirectory, "capture-result.json"));
        string[] reported = [.. result.Completed, .. result.Empty, .. result.Failed];
        if (!reported.Order(StringComparer.Ordinal).SequenceEqual(selectedPools.Order(StringComparer.Ordinal)))
            throw new InvalidDataException(Lang.T("采集结果与已选卡池不一致。"));
        var updates = ReadPools(Path.Combine(runDirectory, "by_pool"), result.Completed, requireRecords: true);
        return (new HistorySnapshot(DateTimeOffset.Now, updates), result);
    }

    public (HistorySnapshot Snapshot, string[] IncludedPools) Import(IEnumerable<string> paths)
    {
        var imported = new Dictionary<string, Draw[]>(StringComparer.Ordinal);
        string? uid = null;
        DateTimeOffset capturedAt = default;
        void AddPool(string name, JsonElement element)
        {
            if (!rules.ContainsKey(name)) throw new InvalidDataException(Lang.T("无法识别卡池「{0}」。分池数组文件应以卡池名称命名。", name));
            var rows = element.Deserialize<Draw[]>(JsonOptions);
            Validate(name, rows, requireRecords: false);
            if (!imported.TryAdd(name, rows!) && !imported[name].SequenceEqual(rows!))
                throw new InvalidDataException(Lang.T("多个文件包含不同的「{0}」记录，请选择该卡池的一份记录。", name));
        }
        foreach (string file in paths)
        {
            using var document = JsonDocument.Parse(File.ReadAllText(file));
            JsonElement root = document.RootElement;
            if (root.ValueKind == JsonValueKind.Array) { AddPool(Path.GetFileNameWithoutExtension(file), root); continue; }
            if (root.ValueKind != JsonValueKind.Object) throw new InvalidDataException(Lang.T("{0} 的 JSON 格式无效。", Path.GetFileName(file)));
            if (root.TryGetProperty("uid", out var id) && id.ValueKind != JsonValueKind.Null)
            {
                string? candidate = id.ValueKind == JsonValueKind.String ? id.GetString() : id.GetRawText();
                if (candidate is not null && (candidate.Contains('*') || candidate.Contains('＊')))
                {
                    // 脱敏导出的 UID 不用于账号归属；导入后仍可预览和重新保存。
                }
                else
                {
                    if (!ValidUid(candidate) || (uid is not null && uid != candidate))
                        throw new InvalidDataException(Lang.T("导入文件的 UID 无效或属于不同账号。"));
                    uid = candidate;
                }
            }
            if (root.TryGetProperty("capturedAt", out var timestamp) && timestamp.ValueKind == JsonValueKind.String &&
                timestamp.TryGetDateTimeOffset(out var parsed) && parsed > capturedAt) capturedAt = parsed;
            if (root.TryGetProperty("pools", out var group))
            {
                foreach (var pool in group.EnumerateObject()) AddPool(pool.Name, pool.Value);
            }
            else if (root.TryGetProperty("pool", out var poolName) && root.TryGetProperty("records", out var records))
                AddPool(poolName.GetString() ?? "", records);
            else
                foreach (var pool in root.EnumerateObject().Where(pool => rules.ContainsKey(pool.Name))) AddPool(pool.Name, pool.Value);
        }
        if (imported.Count == 0) throw new InvalidDataException(Lang.T("所选 JSON 没有可分析的卡池记录。"));
        return (new HistorySnapshot(capturedAt, imported, uid), imported.Keys.ToArray());
    }

    public PoolView[] MakeViews(HistorySnapshot snapshot) => rules
        .Where(entry => snapshot.Pools.GetValueOrDefault(entry.Key) is { Length: > 0 })
        .Select(entry => MakePool(entry.Key, entry.Value, snapshot.Pools[entry.Key].Select(draw =>
        {
            string canonical = Lang.CanonicalKoreanName(draw.Name);
            return canonical == draw.Name ? draw : draw with { Name = canonical };
        }).ToArray())).ToArray();

    public CollectionItem[] Collection(IEnumerable<PoolView> pools) => pools.SelectMany(pool => pool.Draws)
        .Where(draw => draw.Star == 5).GroupBy(draw => draw.Name)
        .Select(group => new CollectionItem(group.Key, group.Count(), Portrait(group.Key), Artwork(group.Key)))
        .OrderByDescending(item => item.Count).ThenBy(item => item.Name, StringComparer.CurrentCulture)
        .ToArray();

    public static string Average(int completed, int count) => count == 0 ? "—" : $"{(double)completed / count:F1}";

    public static string Luck(int pulls, int gold, double expected)
    {
        if (pulls < 20 || expected <= 0) return Lang.T("记录不足");
        return (gold / expected) switch
        {
            >= 1.45 => Lang.T("欧皇降世"),
            >= 1.15 => Lang.T("鸿运当头"),
            >= 0.85 => Lang.T("好运在线"),
            >= 0.60 => Lang.T("差一点运气"),
            _ => Lang.T("厚积薄发")
        };
    }

    private Dictionary<string, Draw[]> ReadPools(string folder, IEnumerable<string> names, bool requireRecords) => names.ToDictionary(pool => pool, pool =>
    {
        var rows = ReadJson<Draw[]>(Path.Combine(folder, pool + ".json"));
        Validate(pool, rows, requireRecords);
        return rows;
    });

    private static void Validate(string pool, Draw[]? rows, bool requireRecords)
    {
        if (rows is null || (requireRecords && rows.Length == 0) || rows.Any(draw =>
            draw is null || string.IsNullOrWhiteSpace(draw.Name) || draw.Star is not (null or 3 or 4 or 5)))
            throw new InvalidDataException(Lang.T("{0}的采集记录为空或格式无效。", pool));
    }

    private static T ReadJson<T>(string path) => JsonSerializer.Deserialize<T>(File.ReadAllText(path), JsonOptions)
        ?? throw new InvalidDataException(Lang.T("无法读取 {0}。", Path.GetFileName(path)));

    private PoolView MakePool(string name, PoolRule rule, Draw[] draws)
    {
        var rounds = new List<(string Name, int Count)>();
        var current = 0;
        foreach (Draw draw in draws.Reverse())
        {
            current++;
            if (draw.Star != 5) continue;
            rounds.Add((draw.Name, current));
            current = 0;
        }
        int scale = Math.Max(rule.Pity.Limit, current);
        foreach (var round in rounds) scale = Math.Max(scale, round.Count);
        var rows = new List<ChartRow>();
        if (draws.Length > 0)
        {
            rows.Add(MakeRow(null, current, scale));
            for (int i = rounds.Count - 1; i >= 0; i--)
                rows.Add(MakeRow(rounds[i].Name, rounds[i].Count, scale));
        }
        return new PoolView(name, rule.Type, draws, rounds.Count, rounds.Sum(round => round.Count), draws.Length * rule.Pity.Rate, rows.ToArray());
    }

    private ChartRow MakeRow(string? name, int pulls, int scale)
    {
        ImageSource? portrait = name is null ? null : Portrait(name);
        string label = name is null ? Lang.T("已垫 {0} 抽", pulls) : Lang.T("{0} · {1} 抽", Lang.Item(name), pulls);
        Brush color = pulls <= 30 ? ShortRound : pulls <= 60 ? MidRound : LongRound;
        return new ChartRow(label, portrait is null ? name?[..1] ?? "?" : "", portrait, (double)pulls / scale, color);
    }

    private ImageSource? Portrait(string name)
    {
        if (loadedPortraits.TryGetValue(name, out var existing)) return existing;
        if (!portraits.TryGetValue(name, out var path)) return null;
        var image = new BitmapImage(new Uri(path));
        image.Freeze();
        loadedPortraits.Add(name, image);
        return image;
    }

    private string? Artwork(string name)
    {
        if (name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0) return null;
        string stem = Path.Combine(resources, "art", name);
        return new[] { stem + ".jpg", stem + ".png" }.FirstOrDefault(File.Exists);
    }

    private static Brush FrozenBrush(byte red, byte green, byte blue)
    {
        var brush = new SolidColorBrush(Color.FromRgb(red, green, blue));
        brush.Freeze();
        return brush;
    }
}