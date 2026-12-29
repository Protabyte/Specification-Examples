// WeatherByZip v1 synthetic HTTP service; .NET standard library only.
using System.Globalization;
using System.Net;
using System.Net.Sockets;
using System.Text.RegularExpressions;
using System.Text.Json;

static string EnvironmentValue(string name) => Environment.GetEnvironmentVariable(name) ?? "";
static bool Digits(string value) => value.Length > 0 && value.All(c => c >= '0' && c <= '9');
static bool Port(string value, out int port) => int.TryParse(value, NumberStyles.None, CultureInfo.InvariantCulture, out port)
    && Digits(value) && port >= 1 && port <= 65535;
static bool Time(string value, out long now) => long.TryParse(value, NumberStyles.None, CultureInfo.InvariantCulture, out now)
    && Digits(value) && now >= 0 && now <= 9007199254740991L;
static (int Status, object Body) Error(int status, string code) => (status, new { error = new { code } });
static bool StringField(JsonElement obj, string name, out string value)
{
    value = "";
    if (!obj.TryGetProperty(name, out var el) || el.ValueKind != JsonValueKind.String) return false;
    value = el.GetString() ?? "";
    return true;
}
static bool BoundedIntegerField(JsonElement obj, string name, long lo, long hi, out long value)
{
    value = 0;
    if (!obj.TryGetProperty(name, out var field) || field.ValueKind != JsonValueKind.Number || !field.TryGetDouble(out var d)
        || !double.IsFinite(d) || d < lo || d > hi || d != Math.Truncate(d)) return false;
    value = (long)d;
    return true;
}
static (int Status, object Body) Validate(JsonElement data, string zip, long now)
{
    if (data.ValueKind != JsonValueKind.Object
        || !StringField(data, "zipCode", out var zipCode) || zipCode != zip
        || !StringField(data, "location", out var location) || string.IsNullOrWhiteSpace(location)
        || !BoundedIntegerField(data, "temperature", -150, 150, out var temperature)
        || !StringField(data, "conditions", out var conditions) || conditions is not ("clear" or "cloudy" or "rain" or "snow" or "fog")
        || !BoundedIntegerField(data, "observedAt", 0, 4102444800, out var observedAt)
        || !StringField(data, "source", out var source) || source != "synthetic-weather")
        return Error(502, "INVALID_PROVIDER_DATA");
    if (observedAt > now) return Error(502, "INVALID_PROVIDER_DATA");
    if (now - observedAt > 900) return Error(503, "STALE_OBSERVATION");
    return (200, new { zipCode, location, temperature, unit = "F", conditions, observedAt, source });
}
// HttpClient may repeat a GET when the connection closes before a response. The contract
// allows one provider request, so each client gets one connection and no second attempt.
static HttpClient SingleRequestClient()
{
    var connections = 0;
    return new HttpClient(new SocketsHttpHandler
    {
        AllowAutoRedirect = false, UseProxy = false, UseCookies = false,
        ConnectCallback = async (context, cancellation) =>
        {
            if (Interlocked.Increment(ref connections) > 1) throw new IOException("one provider request only");
            var socket = new Socket(SocketType.Stream, ProtocolType.Tcp) { NoDelay = true };
            try
            {
                await socket.ConnectAsync(context.DnsEndPoint, cancellation);
                return new NetworkStream(socket, ownsSocket: true);
            }
            catch { socket.Dispose(); throw; }
        }
    })
    {
        Timeout = TimeSpan.FromMilliseconds(1900)
    };
}
static async Task<(int Status, object Body)> QueryProvider(string zip, int providerPort, long now)
{
    byte[] bytes;
    try
    {
        using var client = SingleRequestClient();
        using var response = await client.GetAsync($"http://127.0.0.1:{providerPort}/observations/{zip}");
        if (response.StatusCode == HttpStatusCode.NotFound) return Error(404, "UNKNOWN_ZIP");
        if (response.StatusCode != HttpStatusCode.OK) return Error(503, "PROVIDER_UNAVAILABLE");
        bytes = await response.Content.ReadAsByteArrayAsync();
    }
    catch (Exception ex) when (ex is HttpRequestException or OperationCanceledException or IOException)
    {
        return Error(503, "PROVIDER_UNAVAILABLE");
    }
    try
    {
        using var doc = JsonDocument.Parse(bytes);
        return Validate(doc.RootElement, zip, now);
    }
    catch (Exception ex) when (ex is JsonException or InvalidOperationException or ArgumentException)
    {
        return Error(502, "INVALID_PROVIDER_DATA");
    }
}

var providerMatch = Regex.Match(EnvironmentValue("WEATHER_PROVIDER_URL"), @"\Ahttp://127\.0\.0\.1:([0-9]+)\z", RegexOptions.CultureInvariant);
if (!Port(EnvironmentValue("WEATHER_PORT"), out var port) || !providerMatch.Success
    || !Port(providerMatch.Groups[1].Value, out var providerPort) || !Time(EnvironmentValue("WEATHER_NOW"), out var now))
{
    Console.Error.WriteLine("invalid configuration");
    return 1;
}
using var listener = new HttpListener();
try
{
    listener.Prefixes.Add($"http://127.0.0.1:{port}/");
    listener.Start();
}
catch (Exception ex) when (ex is HttpListenerException or ArgumentException or InvalidOperationException)
{
    Console.Error.WriteLine("unable to bind");
    return 1;
}
while (true)
{
    var context = await listener.GetContextAsync();
    var target = context.Request.RawUrl ?? "";
    int query = target.IndexOf('?');
    string path = query < 0 ? target : target[..query];
    (int Status, object Body) result;
    if (!path.StartsWith("/weather/", StringComparison.Ordinal)) result = Error(404, "NOT_FOUND");
    else if (context.Request.HttpMethod != "GET") result = Error(405, "METHOD_NOT_ALLOWED");
    else
    {
        string zip = path["/weather/".Length..];
        result = query >= 0 || zip.Length != 5 || !Digits(zip)
            ? Error(400, "INVALID_ZIP") : await QueryProvider(zip, providerPort, now);
    }
    var body = JsonSerializer.SerializeToUtf8Bytes(result.Body);
    try
    {
        context.Response.StatusCode = result.Status;
        context.Response.ContentType = "application/json; charset=utf-8";
        context.Response.ContentLength64 = body.Length;
        if (context.Request.HttpMethod != "HEAD") await context.Response.OutputStream.WriteAsync(body);
    }
    catch (Exception ex) when (ex is IOException or HttpListenerException or ObjectDisposedException) { }
    finally { context.Response.Close(); }
}
