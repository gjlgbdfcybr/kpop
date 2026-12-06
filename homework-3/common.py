import json
import os
import re
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class ApiError(Exception):
    def __init__(self, status, message, **details):
        self.status = status
        self.body = {"error": message, **details}


def text(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ApiError(400, key + " must be a nonempty string, at most 200 characters")
    return value.strip()


def identifier(value):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", value):
        raise ApiError(400, "Invalid identifier")
    return value


def request(url, data=None):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code < 500:
            raise ApiError(error.code, "Service rejected request", response=error.read().decode())
        raise ApiError(503, "Service failed", service=url.split('/')[2])
    except OSError:
        raise ApiError(503, "Service unavailable or timed out", service=url.split('/')[2])


def serve(route):
    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            try:
                data = None
                if self.command == "POST":
                    size = int(self.headers.get("Content-Length", "0"))
                    if size < 1 or size > 1500000:
                        raise ApiError(413, "JSON body must be between 1 and 1500000 bytes")
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data, dict):
                        raise ApiError(400, "Expected a JSON object")
                if self.path == "/health" and self.command == "GET":
                    status, result = 200, {"status": "ok"}
                else:
                    status, result = route(self.command, self.path, data)
            except ApiError as error:
                status, result = error.status, error.body
            except (ValueError, UnicodeError):
                status, result = 400, {"error": "Invalid request encoding or JSON"}
            except Exception as error:
                print(type(error).__name__, str(error), flush=True)
                status, result = 500, {"error": "Internal service error"}
            html = isinstance(result, str)
            body = result.encode() if html else json.dumps(result, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = handle_request
        do_POST = handle_request

    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "8000"))), Handler).serve_forever()
