#!/usr/bin/env python3
"""Blood HTTP transport (M28 #171). Stdlib only.

Blood std has no socket yet, so the socket lives here; every
authorization/framing decision mirrors the native codec in
agent_workflow.blood (http_parse_request/http_authorize), and all
operation semantics forward to one `blood-engine serve` subprocess
over the same typed registry -- no divergent semantics.

  BLOOD_HTTP_TOKEN=... python3 tools/blood_http.py [--port 8765]
      [--host 127.0.0.1] [--project <project_id>]

Auth is mandatory: without BLOOD_HTTP_TOKEN the server refuses to
start. Requests need `Authorization: Bearer <token>`; when a project
scope is configured (--project or $BLOOD_HTTP_PROJECT) they also need
a matching `x-blood-project` header. Binds loopback by default;
exposing beyond loopback is the operator's explicit choice and
should sit behind TLS (this transport is plain HTTP).

  POST /rpc     one JSON-RPC 2.0 request object -> response object
  GET  /health  {"ok": true, ...server.info result...}
"""
import argparse
import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blood_mcp import Engine  # noqa: E402

MAX_BODY = 1048576


class BloodHttp:
    def __init__(self, token, project_id="", engine=None):
        if not token:
            raise SystemExit(
                "BLOOD_HTTP_TOKEN is required: HTTP transport never "
                "serves unauthenticated")
        self.token = token
        self.project_id = project_id or ""
        self.engine = engine or Engine()
        self.lock = threading.Lock()

    def authorize(self, headers):
        """Mirror http_authorize: 200 ok, 401 token, 403 project."""
        presented = ""
        auth = headers.get("authorization", "")
        if auth.startswith("Bearer "):
            presented = auth[7:].strip()
        if not hmac.compare_digest(presented, self.token):
            return 401
        if self.project_id:
            if headers.get("x-blood-project", "") != self.project_id:
                return 403
        return 200

    def handle(self, method, path, headers, body):
        """Return (status, response_dict). Pure apart from engine IO."""
        status = self.authorize(headers)
        if status != 200:
            return status, {"error": "unauthorized" if status == 401
                            else "forbidden: project scope mismatch"}
        if path == "/health":
            if method != "GET":
                return 405, {"error": "method not allowed"}
            with self.lock:
                info = self.engine.call("server.info")
            result = info.get("result", {})
            return 200, {"ok": True, **result}
        if path != "/rpc":
            return 404, {"error": "not found: POST /rpc or GET /health"}
        if method != "POST":
            return 405, {"error": "method not allowed"}
        if len(body) > MAX_BODY:
            return 413, {"error": "body exceeds the 1 MiB protocol limit"}
        try:
            request = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return 400, {"jsonrpc": "2.0", "id": None,
                         "error": {"code": -32700, "message": "parse error"}}
        if not isinstance(request, dict) or not request.get("method"):
            return 400, {"jsonrpc": "2.0", "id": None,
                         "error": {"code": -32600,
                                   "message": "request must be one "
                                              "JSON-RPC object"}}
        with self.lock:
            response = self.engine.call(request["method"],
                                        request.get("params"))
        # Preserve the caller's id; engine ids are internal.
        response["id"] = request.get("id")
        return 200, response


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _dispatch(self, method):
            length = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(length) if length else b""
            headers = {k.lower(): v for k, v in self.headers.items()}
            status, payload = app.handle(method, self.path, headers, body)
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.send_header("connection", "close")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def log_message(self, *args):
            pass

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--project",
                        default=os.environ.get("BLOOD_HTTP_PROJECT", ""))
    args = parser.parse_args(argv)
    app = BloodHttp(os.environ.get("BLOOD_HTTP_TOKEN", ""), args.project)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    print(f"blood http on {args.host}:{args.port} "
          f"(project scope: {args.project or 'any'})", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
