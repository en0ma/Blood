#!/usr/bin/env python3
"""Blood HTTP transport (M28 #171). Stdlib only.

Blood std has no socket yet, so the socket lives here; every
authorization/framing decision mirrors the native codec in
agent_workflow.blood (http_parse_request/http_authorize and the
slice-2 token-bucket limiter), and all operation semantics forward
to one `blood-engine serve` subprocess over the same typed registry
-- no divergent semantics.

  BLOOD_HTTP_TOKEN=... python3 tools/blood_http.py [--port 8765]
      [--host 127.0.0.1] [--project <project_id>]
      [--rate-capacity 120] [--rate-refill 60]

Auth is mandatory: without BLOOD_HTTP_TOKEN the server refuses to
start. Requests need `Authorization: Bearer <token>`; when a project
scope is configured (--project or $BLOOD_HTTP_PROJECT) they also need
a matching `x-blood-project` header. Binds loopback by default;
exposing beyond loopback is the operator's explicit choice and
should sit behind TLS (this transport is plain HTTP).

Hardening (slice 2): per-client token-bucket rate limiting applied
before auth (429 + Retry-After), security headers on every response,
strict Content-Length validation before any body read (missing 411,
invalid 400, oversized 413 without reading), chunked/Expect rejected,
JSON content type enforced when declared, header count/size and path
length bounds, socket timeouts, one request per connection.

  POST /rpc     one JSON-RPC 2.0 request object -> response object
  GET  /health  {"ok": true, ...server.info result...}
"""
import argparse
import hmac
import json
import math
import os
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blood_mcp import Engine  # noqa: E402

MAX_BODY = 1048576
MAX_HEADERS = 128
MAX_HEADER_BYTES = 16384
MAX_PATH = 2048
DEFAULT_RATE_CAPACITY = 120.0
DEFAULT_RATE_REFILL = 60.0  # tokens per second
SECURITY_HEADERS = (
    ("cache-control", "no-store"),
    ("x-content-type-options", "nosniff"),
    ("x-frame-options", "DENY"),
    ("referrer-policy", "no-referrer"),
)


class RateLimiter:
    """Deterministic per-key token bucket (native mirror).

    Clock is caller-supplied monotonic seconds; a backwards clock
    never refills. Keys are bounded: beyond 1024 clients the oldest
    bucket is evicted rather than growing without limit.
    """

    def __init__(self, capacity=DEFAULT_RATE_CAPACITY,
                 refill_per_second=DEFAULT_RATE_REFILL, max_keys=1024):
        if not (math.isfinite(capacity) and 1 <= capacity <= 1e6):
            raise ValueError("rate capacity must be within 1..1e6")
        if not (math.isfinite(refill_per_second)
                and 0 < refill_per_second <= 1e6):
            raise ValueError("rate refill must be within (0, 1e6]")
        self.capacity = float(capacity)
        self.refill = float(refill_per_second)
        self.max_keys = max_keys
        self.buckets = {}  # key -> [tokens, last_seconds]
        self.allowed = 0
        self.denied = 0
        self.lock = threading.Lock()

    def allow(self, key, now=None, cost=1.0):
        """Return (allowed, retry_after_seconds)."""
        if now is None:
            now = time.monotonic()
        with self.lock:
            bucket = self.buckets.get(key)
            if bucket is None:
                if len(self.buckets) >= self.max_keys:
                    oldest = min(self.buckets,
                                 key=lambda k: self.buckets[k][1])
                    del self.buckets[oldest]
                bucket = [self.capacity, now]
                self.buckets[key] = bucket
            tokens, last = bucket
            if now > last:
                tokens = min(self.capacity,
                             tokens + (now - last) * self.refill)
                bucket[1] = now
            if not (math.isfinite(cost) and 0 < cost <= self.capacity):
                self.denied += 1
                bucket[0] = tokens
                return False, math.ceil(cost / self.refill) \
                    if math.isfinite(cost) and cost > 0 else 1
            if tokens >= cost:
                bucket[0] = tokens - cost
                self.allowed += 1
                return True, 0
            bucket[0] = tokens
            self.denied += 1
            return False, max(1, math.ceil((cost - tokens) / self.refill))


ROLES = ("reader", "editor", "admin")
ADMIN_METHODS = ("session.snapshot", "session.restore", "scene.delete")


