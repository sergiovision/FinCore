using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using Autofac;
using BusinessLogic.Services.FincorePy;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;

namespace FinCore.Controllers;

/// <summary>
/// The Forecast page's route to the fincorepy sidecar (price prediction models):
/// <c>api/forecast/{path}</c> → fincorepy <c>/api/forecast/{path}</c>. A signed-in user's JWT here,
/// the sidecar key added server-side by <see cref="IFincorePyProxy"/>.
/// </summary>
[ApiController]
[Route("api/forecast")]
public class ForecastController : BaseController
{
    private static IFincorePyProxy Proxy => Program.Container.Resolve<IFincorePyProxy>();

    [HttpGet("{**path}")]
    [HttpPost("{**path}")]
    public async Task<IActionResult> Forward(string path, CancellationToken ct)
    {
        try
        {
            var body = HttpMethods.IsPost(Request.Method) ? Request.Body : null;
            var response = await Proxy.ForwardAsync(new HttpMethod(Request.Method), "forecast/" + path,
                Request.QueryString.Value, body, Request.ContentType, ct);
            return new ContentResult
            {
                StatusCode = response.StatusCode,
                ContentType = response.ContentType,
                Content = response.Body
            };
        }
        catch (FincorePyPathException e)
        {
            return NotFound(new { detail = e.Message });
        }
        catch (FincorePyUnavailableException e)
        {
            log.Warn(e.Message);
            return StatusCode(StatusCodes.Status503ServiceUnavailable, new { detail = e.Message });
        }
    }
}
