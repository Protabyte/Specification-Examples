# WeatherByZip — local teaching contract v1

This example defines one local behavior contract for five synthetic weather services. It is an educational example of the [Protabyte specification](https://github.com/Protabyte/Specification-for-Autonomous-Systems). It uses no live weather data.

## Process and transport

Each implementation is a standalone HTTP microservice binding only 127.0.0.1 at `WEATHER_PORT` (integer 1–65535). It uses `WEATHER_PROVIDER_URL` exactly of the form `http://127.0.0.1:<port>` and fixed nonnegative integer epoch seconds `WEATHER_NOW` (all test values within safe integer range). Invalid/missing configuration fails startup. No HTTPS, DNS, external network, redirects, retries or cache. Provider timeout at most 2 seconds; test connection failures, not exact wall-clock SLA. `GET /weather/{zip}` is the only capability. Requests and responses are HTTP; response content type application/json (optional charset), UTF-8 JSON. Compare JSON objects structurally, not key order. There are no real payment, auth or production actions. Provider call count is observed separately. One provider request per valid incoming request, none for prevalidation failures.

## Exact request behavior

Take raw request target path (without query) with no percent-decoding for ZIP validation. Routes must begin `/weather/`; otherwise return 404 `NOT_FOUND`. On matching route, non-GET returns 405 `METHOD_NOT_ALLOWED` without provider call. Then reject any query string (including empty `?`) or ZIP suffix other than exactly five ASCII digits (including empty, extra slash, encoded chars) with 400 `INVALID_ZIP`. Valid ZIP strings preserve leading zero. No other request/body handling is qualified.

For valid input, call `GET /observations/{zip}` at configured loopback provider exactly once. No request body or forwarded caller headers. Provider 404 -> 404 `UNKNOWN_ZIP`; all other non-200 status, timeout, connection failure -> 503 `PROVIDER_UNAVAILABLE` (do not follow redirects). Provider 200 must contain a JSON object with fields below; extra fields ignored, missing/wrong types invalid. JSON integer (not bool, not string or nonintegral number; integer-valued 42.0 permitted by JSON numeric model) values temperature and observedAt are bounded, safe. Invalid provider payload -> 502 `INVALID_PROVIDER_DATA`.

| Provider field | Required |
|---|---|
| zipCode | same exact input ZIP string |
| location | nonempty string (not whitespace-only; trim only for validation, preserve exact string) |
| temperature | integer -150 through 150 (degrees F) |
| conditions | one of `clear`, `cloudy`, `rain`, `snow`, `fog` |
| observedAt | integer epoch seconds, 0 through 4102444800 inclusive |
| source | string exactly `synthetic-weather` |

Validate all provider fields first. If observedAt > WEATHER_NOW -> 502 `INVALID_PROVIDER_DATA`. If WEATHER_NOW - observedAt > 900 -> 503 `STALE_OBSERVATION`. Exactly 900 seconds old is fresh. On success 200 return EXACT fields `zipCode`, `location`, `temperature`, `unit` (string `F`), `conditions`, `observedAt` (integer), `source` as defined above; do not fabricate data. Errors have exactly `{"error":{"code":"<CODE>"}}`, no weather fields. No empty, default, or last known weather on failure. Errors never expose upstream contents. Provider body is synthetic and small; no production hardening or exhaustive malformed HTTP coverage. Duplicate JSON keys, Unicode whitespace subtleties, concurrent load, and unknown route encoding are outside qualified case set.

## Example scenario syntax (informative; not a parser requirement)

Read `weather.feature`. The authoritative contract is this file and schemas. Native independent HTTP harness observes response and provider requests. No claim of Gherkin runtime execution unless actual standard parser is qualified separately.
