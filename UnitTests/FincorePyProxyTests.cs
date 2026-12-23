using System.Net;
using System.Net.Http;
using System.Text;
using BusinessLogic.Services.FincorePy;
using Microsoft.Extensions.Configuration;

namespace UnitTests;

public class FincorePyProxyTests
{
    private sealed class StubHandler : HttpMessageHandler
    {
        public HttpRequestMessage Request;
        public string RequestBody;
        public Func<HttpResponseMessage> Respond = () => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent("{\"ok\":true}", Encoding.UTF8, "application/json")
        };

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
        {
            Request = request;
            if (request.Content != null)
                RequestBody = await request.Content.ReadAsStringAsync(ct);
            return Respond();
        }
    }

    private static (FincorePyProxy Proxy, StubHandler Handler) Create(string key = "secret")
    {
        var handler = new StubHandler();
        var settings = new FincorePySettings { BaseUrl = "http://127.0.0.1:8100", ApiKey = key };
        return (new FincorePyProxy(new HttpClient(handler), settings), handler);
    }

    [Theory]
    [InlineData("forecast/methods", "/api/forecast/methods")]
    [InlineData("forecast/price", "/api/forecast/price")]
    [InlineData("forecast/a b", "/api/forecast/a%20b")]
    public void UpstreamPath_maps_allowed_paths(string path, string expected) =>
        Assert.Equal(expected, FincorePyProxy.UpstreamPath(path));

    [Theory]
    [InlineData("")]
    [InlineData(null)]
    [InlineData("forecast/")]
    [InlineData("forecast/../v1/health")]
    [InlineData("forecast/./price")]
    [InlineData("forecast/a\\b")]
    [InlineData("crypto/balances")]
    [InlineData("forecastx/price")]
    public void UpstreamPath_refuses_everything_else(string path) =>
        Assert.Throws<FincorePyPathException>(() => FincorePyProxy.UpstreamPath(path));

    [Fact]
    public async Task Forward_adds_key_query_and_body()
    {
        var (proxy, handler) = Create();
        using var body = new MemoryStream(Encoding.UTF8.GetBytes("{\"method\":\"theta\"}"));

        var response = await proxy.ForwardAsync(HttpMethod.Post, "forecast/price", "?x=1", body,
            "application/json", CancellationToken.None);

        Assert.Equal(200, response.StatusCode);
        Assert.Equal("{\"ok\":true}", response.Body);
        Assert.Equal("http://127.0.0.1:8100/api/forecast/price?x=1", handler.Request.RequestUri!.ToString());
        Assert.Equal("secret", handler.Request.Headers.GetValues(FincorePySettings.Header).Single());
        Assert.Equal("{\"method\":\"theta\"}", handler.RequestBody);
        Assert.Equal("application/json", handler.Request.Content!.Headers.ContentType!.MediaType);
    }

    [Fact]
    public async Task Forward_without_key_sends_no_header()
    {
        var (proxy, handler) = Create(key: "");
        await proxy.ForwardAsync(HttpMethod.Get, "forecast/methods", "", null, null, CancellationToken.None);
        Assert.False(handler.Request.Headers.Contains(FincorePySettings.Header));
    }

    [Fact]
    public async Task Forward_passes_model_errors_through()
    {
        var (proxy, handler) = Create();
        handler.Respond = () => new HttpResponseMessage(HttpStatusCode.UnprocessableEntity)
        {
            Content = new StringContent("{\"detail\":\"bad\"}", Encoding.UTF8, "application/json")
        };
        var response = await proxy.ForwardAsync(HttpMethod.Get, "forecast/methods", "", null, null, CancellationToken.None);
        Assert.Equal(422, response.StatusCode);
        Assert.Equal("{\"detail\":\"bad\"}", response.Body);
    }

    [Theory]
    [InlineData(HttpStatusCode.Unauthorized)]
    [InlineData(HttpStatusCode.Forbidden)]
    public async Task Forward_turns_auth_rejection_into_unavailable(HttpStatusCode status)
    {
        var (proxy, handler) = Create();
        handler.Respond = () => new HttpResponseMessage(status) { Content = new StringContent("") };
        await Assert.ThrowsAsync<FincorePyUnavailableException>(() =>
            proxy.ForwardAsync(HttpMethod.Get, "forecast/methods", "", null, null, CancellationToken.None));
    }

    [Fact]
    public async Task Forward_turns_connection_failure_into_unavailable()
    {
        var (proxy, handler) = Create();
        handler.Respond = () => throw new HttpRequestException("refused");
        await Assert.ThrowsAsync<FincorePyUnavailableException>(() =>
            proxy.ForwardAsync(HttpMethod.Get, "forecast/methods", "", null, null, CancellationToken.None));
    }

    [Fact]
    public void Settings_defaults_and_overrides()
    {
        var empty = FincorePySettings.FromConfiguration(new ConfigurationBuilder().Build());
        Assert.Equal(FincorePySettings.DefaultBaseUrl, empty.BaseUrl);
        Assert.True(empty.AutoStart);
        Assert.True(empty.IsLocal);
        Assert.Equal(8100, empty.Port);
        Assert.Equal("", empty.ApiKey);

        var config = new ConfigurationBuilder().AddInMemoryCollection(new Dictionary<string, string>
        {
            ["FincorePyUrl"] = "http://fincorepy:9000/",
            ["FincorePyApiKey"] = " k ",
            ["FincorePyAutoStart"] = "false",
            ["FincorePyDir"] = "/opt/fincorepy"
        }).Build();
        var s = FincorePySettings.FromConfiguration(config);
        Assert.Equal("http://fincorepy:9000", s.BaseUrl);
        Assert.Equal("http://fincorepy:9000/api/v1/health", s.HealthUrl);
        Assert.Equal("k", s.ApiKey);
        Assert.False(s.AutoStart);
        Assert.False(s.IsLocal);
        Assert.Equal(9000, s.Port);
        Assert.Equal(Path.GetFullPath("/opt/fincorepy"), s.ResolveDir("/somewhere"));
    }
}
