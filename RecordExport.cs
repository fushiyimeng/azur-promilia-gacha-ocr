using System.Buffers.Binary;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Text;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Xml;

namespace GachaDesktop;

internal static class RecordExport
{
    private static string[] Headers => ["UID", Lang.T("卡池"), Lang.T("记录序号"), Lang.T("名称"), Lang.T("星级")];
    private const string SpreadsheetNs = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";

    public static void Data(string path, int format, HistorySnapshot snapshot, RecordRow[]? visibleRows)
    {
        snapshot = snapshot with { Uid = snapshot.Uid is null ? null : UidPrivacy.Mask(snapshot.Uid) };
        if (format == 4) { CaptureSettings.Write(path, snapshot); return; }
        var rows = visibleRows ?? snapshot.Pools.SelectMany(pool => pool.Value.Select((draw, index) =>
            new RecordRow(pool.Key, index + 1, draw.Name, draw.Star))).ToArray();
        if (format == 1) { WriteAtomic(path, output => Excel(output, snapshot.Uid, rows)); return; }
        WriteAtomic(path, output =>
        {
            using var writer = new StreamWriter(output, new UTF8Encoding(true), leaveOpen: true);
            string Join(IEnumerable<string> cells) => format == 2
                ? string.Join(',', cells.Select(CsvCell))
                : string.Join('\t', cells.Select(text => text.Replace('\t', ' ').Replace('\r', ' ').Replace('\n', ' ')));
            writer.WriteLine(Join(Headers));
            foreach (var row in rows) writer.WriteLine(Join(Values(snapshot.Uid, row)));
        });
    }

    private static string[] Values(string? uid, RecordRow row) =>
        [uid ?? "", row.DisplayPool, row.Index.ToString(CultureInfo.InvariantCulture), row.DisplayName, row.Star?.ToString(CultureInfo.InvariantCulture) ?? ""];

    private static string CsvCell(string text)
    {
        // A CSV may be opened in Excel. Keep imported text from becoming a formula.
        if (text.TrimStart().FirstOrDefault() is '=' or '+' or '-' or '@') text = "'" + text;
        return "\"" + text.Replace("\"", "\"\"") + "\"";
    }

    private static void Excel(Stream output, string? uid, RecordRow[] rows)
    {
        using var zip = new ZipArchive(output, ZipArchiveMode.Create, leaveOpen: true);
        const string relationships = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
        const string package = "http://schemas.openxmlformats.org/package/2006/relationships";
        WritePart(zip, "[Content_Types].xml", $"""
            <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
              <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
              <Default Extension="xml" ContentType="application/xml"/>
              <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
              <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
            </Types>
            """);
        WritePart(zip, "_rels/.rels", $"<Relationships xmlns='{package}'><Relationship Id='rId1' Type='{relationships}/officeDocument' Target='xl/workbook.xml'/></Relationships>");
        WritePart(zip, "xl/workbook.xml", $"<workbook xmlns='{SpreadsheetNs}' xmlns:r='{relationships}'><sheets><sheet name='{Lang.T("抽卡记录")}'  sheetId='1' r:id='rId1'/></sheets></workbook>");
        WritePart(zip, "xl/_rels/workbook.xml.rels", $"<Relationships xmlns='{package}'><Relationship Id='rId1' Type='{relationships}/worksheet' Target='worksheets/sheet1.xml'/></Relationships>");
        using var sheet = zip.CreateEntry("xl/worksheets/sheet1.xml").Open();
        using var xml = XmlWriter.Create(sheet, new XmlWriterSettings { Encoding = new UTF8Encoding(false) });
        xml.WriteStartElement("worksheet", SpreadsheetNs);
        xml.WriteStartElement("sheetData", SpreadsheetNs);
        WriteRow(xml, Headers, header: true);
        foreach (var row in rows) WriteRow(xml, Values(uid, row), header: false);
        xml.WriteEndElement();
        xml.WriteEndElement();
    }

    private static void WritePart(ZipArchive zip, string name, string text)
    {
        using var writer = new StreamWriter(zip.CreateEntry(name).Open(), new UTF8Encoding(false));
        writer.Write(text);
    }

    private static void WriteRow(XmlWriter xml, string[] values, bool header)
    {
        xml.WriteStartElement("row", SpreadsheetNs);
        for (int column = 0; column < values.Length; column++)
        {
            xml.WriteStartElement("c", SpreadsheetNs);
            if (!header && column is 2 or 4 && values[column].Length > 0)
                xml.WriteElementString("v", SpreadsheetNs, values[column]);
            else
            {
                xml.WriteAttributeString("t", "inlineStr");
                xml.WriteStartElement("is", SpreadsheetNs);
                xml.WriteStartElement("t", SpreadsheetNs);
                xml.WriteAttributeString("xml", "space", "http://www.w3.org/XML/1998/namespace", "preserve");
                xml.WriteString(values[column]);
                xml.WriteEndElement();
                xml.WriteEndElement();
            }
            xml.WriteEndElement();
        }
        xml.WriteEndElement();
    }

