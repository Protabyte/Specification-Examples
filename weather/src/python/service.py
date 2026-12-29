"""WeatherByZip v1 synthetic HTTP service; standard library only."""
import http.client
import json
import math
import os
import re
import sys
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def read_configuration():
    port_text = os.environ.get("WEATHER_PORT", "")
    provider = re.fullmatch(r"http://127\.0\.0\.1:([0-9]+)", os.environ.get("WEATHER_PROVIDER_URL", ""))
    now_text = os.environ.get("WEATHER_NOW", "")
    if not provider or not re.fullmatch(r"[0-9]+", port_text) or not re.fullmatch(r"[0-9]+", now_text):
        raise ValueError("invalid or missing configuration")
    port, provider_port, now = int(port_text), int(provider[1]), int(now_text)
    if not 1 <= port <= 65535 or not 1 <= provider_port <= 65535 or not 0 <= now <= 2**53 - 1:
        raise ValueError("invalid or missing configuration")
    return port, provider_port, now


def error(status, code):
    return status, {"error": {"code": code}}


def bounded_integer(value, low, high):
    return type(value) in (int, float) and low <= value <= high and (type(value) is int or math.isfinite(value) and value.is_integer())


def validate_observation(payload, zip_code, now):
    if not isinstance(payload, dict):
        return error(502, "INVALID_PROVIDER_DATA")
    location = payload.get("location")
    temperature = payload.get("temperature")
    observed_at = payload.get("observedAt")
    conditions = payload.get("conditions")
    if (payload.get("zipCode") != zip_code or not isinstance(location, str) or not location.strip()
        or not bounded_integer(temperature, -150, 150) or conditions not in ("clear", "cloudy", "rain", "snow", "fog")
        or not bounded_integer(observed_at, 0, 4102444800) or payload.get("source") != "synthetic-weather"):
        return error(502, "INVALID_PROVIDER_DATA")
    if observed_at > now:
        return error(502, "INVALID_PROVIDER_DATA")
    if now - observed_at > 900:
        return error(503, "STALE_OBSERVATION")
    return 200, {"zipCode": zip_code, "location": location, "temperature": int(temperature), "unit": "F",
                 "conditions": conditions, "observedAt": int(observed_at), "source": "synthetic-weather"}


def bad_constant(_):
    raise ValueError("not a JSON number")


def query_provider(zip_code, provider_port, now):
    deadline = time.monotonic() + 1.9
    conn = http.client.HTTPConnection("127.0.0.1", provider_port, timeout=1.9)
    expired = threading.Event()
    timer = None
    try:
        conn.connect()
        provider_socket = conn.sock
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return error(503, "PROVIDER_UNAVAILABLE")

        def expire():
            expired.set()
            try:
                provider_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = threading.Timer(remaining, expire)
        timer.daemon = True
        timer.start()
        conn.request("GET", "/observations/" + zip_code)
        response = conn.getresponse()
        if expired.is_set() or time.monotonic() >= deadline:
            return error(503, "PROVIDER_UNAVAILABLE")
        if response.status == 404:
            return error(404, "UNKNOWN_ZIP")
        if response.status != 200:
            return error(503, "PROVIDER_UNAVAILABLE")
        body = response.read()
        if expired.is_set() or time.monotonic() >= deadline:
            return error(503, "PROVIDER_UNAVAILABLE")
    except (OSError, http.client.HTTPException):
        return error(503, "PROVIDER_UNAVAILABLE")
    finally:
        if timer is not None:
            timer.cancel()
        conn.close()
    try:
        payload = json.loads(body.decode("utf-8"), parse_constant=bad_constant)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return error(502, "INVALID_PROVIDER_DATA")
    return validate_observation(payload, zip_code, now)


class Handler(BaseHTTPRequestHandler):
    def __getattr__(self, name):
        if name.startswith("do_"):
            return self.handle_request
        raise AttributeError(name)

    def handle_request(self):
        target = self.path
        path, query_separator, _ = target.partition("?")
        if not path.startswith("/weather/"):
            status, body = error(404, "NOT_FOUND")
        elif self.command != "GET":
            status, body = error(405, "METHOD_NOT_ALLOWED")
        elif query_separator or not re.fullmatch(r"[0-9]{5}", path[len("/weather/"):]):
            status, body = error(400, "INVALID_ZIP")
        else:
            status, body = query_provider(path[len("/weather/"):], self.server.provider_port, self.server.now)
        encoded = json.dumps(body, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(encoded)

    def log_message(self, *_):
        pass


def main():
    try:
        port, provider_port, now = read_configuration()
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        server.provider_port, server.now = provider_port, now
    except (OSError, ValueError):
        print("invalid configuration or unable to bind", file=sys.stderr)
        return 1
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