def validate_users(users):
    """Mirror http_users_valid in agent_workflow3.blood."""
    if not isinstance(users, list) or not 1 <= len(users) <= 64:
        raise ValueError("users must be a list of 1..64 entries")
    names, tokens = set(), set()
    for user in users:
        if not isinstance(user, dict):
            raise ValueError("each user must be an object")
        name = user.get("name", "")
        token = user.get("token", "")
        role = user.get("role", "")
        projects = user.get("projects", [])
        if not name or len(name) > 64 or any(
                not (c.isalnum() or c in "_-.") for c in name):
            raise ValueError(f"invalid user name: {name!r}")
        if not isinstance(token, str) or not 16 <= len(token) <= 512 \
                or any(ord(c) <= 32 or ord(c) == 127 for c in token):
            raise ValueError(f"user {name}: token must be 16..512 chars")
        if role not in ROLES:
            raise ValueError(f"user {name}: role must be reader|editor|admin")
        if not isinstance(projects, list) or len(projects) > 64 or any(
                not isinstance(p, str) or not p or len(p) > 128
                for p in projects):
            raise ValueError(f"user {name}: invalid projects scope")
        if name in names or token in tokens:
            raise ValueError("user names and tokens must be unique")
        names.add(name)
        tokens.add(token)
    return users


def load_users_file(path, environ=None):
    """Load users JSON; tokens resolve from token_env, never the file."""
    environ = os.environ if environ is None else environ
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, list):
        raise ValueError("users file must contain a JSON list")
    users = []
    for entry in raw:
        if not isinstance(entry, dict) or "token" in entry:
            raise ValueError(
                "users file entries use token_env, never a raw token")
        env_name = entry.get("token_env", "")
        token = environ.get(env_name, "") if env_name else ""
        if not token:
            raise ValueError(
                f"user {entry.get('name')}: ${env_name} is not set")
        users.append({"name": entry.get("name", ""), "token": token,
                      "role": entry.get("role", ""),
                      "projects": entry.get("projects", [])})
    return validate_users(users)


def role_allows(role, method, mutates):
    """Mirror http_role_allows; mutates=None (unknown op) fails closed."""
    if mutates is None:
        return False
    if method in ADMIN_METHODS:
        return role == "admin"
    if mutates:
        return role in ("editor", "admin")
    return role in ROLES



