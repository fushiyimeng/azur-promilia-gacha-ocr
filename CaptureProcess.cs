using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using Microsoft.Win32;

namespace GachaDesktop;

internal sealed record PythonCommand(string Executable, string? Selector = null);

internal static class CaptureProcess
{
    public static async Task<PythonCommand> FindPython(string? selected, string collector, CancellationToken cancellation)
    {
        foreach (PythonCommand candidate in Candidates(selected).Distinct())
        {
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
            timeout.CancelAfter(TimeSpan.FromSeconds(12));
            try
            {
                int code = await Run(candidate, collector, new[] { "-B", "-c", DependencyProbe }, null, timeout.Token);
                if (code == 0) return candidate;
            }
            catch (Win32Exception) when (selected is null) { }
            catch (OperationCanceledException) when (!cancellation.IsCancellationRequested) { }
        }
        throw new InvalidOperationException(Lang.T("找不到兼容的 Python。请点「选择 Python」，指定已安装 mss、NumPy、OpenCV、PaddlePaddle 和 PaddleOCR 的环境。"));
    }

    public static Task<int> Collect(PythonCommand python, string collector, string runDirectory, Action<string> output, CancellationToken cancellation)
        => Run(python, collector, new[] { "-B", "-u", Path.Combine(collector, "collect.py"), runDirectory }, output, cancellation);

    private const string DependencyProbe = "import importlib.util as u, sys; sys.exit(not all(u.find_spec(m) for m in ('mss','numpy','cv2','paddle','paddleocr')))";

    public static async Task<PythonCommand> FindNetworkPython(string? selected, string collector, CancellationToken cancellation)
    {
        var candidates = new List<PythonCommand>();
        if (!string.IsNullOrWhiteSpace(selected)) candidates.Add(new PythonCommand(selected));
        candidates.AddRange(Candidates(null));
        foreach (PythonCommand candidate in candidates.Distinct())
        {
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
            timeout.CancelAfter(TimeSpan.FromSeconds(12));
            try
            {
                int code = await Run(candidate, collector, new[] { "-B", "-c", NetworkDependencyProbe }, null, timeout.Token);
                if (code == 0) return candidate;
            }
            catch (Win32Exception) { }
            catch (OperationCanceledException) when (!cancellation.IsCancellationRequested) { }
        }
        throw new InvalidOperationException(Lang.T("找不到装有网络获取依赖的 Python（pydivert、cryptography、lz4、protobuf）。"));
    }

    private const string NetworkDependencyProbe = "import importlib.util as u, sys; sys.exit(not all(u.find_spec(m) for m in ('pydivert','cryptography','lz4','google.protobuf')))";

    private static IEnumerable<PythonCommand> Candidates(string? selected)
    {
        if (!string.IsNullOrWhiteSpace(selected))
        {
            yield return new PythonCommand(selected);
            yield break;
        }
        string portable = Path.Combine(AppContext.BaseDirectory, "runtime", "python", "python.exe");
        if (File.Exists(portable)) yield return new PythonCommand(portable);
        foreach (RegistryKey hive in new[] { Registry.CurrentUser, Registry.LocalMachine })
        {
            using RegistryKey? core = hive.OpenSubKey(@"SOFTWARE\Python\PythonCore");
            if (core is null) continue;
            foreach (string version in core.GetSubKeyNames().Reverse())
            {
                using RegistryKey? install = core.OpenSubKey(version + @"\InstallPath");
                if (install?.GetValue("ExecutablePath") is string path && File.Exists(path))
                    yield return new PythonCommand(path);
            }
        }
        yield return new PythonCommand("python.exe");
        yield return new PythonCommand("py.exe", "-3");
    }

