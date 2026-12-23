using System;
using System.IO;
using Microsoft.Extensions.Configuration;

namespace BusinessLogic.Services.FincorePy;

/// <summary>
/// fincorepy sidecar settings (appsettings.json):
/// <list type="bullet">
/// <item><c>FincorePyUrl</c> — base URL, default <c>http://127.0.0.1:8100</c>.</item>
/// <item><c>FincorePyApiKey</c> — shared key sent as <see cref="Header"/>; empty = loopback only.</item>
/// <item><c>FincorePyAutoStart</c> — FinCore launches the sidecar from <c>FincorePyDir</c> (default true).</item>
/// <item><c>FincorePyDir</c> — sidecar folder holding <c>venv</c>, relative to the FinCore binaries
/// (default <c>../fincorepy</c>).</item>
/// </list>
/// </summary>
public sealed class FincorePySettings
{
    public const string Header = "X-FincorePy-Key";
    public const string DefaultBaseUrl = "http://127.0.0.1:8100";
    public const string DefaultDir = "../fincorepy";

    public string BaseUrl { get; init; } = DefaultBaseUrl;
    public string ApiKey { get; init; } = string.Empty;
    public bool AutoStart { get; init; } = true;
    public string Dir { get; init; } = DefaultDir;

    public static FincorePySettings FromConfiguration(IConfiguration configuration)
    {
        var url = configuration?["FincorePyUrl"];
        var dir = configuration?["FincorePyDir"];
        return new FincorePySettings
        {
            BaseUrl = (string.IsNullOrWhiteSpace(url) ? DefaultBaseUrl : url.Trim()).TrimEnd('/'),
            ApiKey = configuration?["FincorePyApiKey"]?.Trim() ?? string.Empty,
            AutoStart = !bool.TryParse(configuration?["FincorePyAutoStart"], out var autoStart) || autoStart,
            Dir = string.IsNullOrWhiteSpace(dir) ? DefaultDir : dir.Trim()
        };
    }

    /// <summary>Port of <see cref="BaseUrl"/> (8100 when it has none).</summary>
    public int Port => Uri.TryCreate(BaseUrl, UriKind.Absolute, out var uri) && !uri.IsDefaultPort ? uri.Port : 8100;

    /// <summary>Only a sidecar on this machine can be launched by FinCore.</summary>
    public bool IsLocal => Uri.TryCreate(BaseUrl, UriKind.Absolute, out var uri) && uri.IsLoopback;

    public string HealthUrl => BaseUrl + "/api/v1/health";

    /// <summary><see cref="Dir"/> resolved against <paramref name="baseDirectory"/> when relative.</summary>
    public string ResolveDir(string baseDirectory) =>
        Path.GetFullPath(Path.IsPathRooted(Dir) ? Dir : Path.Combine(baseDirectory, Dir));
}