class BloodHttp:
    def __init__(self, token="", project_id="", engine=None,
                 rate_capacity=DEFAULT_RATE_CAPACITY,
                 rate_refill=DEFAULT_RATE_REFILL, users=None):
        if users is None:
            if not token:
                raise SystemExit(
                    "BLOOD_HTTP_TOKEN or a users file is required: "
                    "HTTP transport never serves unauthenticated")
            # Single-token mode: one implicit admin. Short legacy
            # tokens stay accepted here; multi-user tokens are
            # length-checked by validate_users.
            users = [{"name": "default", "token": token,
                      "role": "admin", "projects": []}]
        else:
            users = validate_users(users)
        self.users = users
        self.token = users[0]["token"] if len(users) == 1 else ""
        self.project_id = project_id or ""
        self.engine = engine or Engine()
        self.lock = threading.Lock()
        self.limiter = RateLimiter(rate_capacity, rate_refill)
        self._mutates = None  # method -> bool, from protocol.discover
        self.audit = []  # bounded {user, role, method, status}; no tokens

    def authorize(self, headers):
        """Mirror http_authorize_user: (status, user, role).

        200 ok, 401 missing/unknown token, 403 project scope.
        Every configured token is compared so timing does not
        reveal which user matched.
        """
        presented = ""
        auth = headers.get("authorization", "")
        if auth.startswith("Bearer "):
            presented = auth[7:].strip()
        matched = None
        for user in self.users:
            if hmac.compare_digest(presented, user["token"]):
                matched = user
        if matched is None:
            return 401, "", ""
        if self.project_id:
            if headers.get("x-blood-project", "") != self.project_id:
                return 403, matched["name"], matched["role"]
            projects = matched.get("projects", [])
            if projects and self.project_id not in projects:
                return 403, matched["name"], matched["role"]
        return 200, matched["name"], matched["role"]

    def method_mutates(self, method):
        """Mutates flag from the engine registry (discover, paged)."""
        with self.lock:
            if self._mutates is None:
                table = {}
                offset = 0
                while True:
                    page = self.engine.call(
                        "protocol.discover",
                        {"offset": offset, "limit": 100})
                    result = page.get("result", {})
                    operations = result.get("operations", [])
                    for operation in operations:
                        table[operation["name"]] = bool(
                            operation.get("mutates"))
                    offset += len(operations)
                    if not operations or offset >= result.get(
                            "total", offset):
                        break
                self._mutates = table
            return self._mutates.get(method)

    def handle(self, method, path, headers, body, client="local",
               now=None):
        """Return (status, response_dict). Pure apart from engine IO.

        Rate limiting runs before auth so credential guessing is
        throttled too; the client key is the peer address, never the
        token (tokens are never logged or used as map keys).
        """
        allowed, retry = self.limiter.allow(client, now=now)
        if not allowed:
            return 429, {"error": "rate_limited",
                         "retry_after_seconds": retry}
        if len(path) > MAX_PATH or "\\" in path or "#" in path:
            return 414, {"error": "uri too long or malformed"}
        status, user_name, role = self.authorize(headers)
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
        content_type = headers.get("content-type", "").lower()
        if content_type and content_type != "application/json" \
                and not content_type.startswith("application/json;"):
            return 415, {"error": "content-type must be application/json"}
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
        if not role_allows(role, request["method"],
                           self.method_mutates(request["method"])):
            self._record_audit(user_name, role, request["method"], 403)
            return 403, {"error": "forbidden: role "
                                  f"{role} may not call "
                                  f"{request['method']}"}
        with self.lock:
            response = self.engine.call(request["method"],
                                        request.get("params"))
        # Preserve the caller's id; engine ids are internal.
        response["id"] = request.get("id")
        self._record_audit(user_name, role, request["method"], 200)
        return 200, response

    def _record_audit(self, user, role, method, status):
        self.audit.append({"user": user, "role": role,
                           "method": method, "status": status})
        if len(self.audit) > 1024:
            del self.audit[:len(self.audit) - 1024]


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 10

        def _send(self, status, payload, retry_after=None):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            for name, value in SECURITY_HEADERS:
                self.send_header(name, value)
            if retry_after is not None:
                self.send_header("retry-after", str(retry_after))
            self.send_header("connection", "close")
            self.end_headers()
            self.wfile.write(data)
            self.close_connection = True

        def _dispatch(self, method):
            # Header bounds before trusting any of them.
            header_items = list(self.headers.items())
            header_bytes = sum(len(k) + len(v) + 4
                               for k, v in header_items)
            if len(header_items) > MAX_HEADERS \
                    or header_bytes > MAX_HEADER_BYTES:
                return self._send(431, {"error": "headers too large"})
            headers = {}
            for key, value in header_items:
                lowered = key.lower()
                if lowered in headers:
                    return self._send(400, {"error": "duplicate header"})
                headers[lowered] = value
            if "transfer-encoding" in headers or "expect" in headers:
                return self._send(400, {"error": "chunked transfer and "
                                                 "Expect are not accepted"})
            raw_length = headers.get("content-length")
            if method == "POST" and raw_length is None:
                return self._send(411, {"error": "content-length required"})
            length = 0
            if raw_length is not None:
                text = raw_length.strip()
                if not text.isdigit() or len(text) > 10 \
                        or (len(text) > 1 and text.startswith("0")):
                    return self._send(400, {"error": "invalid "
                                                     "content-length"})
                length = int(text)
                if length > MAX_BODY:
                    # Reject without reading the oversized body.
                    return self._send(413, {"error": "body exceeds the "
                                                     "1 MiB protocol limit"})
            if method == "GET" and length:
                return self._send(400, {"error": "GET carries no body"})
            body = self.rfile.read(length) if length else b""
            if len(body) != length:
                return self._send(400, {"error": "truncated body"})
            status, payload = app.handle(
                method, self.path, headers, body,
                client=self.client_address[0])
            retry = payload.get("retry_after_seconds") \
                if status == 429 else None
            self._send(status, payload, retry_after=retry)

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
    parser.add_argument("--rate-capacity", type=float,
                        default=float(os.environ.get(
                            "BLOOD_HTTP_RATE_CAPACITY",
                            DEFAULT_RATE_CAPACITY)))
    parser.add_argument("--rate-refill", type=float,
                        default=float(os.environ.get(
                            "BLOOD_HTTP_RATE_REFILL",
                            DEFAULT_RATE_REFILL)))
    parser.add_argument("--users-file",
                        default=os.environ.get("BLOOD_HTTP_USERS_FILE", ""))
    parser.add_argument("--tls-cert",
                        default=os.environ.get("BLOOD_HTTP_TLS_CERT", ""))
    parser.add_argument("--tls-key",
                        default=os.environ.get("BLOOD_HTTP_TLS_KEY", ""))
    parser.add_argument("--allow-plain-nonloopback", action="store_true")
    args = parser.parse_args(argv)
    if bool(args.tls_cert) != bool(args.tls_key):
        parser.error("--tls-cert and --tls-key must be given together")
    loopback = args.host in ("127.0.0.1", "::1", "localhost")
    if not loopback and not args.tls_cert \
            and not args.allow_plain_nonloopback:
        parser.error(
            "binding beyond loopback without TLS refuses to start; "
            "pass --tls-cert/--tls-key or --allow-plain-nonloopback")
    users = load_users_file(args.users_file) if args.users_file else None
    app = BloodHttp(os.environ.get("BLOOD_HTTP_TOKEN", ""), args.project,
                    rate_capacity=args.rate_capacity,
                    rate_refill=args.rate_refill, users=users)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    server.daemon_threads = True
    if args.tls_cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.tls_cert, args.tls_key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    print(f"blood {'https' if args.tls_cert else 'http'} on "
          f"{args.host}:{args.port} "
          f"(project scope: {args.project or 'any'}, "
          f"users: {len(app.users)}, rate "
          f"{args.rate_capacity:g} burst / {args.rate_refill:g} per s)",
          file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
