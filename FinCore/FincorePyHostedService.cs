using System;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using BusinessLogic.Services.FincorePy;
using log4net;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Hosting;

namespace FinCore;

/// <summary>
/// Runs the fincorepy sidecar (price prediction models) next to FinCore: launches
/// <c>venv python -m uvicorn app.main:create_app --factory</c> from <see cref="FincorePySettings.Dir"/>,
/// waits for <c>/api/v1/health</c> and restarts it when it dies. An instance that is already healthy
/// (started by hand or by docker-compose) is used as is. The venv is created by
/// <c>fincorepy/setup.sh</c> / <c>setup.bat</c>. Slim port of FinCore's <c>FincorePyHostedService</c>.
/// </summary>
public sealed class FincorePyHostedService : IHostedService, IDisposable
{
    private static readonly ILog log = LogManager.GetLogger(typeof(FincorePyHostedService));
    private static readonly TimeSpan StartupTimeout = TimeSpan.FromSeconds(90);
    private static readonly TimeSpan MonitorInterval = TimeSpan.FromSeconds(30);
    private static readonly TimeSpan MaxRestartBackoff = TimeSpan.FromMinutes(5);

    private readonly FincorePySettings _settings;
    private readonly HttpClient _http = new() { Timeout = TimeSpan.FromSeconds(5) };
    private readonly object _processLock = new();
    private CancellationTokenSource _cts;
    private Task _monitor;
    private Process _process;
    private string _workDir;

    public FincorePyHostedService(IConfiguration configuration)
    {
        _settings = FincorePySettings.FromConfiguration(configuration);
    }

    public Task StartAsync(CancellationToken cancellationToken)
    {
        if (!_settings.AutoStart || !_settings.IsLocal)
        {
            log.Info($"[FincorePy] Auto-start off; using the sidecar at {_settings.BaseUrl}.");
            return Task.CompletedTask;
        }

        var exeDir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location) ?? AppContext.BaseDirectory;
        _workDir = _settings.ResolveDir(exeDir);
        _cts = new CancellationTokenSource();
        _monitor = Task.Run(() => MonitorLoop(_cts.Token));
        return Task.CompletedTask;
    }

    public async Task StopAsync(CancellationToken cancellationToken)
    {
        if (_cts == null)
            return;
        _cts.Cancel();
        try
        {
            if (_monitor != null)
                await _monitor.WaitAsync(TimeSpan.FromSeconds(5), cancellationToken);
        }
        catch (Exception)
        {
            // Shutting down: the monitor ends on cancellation, a timeout here is harmless.
        }
        KillProcess();
    }

    private async Task MonitorLoop(CancellationToken ct)
    {
        var restarts = 0;
        while (!ct.IsCancellationRequested)
        {
            if (!await IsHealthy(ct))
            {
                if (!IsProcessAlive())
                {
                    if (!Launch())
                        return; // no venv: nothing to retry until the user creates it and restarts FinCore
                    if (await WaitHealthy(ct))
                    {
                        log.Info($"[FincorePy] Sidecar is healthy at {_settings.BaseUrl}.");
                        restarts = 0;
                    }
                    else
                    {
                        restarts++;
                        log.Warn($"[FincorePy] Sidecar did not become healthy within {StartupTimeout.TotalSeconds:N0} s " +
                                 $"(attempt {restarts}).");
                        KillProcess();
                        var backoff = TimeSpan.FromSeconds(Math.Min(MaxRestartBackoff.TotalSeconds,
                            MonitorInterval.TotalSeconds * Math.Pow(2, restarts - 1)));
                        await Delay(backoff, ct);
                        continue;
                    }
                }
            }
            else if (_process == null && restarts == 0)
            {
                log.Info($"[FincorePy] Sidecar already running at {_settings.BaseUrl}; not starting another.");
                restarts = -1; // log once
            }

            await Delay(MonitorInterval, ct);
        }
    }

    private bool Launch()
    {
        var python = VenvPython();
        if (python == null)
        {
            log.Warn($"[FincorePy] No venv in {_workDir}. Run fincorepy/setup.sh (setup.bat on Windows), " +
                     "optionally with --ml, then restart FinCore. The Forecast page stays unavailable until then.");
            return false;
        }

        var psi = new ProcessStartInfo
        {
            FileName = python,
            Arguments = $"-m uvicorn app.main:create_app --factory --host 127.0.0.1 --port {_settings.Port} --no-access-log",
            WorkingDirectory = _workDir,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true
        };
        psi.Environment["FINCOREPY_API_KEY"] = _settings.ApiKey;
        psi.Environment["PYTHONUNBUFFERED"] = "1";
        psi.Environment["VIRTUAL_ENV"] = Path.Combine(_workDir, "venv");

        lock (_processLock)
        {
            var process = new Process { StartInfo = psi, EnableRaisingEvents = true };
            process.OutputDataReceived += (_, e) => { if (e.Data != null) log.Info("[FincorePy] " + e.Data); };
            // uvicorn writes its INFO lines to stderr.
            process.ErrorDataReceived += (_, e) => { if (e.Data != null) log.Info("[FincorePy] " + e.Data); };
            process.Exited += (_, _) => log.Warn("[FincorePy] Sidecar process exited.");
            try
            {
                process.Start();
            }
            catch (Exception e)
            {
                log.Error($"[FincorePy] Failed to start {python}: {e.Message}");
                process.Dispose();
                return false;
            }
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            _process = process;
        }
        log.Info($"[FincorePy] Started sidecar (pid {_process.Id}) from {_workDir} on port {_settings.Port}.");
        return true;
    }

    private string VenvPython()
    {
        var windows = RuntimeInformation.IsOSPlatform(OSPlatform.Windows);
        var bin = Path.Combine(_workDir, "venv", windows ? "Scripts" : "bin");
        foreach (var name in windows ? new[] { "python.exe" } : new[] { "python", "python3" })
        {
            var path = Path.Combine(bin, name);
            if (File.Exists(path))
                return path;
        }
        return null;
    }

    private bool IsProcessAlive()
    {
        lock (_processLock)
        {
            try
            {
                return _process is { HasExited: false };
            }
            catch (InvalidOperationException)
            {
                return false;
            }
        }
    }

    private async Task<bool> WaitHealthy(CancellationToken ct)
    {
        var deadline = DateTime.UtcNow + StartupTimeout;
        while (DateTime.UtcNow < deadline && !ct.IsCancellationRequested)
        {
            if (await IsHealthy(ct))
                return true;
            if (!IsProcessAlive())
                return false;
            await Delay(TimeSpan.FromSeconds(2), ct);
        }
        return false;
    }

    private async Task<bool> IsHealthy(CancellationToken ct)
    {
        try
        {
            using var response = await _http.GetAsync(_settings.HealthUrl, ct);
            return response.IsSuccessStatusCode;
        }
        catch (Exception)
        {
            return false;
        }
    }

    private static async Task Delay(TimeSpan delay, CancellationToken ct)
    {
        try
        {
            await Task.Delay(delay, ct);
        }
        catch (TaskCanceledException)
        {
        }
    }

    private void KillProcess()
    {
        lock (_processLock)
        {
            if (_process == null)
                return;
            try
            {
                if (!_process.HasExited)
                {
                    _process.Kill(entireProcessTree: true);
                    _process.WaitForExit(5000);
                }
            }
            catch (Exception e)
            {
                log.Warn($"[FincorePy] Failed to stop sidecar: {e.Message}");
            }
            _process.Dispose();
            _process = null;
        }
    }

    public void Dispose()
    {
        KillProcess();
        _cts?.Dispose();
        _http.Dispose();
    }
}