    public static void OverviewPng(string path, FrameworkElement page)
    {
        page.UpdateLayout();
        var size = page.RenderSize;
        Vector offset = VisualTreeHelper.GetOffset(page);
        var brush = new VisualBrush(page) { ViewboxUnits = BrushMappingMode.Absolute,
            Viewbox = new Rect(new Point(offset.X, offset.Y), size), Stretch = Stretch.Fill };
        SavePng(path, size.Width + 32, size.Height + 32, (drawing, _) => drawing.DrawRectangle(brush, null, new Rect(new Point(16, 16), size)));
    }

    public static void RecordsPng(string path, RecordRow[] rows, string scope, string? uid, string search, string star)
    {
        uid = uid is null ? null : UidPrivacy.Mask(uid);
        const int width = 860, top = 118, rowHeight = 28;
        SavePng(path, width, top + (double)rows.Length * rowHeight + 16, (drawing, band) =>
        {
            Text(drawing, Lang.T("抽卡记录"), 18, 18, 23, 800);
        Text(drawing, $"{scope} · {(uid is null ? "" : $"UID {uid} · ")}{Lang.T("{0} 条记录", rows.Length)} · {Lang.T("星级")} {star}{(search.Length == 0 ? "" : $" · {Lang.T("名称")} {search}")}", 18, 56, 13, 820);
            drawing.DrawRectangle(Brushes.AliceBlue, null, new Rect(16, 84, 828, 34));
            Text(drawing, Lang.T("卡池"), 24, 91, 13, 150);
            Text(drawing, Lang.T("记录序号"), 180, 91, 13, 120);
            Text(drawing, Lang.T("名称"), 300, 91, 13, 420);
            Text(drawing, Lang.T("星级"), 746, 91, 13, 88);
            for (int i = Math.Max(0, (int)Math.Floor((band.Top - top) / rowHeight));
                i < rows.Length && top + i * rowHeight < band.Bottom; i++)
            {
                double y = top + i * rowHeight;
                var row = rows[i];
                if (i % 2 == 1) drawing.DrawRectangle(Brushes.WhiteSmoke, null, new Rect(16, y, 828, rowHeight));
                Text(drawing, row.DisplayPool, 24, y + 5, 13, 150);
                Text(drawing, row.Index.ToString(CultureInfo.InvariantCulture), 180, y + 5, 13, 115);
                Text(drawing, row.DisplayName, 300, y + 5, 13, 420);
                Text(drawing, row.Rating, 746, y + 5, 13, 88);
            }
        });
    }

    public static void TextPagePng(string path, string heading, string status, string log)
    {
        var body = FormatText(log, 13, 822, wrap: true);
        SavePng(path, 860, 105 + Math.Max(1, body.Height), (drawing, _) =>
        {
            Text(drawing, heading, 18, 16, 23, 820);
            Text(drawing, status, 18, 54, 13, 820);
            drawing.DrawText(body, new Point(18, 85));
        });
    }

    private static FormattedText FormatText(string value, double size, double width, bool wrap = false)
    {
        var text = new FormattedText(value, CultureInfo.CurrentCulture, FlowDirection.LeftToRight,
            new Typeface("Microsoft YaHei UI"), size, Brushes.Black, 3) { MaxTextWidth = width };
        if (!wrap) { text.MaxLineCount = 1; text.Trimming = TextTrimming.CharacterEllipsis; }
        return text;
    }

    private static void Text(DrawingContext drawing, string value, double x, double y, double size, double width) =>
        drawing.DrawText(FormatText(value, size, width), new Point(x, y));

