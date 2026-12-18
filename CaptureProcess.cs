using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text;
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
        throw new InvalidOperationException("找不到兼容的 Python。请点「选择 Python」，指定已安装 mss、NumPy、OpenCV、PaddlePaddle 和 PaddleOCR 的环境。");
    }

    public static Task<int> Collect(PythonCommand python, string collector, string runDirectory, Action<string> output, CancellationToken cancellation)
        => Run(python, collector, new[] { "-B", "-u", Path.Combine(collector, "collect.py"), runDirectory }, output, cancellation);

    private const string DependencyProbe = "import importlib.util as u, sys; sys.exit(not all(u.find_spec(m) for m in ('mss','numpy','cv2','paddle','paddleocr')))";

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
        var start = new ProcessStartInfo(python.Executable)
        {
            WorkingDirectory = workingDirectory, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
        };
        start.Environment["PYTHONIOENCODING"] = "utf-8";
        start.Environment["NO_COLOR"] = "1";
        if (python.Selector is not null) start.ArgumentList.Add(python.Selector);
        foreach (string value in arguments) start.ArgumentList.Add(value);
        using var process = new Process { StartInfo = start };
        process.Start();
        using var stop = cancellation.Register(() =>
        {
            try
            {
                if (!process.HasExited) process.Kill(entireProcessTree: true);
            }
            catch (InvalidOperationException) { }
            catch (Win32Exception) { }
        });
        Task stdout = ReadLines(process.StandardOutput, output);
        Task stderr = ReadLines(process.StandardError, output);
        await Task.WhenAll(process.WaitForExitAsync(), stdout, stderr);
        cancellation.ThrowIfCancellationRequested();
        return process.ExitCode;
    }

    private static async Task ReadLines(StreamReader reader, Action<string>? output)
    {
        while (await reader.ReadLineAsync().ConfigureAwait(false) is { } line)
            output?.Invoke(line);
    }
}
