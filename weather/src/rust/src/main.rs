// WeatherByZip: synthetic loopback example.
use serde_json::{json, Value};
use std::env;
use std::io::Read;
use std::time::Duration;
use tiny_http::{Header, Method, Request, Response, Server, StatusCode};

const PROVIDER_PREFIX: &str = "http://127.0.0.1:";

#[derive(Debug)]
struct Config {
    port: u16,
    provider: String,
    now: u64,
}

fn digits(s: &str) -> bool {
    !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit())
}

fn port(text: &str) -> Option<u16> {
    if !digits(text) {
        return None;
    }
    text.parse::<u16>().ok().filter(|p| *p != 0)
}

fn read_config() -> Result<Config, &'static str> {
    let local = env::var("WEATHER_PORT").map_err(|_| "invalid WEATHER_PORT")?;
    let local = port(&local).ok_or("invalid WEATHER_PORT")?;
    let upstream = env::var("WEATHER_PROVIDER_URL")
        .map_err(|_| "invalid WEATHER_PROVIDER_URL")?;
    let upstream = upstream.strip_prefix(PROVIDER_PREFIX)
        .and_then(port).ok_or("invalid WEATHER_PROVIDER_URL")?;
    let now = env::var("WEATHER_NOW").map_err(|_| "invalid WEATHER_NOW")?;
    if !digits(&now) {
        return Err("invalid WEATHER_NOW");
    }
    let now = now.parse::<u64>().map_err(|_| "invalid WEATHER_NOW")?;
    Ok(Config { port: local, provider: format!("{PROVIDER_PREFIX}{upstream}"), now })
}

fn bounded_integer(value: &Value, lo: f64, hi: f64) -> Option<i64> {
    let n = value.as_f64()?;
    if n.is_finite() && n.fract() == 0.0 && n >= lo && n <= hi {
        Some(n as i64)
    } else {
        None
    }
}

fn parse_observation(payload: &[u8], zip: &str, now: u64) -> Result<Value, (u16, &'static str)> {
    let invalid = (502, "INVALID_PROVIDER_DATA");
    let value: Value = serde_json::from_slice(payload).map_err(|_| invalid)?;
    let fields = value.as_object().ok_or(invalid)?;
    let field = |name: &str| fields.get(name).ok_or(invalid);
    let zip_code = field("zipCode")?.as_str().ok_or(invalid)?;
    let location = field("location")?.as_str().ok_or(invalid)?;
    let temperature = bounded_integer(field("temperature")?, -150.0, 150.0).ok_or(invalid)?;
    let conditions = field("conditions")?.as_str().ok_or(invalid)?;
    let observed = bounded_integer(field("observedAt")?, 0.0, 4102444800.0).ok_or(invalid)? as u64;
    let source = field("source")?.as_str().ok_or(invalid)?;
    if zip_code != zip || location.trim().is_empty() || source != "synthetic-weather"
        || !matches!(conditions, "clear" | "cloudy" | "rain" | "snow" | "fog")
        || observed > now
    {
        return Err(invalid);
    }
    if now - observed > 900 {
        return Err((503, "STALE_OBSERVATION"));
    }
    Ok(json!({
        "zipCode": zip_code,
        "location": location,
        "temperature": temperature,
        "unit": "F",
        "conditions": conditions,
        "observedAt": observed,
        "source": source
    }))
}

fn fetch_observation(c: &Config, zip: &str) -> Result<Value, (u16, &'static str)> {
    // New agent for each request: no stale pooled connection/retry. Direct
    // loopback HTTP only, no proxy-from-env feature, TLS, or redirects.
    let agent = ureq::AgentBuilder::new()
        .redirects(0)
        .timeout(Duration::from_secs(2))
        .build();
    let unavailable = (503, "PROVIDER_UNAVAILABLE");
    let response = match agent.get(&format!("{}/observations/{zip}", c.provider)).call() {
        Ok(response) => response,
        Err(ureq::Error::Status(404, _)) => return Err((404, "UNKNOWN_ZIP")),
        Err(_) => return Err(unavailable),
    };
    match response.status() {
        404 => return Err((404, "UNKNOWN_ZIP")),
        200 => {},
        _ => return Err(unavailable),
    }
    let mut bytes = Vec::new();
    response.into_reader().read_to_end(&mut bytes).map_err(|_| unavailable)?;
    parse_observation(&bytes, zip, c.now)
}

fn route(req: &Request, c: &Config) -> Result<Value, (u16, &'static str)> {
    let target = req.url();
    let (path, query_present) = match target.split_once('?') {
        Some((path, _)) => (path, true),
        None => (target, false),
    };
    let zip = path.strip_prefix("/weather/").ok_or((404, "NOT_FOUND"))?;
    if req.method() != &Method::Get {
        return Err((405, "METHOD_NOT_ALLOWED"));
    }
    if query_present || zip.len() != 5 || !digits(zip) {
        return Err((400, "INVALID_ZIP"));
    }
    fetch_observation(c, zip)
}

fn handle(req: Request, c: &Config) {
    let (status, body) = match route(&req, c) {
        Ok(body) => (200, body),
        Err((status, code)) => (status, json!({"error": {"code": code}})),
    };
    let content_type = Header::from_bytes("Content-Type", "application/json")
        .expect("fixed valid content type");
    let response = Response::from_string(body.to_string())
        .with_status_code(StatusCode(status))
        .with_header(content_type);
    let _ = req.respond(response);
}

fn main() {
    let c = read_config().unwrap_or_else(|err| {
        eprintln!("{err}");
        std::process::exit(1);
    });
    let server = Server::http(("127.0.0.1", c.port)).unwrap_or_else(|err| {
        eprintln!("could not bind loopback service: {err}");
        std::process::exit(1);
    });
    for request in server.incoming_requests() {
        handle(request, &c);
    }
}