    private static async Task<int> Run(PythonCommand python, string workingDirectory, IEnumerable<string> arguments,
        Action<string>? output, CancellationToken cancellation)
    {
        cancellation.ThrowIfCancellationRequested();
        using var process = new Process { StartInfo = StartInfo(python, workingDirectory, arguments) };
        process.Start();
        using var stop = cancellation.Register(() => Stop(process));
        Task stdout = ReadLines(process.StandardOutput, output);
        Task stderr = ReadLines(process.StandardError, output);
        await Task.WhenAll(process.WaitForExitAsync(), stdout, stderr);
        cancellation.ThrowIfCancellationRequested();
        return process.ExitCode;
    }

    internal static ProcessStartInfo StartInfo(PythonCommand python, string workingDirectory, IEnumerable<string> arguments)
    {
        var start = new ProcessStartInfo(python.Executable)
        {
            WorkingDirectory = workingDirectory, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
        };
        start.Environment["PYTHONIOENCODING"] = "utf-8";
        start.Environment["NO_COLOR"] = "1";
        start.Environment["AZUR_GAME_LANGUAGE"] = Lang.Game;
        if (python.Selector is not null) start.ArgumentList.Add(python.Selector);
        foreach (string value in arguments) start.ArgumentList.Add(value);
        return start;
    }

    internal static void Stop(Process process)
    {
        try
        {
            if (!process.HasExited) process.Kill(entireProcessTree: true);
        }
        catch (InvalidOperationException) { }
        catch (Win32Exception) { }
    }

    private static async Task ReadLines(StreamReader reader, Action<string>? output)
    {
        while (await reader.ReadLineAsync().ConfigureAwait(false) is { } line)
            output?.Invoke(line);
    }
}

internal sealed class OcrCaptureSession : IDisposable
{
    private const string Finished = "AZUR_CAPTURE_FINISHED ";
    private readonly Process process;

    public OcrCaptureSession(PythonCommand python, string collector, string firstRunDirectory, Action<string> output)
    {
        Python = python;
        var start = CaptureProcess.StartInfo(python, collector,
            ["-B", "-u", Path.Combine(collector, "collect.py"), firstRunDirectory, "--keep-ocr"]);
        start.RedirectStandardInput = true;
        start.StandardInputEncoding = new UTF8Encoding(false);
        process = new Process { StartInfo = start };
        process.ErrorDataReceived += (_, e) => { if (e.Data is not null) output(e.Data); };
        try
        {
            process.Start();
            process.BeginErrorReadLine();
        }
        catch
        {
            Dispose();
            throw;
        }
    }

    public PythonCommand Python { get; }
    public bool IsRunning => !process.HasExited;

    public async Task<int> Collect(string runDirectory, Action<string> output, CancellationToken cancellation)
    {
        cancellation.ThrowIfCancellationRequested();
        using var stop = cancellation.Register(() =>
        {
            try { File.WriteAllBytes(Path.Combine(runDirectory, "cancel.request"), []); }
            catch (IOException) { Stop(); }
            catch (UnauthorizedAccessException) { Stop(); }
        });
        try
        {
            await process.StandardInput.WriteLineAsync(JsonSerializer.Serialize(runDirectory)).ConfigureAwait(false);
            await process.StandardInput.FlushAsync().ConfigureAwait(false);
            while (await process.StandardOutput.ReadLineAsync().ConfigureAwait(false) is { } line)
            {
                if (line.StartsWith(Finished, StringComparison.Ordinal) && int.TryParse(line.AsSpan(Finished.Length), out int code))
                {
                    cancellation.ThrowIfCancellationRequested();
                    return code;
                }
                output(line);
            }
        }
        catch (IOException) when (cancellation.IsCancellationRequested) { cancellation.ThrowIfCancellationRequested(); }
        cancellation.ThrowIfCancellationRequested();
        throw new IOException(Lang.T("常驻 OCR 进程已退出，下次采集时会重新加载。"));
    }

    public void Stop() => CaptureProcess.Stop(process);

    public void Dispose()
    {
        Stop();
        process.Dispose();
    }
}