    private static void SavePng(string path, double width, double height, Action<DrawingContext, Rect> render)
    {
        const int scale = 3, bandPixels = 384;
        int pixelsWide = checked((int)Math.Ceiling(width * scale));
        int pixelsHigh = checked((int)Math.Ceiling(height * scale));
        if (pixelsWide <= 0 || pixelsHigh <= 0) throw new InvalidOperationException(Lang.T("页面没有可导出的内容。"));
        WriteAtomic(path, output =>
        {
            using var png = new ScanlinePng(output, pixelsWide, pixelsHigh, scale * 96);
            var bitmap = new RenderTargetBitmap(pixelsWide, bandPixels, scale * 96, scale * 96, PixelFormats.Pbgra32);
            int stride = checked(pixelsWide * 4);
            var pixels = new byte[checked(stride * bandPixels)];
            for (int y = 0; y < pixelsHigh; y += bandPixels)
            {
                var band = new Rect(0, (double)y / scale, (double)pixelsWide / scale, (double)bandPixels / scale);
                var visual = new DrawingVisual();
                using (var drawing = visual.RenderOpen())
                {
                    drawing.PushTransform(new TranslateTransform(0, -band.Y));
                    drawing.DrawRectangle(Brushes.White, null, band);
                    render(drawing, band);
                    drawing.Pop();
                }
                bitmap.Render(visual);
                bitmap.CopyPixels(pixels, stride, 0);
                for (int row = 0; row < Math.Min(bandPixels, pixelsHigh - y); row++) png.WriteRow(pixels.AsSpan(row * stride, stride));
            }
        });
    }

    private static void WriteAtomic(string path, Action<Stream> write)
    {
        string staging = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var file = File.Create(staging)) write(file);
            File.Move(staging, path, overwrite: true);
        }
        finally { File.Delete(staging); }
    }

    // One PNG zlib stream spread across consecutive IDAT chunks. Band rendering keeps memory bounded.
    private sealed class ScanlinePng : IDisposable
    {
        private static readonly uint[] CrcTable = Enumerable.Range(0, 256).Select(n =>
        {
            uint crc = (uint)n;
            for (int bit = 0; bit < 8; bit++) crc = (crc >> 1) ^ ((crc & 1) == 0 ? 0 : 0xedb88320u);
            return crc;
        }).ToArray();
        private readonly Stream output;
        private readonly ZLibStream compressor;
        private readonly byte[] row;

        public ScanlinePng(Stream output, int width, int height, int dpi)
        {
            this.output = output;
            row = new byte[checked(1 + width * 3)];
            output.Write([137, 80, 78, 71, 13, 10, 26, 10]);
            var header = new byte[13];
            BinaryPrimitives.WriteInt32BigEndian(header, width);
            BinaryPrimitives.WriteInt32BigEndian(header.AsSpan(4), height);
            header[8] = 8;
            header[9] = 2;
            Chunk(output, "IHDR"u8, header);
            var resolution = new byte[9];
            BinaryPrimitives.WriteInt32BigEndian(resolution, (int)Math.Round(dpi / .0254));
            resolution.AsSpan(0, 4).CopyTo(resolution.AsSpan(4));
            resolution[8] = 1;
            Chunk(output, "pHYs"u8, resolution);
            compressor = new ZLibStream(new IdatStream(output), CompressionLevel.Fastest);
        }

        public void WriteRow(ReadOnlySpan<byte> pixels)
        {
            for (int source = 0, dest = 1; source < pixels.Length; source += 4, dest += 3)
            {
                row[dest] = pixels[source + 2];
                row[dest + 1] = pixels[source + 1];
                row[dest + 2] = pixels[source];
            }
            compressor.Write(row);
        }

        public void Dispose()
        {
            compressor.Dispose();
            Chunk(output, "IEND"u8, []);
        }

        private static void Chunk(Stream output, ReadOnlySpan<byte> kind, ReadOnlySpan<byte> bytes)
        {
            Span<byte> number = stackalloc byte[4];
            BinaryPrimitives.WriteInt32BigEndian(number, bytes.Length);
            output.Write(number);
            output.Write(kind);
            output.Write(bytes);
            uint crc = uint.MaxValue;
            foreach (byte value in kind) crc = CrcTable[(crc ^ value) & 255] ^ (crc >> 8);
            foreach (byte value in bytes) crc = CrcTable[(crc ^ value) & 255] ^ (crc >> 8);
            BinaryPrimitives.WriteUInt32BigEndian(number, ~crc);
            output.Write(number);
        }

        private sealed class IdatStream(Stream target) : Stream
        {
            public override bool CanRead => false;
            public override bool CanSeek => false;
            public override bool CanWrite => true;
            public override long Length => throw new NotSupportedException();
            public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
            public override void Flush() => target.Flush();
            public override int Read(byte[] buffer, int offset, int count) => throw new NotSupportedException();
            public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
            public override void SetLength(long value) => throw new NotSupportedException();
            public override void Write(byte[] buffer, int offset, int count) => Write(buffer.AsSpan(offset, count));
            public override void Write(ReadOnlySpan<byte> buffer) { if (!buffer.IsEmpty) Chunk(target, "IDAT"u8, buffer); }
        }
    }
}