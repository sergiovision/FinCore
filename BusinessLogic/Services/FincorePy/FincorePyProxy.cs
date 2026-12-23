using System;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.Configuration;

namespace BusinessLogic.Services.FincorePy;

/// <summary>fincorepy could not serve a proxied call (unreachable, or it refused FinCore's key). Mapped to 503.</summary>
public class FincorePyUnavailableException : Exception
{
    public FincorePyUnavailableException(string message, Exception inner = null) : base(message, inner) { }
}

/// <summary>The SPA asked for a path the proxy does not forward. Mapped to 404.</summary>
public class FincorePyPathException : Exception
{
    public FincorePyPathException(string message) : base(message) { }
}

/// <summary>fincorepy's answer, passed on to the browser as is.</summary>
public sealed record FincorePyResponse(int StatusCode, string ContentType, string Body);

public interface IFincorePyProxy
{
    /// <param name="path">Path below fincorepy's <c>/api/</c>, e.g. <c>forecast/price</c>.</param>
    /// <param name="query">Raw query string including the leading <c>?</c>, or empty.</param>
    /// <param name="body">Request body, or null when there is none.</param>
    Task<FincorePyResponse> ForwardAsync(HttpMethod method, string path, string query, Stream body,
        string contentType, CancellationToken ct);
}

/// <summary>
/// Forwards the SPA's forecast calls to the fincorepy sidecar and adds <see cref="FincorePySettings.Header"/>
/// server-side, so the browser never holds the key. Only <c>forecast/</c> paths are forwarded.
/// Ported from FinCore's <c>FincorePyProxy</c>.
/// </summary>
public class FincorePyProxy : IFincorePyProxy
{
    private static readonly string[] AllowedPrefixes = { "forecast/" };

    private readonly HttpClient _http;
    private readonly string _baseUrl;
    private readonly string _apiKey;

    // No client timeout: ML models (first Chronos/TimesFM call downloads weights) can run for minutes;
    // a browser that gives up cancels the call through the request's token.
    public FincorePyProxy(IConfiguration configuration)
        : this(new HttpClient { Timeout = Timeout.InfiniteTimeSpan }, FincorePySettings.FromConfiguration(configuration))
    {
    }

    /// <summary>Test seam: an <see cref="HttpClient"/> over a stub handler.</summary>
    public FincorePyProxy(HttpClient http, FincorePySettings settings)
    {
        _http = http ?? throw new ArgumentNullException(nameof(http));
        _baseUrl = (settings ?? new FincorePySettings()).BaseUrl.TrimEnd('/');
        _apiKey = settings?.ApiKey ?? string.Empty;
    }

    public async Task<FincorePyResponse> ForwardAsync(HttpMethod method, string path, string query, Stream body,
        string contentType, CancellationToken ct)
    {
        using var request = new HttpRequestMessage(method, _baseUrl + UpstreamPath(path) + (query ?? string.Empty));
        if (!string.IsNullOrEmpty(_apiKey))
            request.Headers.Add(FincorePySettings.Header, _apiKey);
        if (body != null)
        {
            request.Content = new StreamContent(body);
            if (MediaTypeHeaderValue.TryParse(contentType, out var mediaType))
                request.Content.Headers.ContentType = mediaType;
        }

        try
        {
            using var response = await _http.SendAsync(request, ct);
            var text = await response.Content.ReadAsStringAsync(ct);
            var status = (int)response.StatusCode;
            // Never passed on as is: the SPA signs the user out on any 401.
            if (status is 401 or 403)
                throw new FincorePyUnavailableException(
                    $"fincorepy at {_baseUrl} refused FinCore (HTTP {status}): set the same key in FincorePyApiKey " +
                    "and the sidecar's FINCOREPY_API_KEY.");
            return new FincorePyResponse(status, response.Content.Headers.ContentType?.ToString(), text);
        }
        catch (HttpRequestException e)
        {
            throw new FincorePyUnavailableException($"fincorepy at {_baseUrl} is unreachable: {e.Message}", e);
        }
    }

    /// <summary>
    /// fincorepy path for an allowed <paramref name="path"/>. Dot segments are refused, not just
    /// escaped: <see cref="Uri"/> would collapse <c>forecast/../x</c> past the allowlist.
    /// </summary>
    public static string UpstreamPath(string path)
    {
        var segments = (path ?? string.Empty).Split('/');
        var allowed = AllowedPrefixes.Any(p => path?.StartsWith(p, StringComparison.Ordinal) == true)
                      && segments.All(s => s.Length > 0 && s != "." && s != ".." && !s.Contains('\\'));
        if (!allowed)
            throw new FincorePyPathException($"No forecast endpoint '{path}'");
        return "/api/" + string.Join('/', segments.Select(Uri.EscapeDataString));
    }
}
