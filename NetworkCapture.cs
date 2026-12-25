using System.Diagnostics;
using System.IO;
using System.Text;

namespace GachaDesktop;

internal sealed class NetworkCapture : IDisposable
{
    private readonly string collector;
    private readonly string stateDirectory;
    private readonly Action<string> output;
    private Process? process;
    private PythonCommand? python;

    public NetworkCapture(string stateDirectory, string collector, Action<string> output)
    {
        this.stateDirectory = stateDirectory;
        this.collector = collector;
        this.output = output;
        NetDir = Path.Combine(stateDirectory, "net");
    }

    public string NetDir { get; }
    public bool IsRunning => process is { HasExited: false };

    public static int[] GameProcessIds()
    {
        var ids = new List<int>();
        foreach (Process p in Process.GetProcesses())
        {
            try
            {
                if (p.ProcessName.Contains("AzurPromilia", StringComparison.OrdinalIgnoreCase)
                    || (p.MainModule?.FileName is { } file && file.Contains("AzurPromilia", StringComparison.OrdinalIgnoreCase)))
                    ids.Add(p.Id);
            }
            catch (Exception) { }
        }
        return ids.ToArray();
    }

    public static bool IsGameRunning() => GameProcessIds().Length > 0;

    public void ResetState()
    {
        Directory.CreateDirectory(NetDir);
        foreach (string name in new[] { "local_mitm.log", "local_mitm_plain.jsonl", "local_mitm_state.json", "history_ntf.jsonl", "local_mitm.stop", "local_mitm.pid", "net_snapshot.json" })
        {
            try { File.Delete(Path.Combine(NetDir, name)); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    public async Task EnsureStartedAsync(string? selectedPython, CancellationToken cancellation = default)
    {
        if (IsRunning) return;
        Directory.CreateDirectory(NetDir);
        python ??= await CaptureProcess.FindNetworkPython(selectedPython, collector, cancellation);
        CleanupStale();
        var start = CaptureProcess.StartInfo(python, collector,
            new[] { "-B", "-u", Path.Combine(collector, "gate_mitm_local.py") });
        start.Environment["GACHA_NET_DIR"] = NetDir;
        var p = new Process { StartInfo = start, EnableRaisingEvents = true };
        p.OutputDataReceived += (_, e) => { if (e.Data is not null) output("[net] " + e.Data); };
        p.ErrorDataReceived += (_, e) => { if (e.Data is not null) output("[net] " + e.Data); };
        p.Start();
        p.BeginOutputReadLine();
        p.BeginErrorReadLine();
        process = p;
    }

    private void CleanupStale()
    {
        try
        {
            string pidFile = Path.Combine(NetDir, "local_mitm.pid");
            if (File.Exists(pidFile) && int.TryParse(File.ReadAllText(pidFile).Trim(), out int pid))
            {
                try { using var old = Process.GetProcessById(pid); if (!old.HasExited) old.Kill(true); }
                catch (ArgumentException) { }
                catch (InvalidOperationException) { }
            }
            string stop = Path.Combine(NetDir, "local_mitm.stop");
            if (File.Exists(stop)) File.Delete(stop);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    public async Task<string> ImportAsync(CancellationToken cancellation = default, bool quiet = false)
    {
        if (python is null) throw new InvalidOperationException("network capture is not running");
        string snapshotPath = Path.Combine(NetDir, "net_snapshot.json");
        var start = CaptureProcess.StartInfo(python, collector,
            new[] { "-B", "-u", Path.Combine(collector, "net_import.py"), NetDir, "--out", snapshotPath });
        using var p = new Process { StartInfo = start };
        if (!quiet)
        {
            p.OutputDataReceived += (_, e) => { if (e.Data is not null) output(e.Data); };
            p.ErrorDataReceived += (_, e) => { if (e.Data is not null) output(e.Data); };
        }
        p.Start();
        p.BeginOutputReadLine();
        p.BeginErrorReadLine();
        await p.WaitForExitAsync(cancellation);
        if (p.ExitCode != 0 || !File.Exists(snapshotPath))
            throw new InvalidOperationException("no network history data");
        return snapshotPath;
    }

    public void Stop()
    {
        try
        {
            Directory.CreateDirectory(NetDir);
            File.WriteAllText(Path.Combine(NetDir, "local_mitm.stop"), "");
            if (process is { } p && !p.HasExited && !p.WaitForExit(1500)) CaptureProcess.Stop(p);
        }
        catch (Exception) { }
        process?.Dispose();
        process = null;
    }

    public void Dispose() => Stop();
}