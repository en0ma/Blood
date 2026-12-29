#!/usr/bin/env python3
"""Blood MCP adapter (agent alpha, M12 #115).

Zero-dependency Python 3 stdlib. Speaks MCP over stdio (line-delimited
JSON-RPC 2.0) and forwards to a `blood-engine serve` subprocess speaking
the engine's own line-delimited JSON-RPC protocol. The tool list is
built dynamically from protocol.discover, so new engine operations
appear as tools without adapter changes.

Engine location: $BLOOD_ENGINE, else `app`/`blood-engine` next to this
script's repo root, else `blood-engine` on PATH.

Mutating tools require expected_revision (optimistic concurrency). If
the caller omits it, the adapter reads the current revision via
scene.describe and fills it in — convenient for a single agent, and the
engine still rejects if the scene moved in between.

Progressive discovery (B15 #115): set BLOOD_MCP_DISCOVERY=compact to
expose only blood_discover + blood_call (+ file tools) in tools/list
instead of every operation schema. The agent then pays for categories,
task-scoped compact schemas and exact schemas on demand. Default
(full tool list) is unchanged for compatibility.

Image results (observe.preview, render.image) are returned as a
native MCP image content block; the base64 payload is stripped from
the text block and structuredContent so encoded pixels are never
duplicated in the response (B07 #398). Metadata — including the
preview handle for observe.pick — stays in text/structured form.
"""
import json
import os
import shutil
import subprocess
import sys

VERSION = "0.2.0-alpha"
DEFAULT_PROTOCOL = "2024-11-05"


def find_engine():
    env = os.environ.get("BLOOD_ENGINE")
    if env:
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "..", "app"),
                 os.path.join(here, "..", "blood-engine"),
                 os.path.join(here, "blood-engine")):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return os.path.abspath(cand)
    found = shutil.which("blood-engine")
    if found:
        return found
    raise SystemExit("blood-engine binary not found: set BLOOD_ENGINE or run install.sh")


class Engine:
    """One persistent blood-engine serve session."""

    def __init__(self, argv=None):
        self.proc = subprocess.Popen(
            argv or [find_engine(), "serve"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.next_id = 1

    def call(self, method, params=None):
        req = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        self.next_id += 1
        if params is not None:
            req["params"] = params
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("blood-engine exited unexpectedly")
        return json.loads(line)

    def close(self):
        try:
            self.call("server.shutdown")
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


KIND_SCHEMA = {
    "integer": {"type": "integer"},
    "number": {"type": "number"},
    "boolean": {"type": "boolean"},
    "string": {"type": "string"},
    "vec2": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "vec3": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
    "transform": {"type": "object",
                  "properties": {k: {"type": "array", "items": {"type": "number"},
                                     "minItems": 3, "maxItems": 3}
                                 for k in ("x", "y", "z", "origin")},
                  "required": ["x", "y", "z", "origin"]},
    "array": {"type": "array", "items": {"type": "object"}},
    "integer|null": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
}


def tool_name(op_name):
    return "blood_" + op_name.replace(".", "_")


FILE_TOOL_METHODS = {
    "blood_project_save_file": "project.save_file",
    "blood_project_open_file": "project.open_file",
    "blood_project_inspect_file": "project.inspect_file",
    "blood_session_journal_save": "session.journal_save",
    "blood_session_journal_load": "session.journal_load",
}
_PATH = {"path": {"type": "string", "description": "Filesystem path"}}
FILE_TOOLS = [
    ("blood_project_save_file",
     "Atomically save the live session's authored project to a file",
     dict(_PATH), ["path"]),
    ("blood_project_open_file",
     "Staged-open an authored project file into the live session",
     {**_PATH, "expected_revision": {"type": "integer"}},
     ["path"]),
    ("blood_project_inspect_file",
     "Validate an authored project file without touching the scene",
     dict(_PATH), ["path"]),
    ("blood_session_journal_save",
     "Atomically save the blood-session/1 recovery journal to a file",
     dict(_PATH), ["path"]),
    ("blood_session_journal_load",
     "Restore a blood-session/1 journal file (restart recovery)",
     {**_PATH, "force": {"type": "boolean"},
      "expected_project_id": {"type": "string"}},
     ["path"]),
]


COMPACT_TOOLS = [
    {
        "name": "blood_discover",
        "description": (
            "Progressive discovery over the Blood operation registry. "
            "Start detail=categories, then detail=compact with task or "
            "namespace, then detail=full with names=[...] for exact "
            "schemas. max_bytes bounds the response; next_offset "
            "continues a truncated page."),
        "inputSchema": {"type": "object", "properties": {
            "detail": {"type": "string",
                       "enum": ["categories", "names", "index",
                                "compact", "full"]},
            "task": {"type": "string"},
            "namespace": {"type": "string"},
            "names": {"type": "array", "items": {"type": "string"}},
            "mutates": {"type": "boolean"},
            "offset": {"type": "integer"},
            "limit": {"type": "integer"},
            "max_bytes": {"type": "integer"},
        }, "required": []},
    },
    {
        "name": "blood_call",
        "description": (
            "Call one Blood operation by registry name (from "
            "blood_discover) with its params object. Mutations fill "
            "expected_revision from the current revision when omitted."),
        "inputSchema": {"type": "object", "properties": {
            "operation": {"type": "string"},
            "params": {"type": "object"},
        }, "required": ["operation"]},
    },
]

def result_content(result):
    """MCP content for one engine result, image-aware (B07 #398)."""
    if isinstance(result, dict) and isinstance(result.get("image_base64"), str):
        metadata = {k: v for k, v in result.items() if k != "image_base64"}
        return {
            "content": [
                {"type": "image", "data": result["image_base64"],
                 "mimeType": "image/png"},
                {"type": "text", "text": json.dumps(metadata)},
            ],
            "structuredContent": metadata,
            "isError": False,
        }
    return {"content": [{"type": "text", "text": json.dumps(result)}],
            "structuredContent": result, "isError": False}


class McpServer:
    def __init__(self, engine, compact=None):
        self.engine = engine
        self.operations = {}  # tool name -> registry entry
        if compact is None:
            compact = os.environ.get(
                "BLOOD_MCP_DISCOVERY", "").lower() == "compact"
        self.compact = compact
        self._op_cache = {}

    def discover(self):
        # Page through the whole registry: it outgrew one page, and a
        # truncated tool list silently hides operations from agents.
        ops = []
        offset = 0
        while True:
            resp = self.engine.call(
                "protocol.discover", {"offset": offset, "limit": 100})
            page = resp["result"]["operations"]
            ops.extend(page)
            offset += len(page)
            if not page or offset >= resp["result"]["total"]:
                break
        self.operations = {tool_name(op["name"]): op for op in ops}
        return ops

    def tools(self):
        if self.compact:
            tools = [dict(t) for t in COMPACT_TOOLS]
            for name, summary, props, required in FILE_TOOLS:
                tools.append({
                    "name": name, "description": summary,
                    "inputSchema": {"type": "object",
                                    "properties": props,
                                    "required": required},
                })
            return tools
        if not self.operations:
            self.discover()
        tools = []
        for name, op in self.operations.items():
            props, required = {}, []
            for p in op["params"]:
                schema = dict(KIND_SCHEMA.get(p["type"], {}))
                schema["description"] = p["summary"]
                props[p["name"]] = schema
                if p["required"] and p["name"] != "expected_revision":
                    required.append(p["name"])
            tools.append({
                "name": name,
                "description": op["summary"] + (
                    " Mutates the scene; expected_revision is filled from "
                    "the current revision when omitted." if op["mutates"] else ""),
                "inputSchema": {"type": "object", "properties": props,
                                "required": required},
            })
        # Transport file tools (M28 #171): filesystem effects live at
        # the transport layer (AgentSession.handle_line_fs), not in
        # the pure registry, so they are added explicitly here.
        for name, summary, props, required in FILE_TOOLS:
            tools.append({
                "name": name,
                "description": summary,
                "inputSchema": {"type": "object", "properties": props,
                                "required": required},
            })
        return tools

    def _result(self, resp):
        if "error" in resp:
            return {"content": [{"type": "text",
                                  "text": json.dumps(resp["error"])}],
                    "isError": True}
        return result_content(resp["result"])

    def call_tool(self, name, arguments):
        if self.compact and name == "blood_discover":
            params = {k: v for k, v in (arguments or {}).items()
                      if v is not None}
            return self._result(
                self.engine.call("protocol.discover", params))
        if self.compact and name == "blood_call":
            args = arguments or {}
            operation = args.get("operation", "")
            params = dict(args.get("params") or {})
            if operation not in self._op_cache:
                resp = self.engine.call(
                    "protocol.discover",
                    {"detail": "compact", "names": [operation]})
                if "error" in resp:
                    return self._result(resp)
                ops = resp["result"]["operations"]
                self._op_cache[operation] = ops[0] if ops else None
            op = self._op_cache[operation]
            if op and op.get("mutates") and any(
                    p.startswith("expected_revision:")
                    for p in op.get("params", [])) \
                    and "expected_revision" not in params:
                described = self.engine.call("scene.describe")
                params["expected_revision"] = \
                    described["result"]["revision"]
            return self._result(self.engine.call(operation, params))
        if not self.operations:
            self.discover()
        if name in FILE_TOOL_METHODS:
            params = dict(arguments or {})
            resp = self.engine.call(FILE_TOOL_METHODS[name], params)
            if "error" in resp:
                return {"content": [{"type": "text",
                                      "text": json.dumps(resp["error"])}],
                        "isError": True}
            return result_content(resp["result"])
        op = self.operations.get(name)
        if op is None:
            return {"content": [{"type": "text", "text": f"unknown tool: {name}"}],
                    "isError": True}
        params = dict(arguments or {})
        # Only scene mutations carry expected_revision; session
        # mutations (job/stream/branch/candidate ops) guard through
        # their own handles and reject unknown parameters.
        accepts_revision = any(p["name"] == "expected_revision"
                               for p in op["params"])
        if op["mutates"] and accepts_revision \
                and "expected_revision" not in params:
            described = self.engine.call("scene.describe")
            params["expected_revision"] = described["result"]["revision"]
        resp = self.engine.call(op["name"], params)
        if "error" in resp:
            return {"content": [{"type": "text", "text": json.dumps(resp["error"])}],
                    "isError": True}
        return result_content(resp["result"])

    def handle(self, msg):
        """Return response dict or None for notifications."""
        method = msg.get("method", "")
        msg_id = msg.get("id")
        params = msg.get("params") or {}
        if msg_id is None:
            return None  # notification (incl. notifications/initialized)
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": params.get("protocolVersion", DEFAULT_PROTOCOL),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "blood", "version": VERSION},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools()}
            elif method == "tools/call":
                result = self.call_tool(params.get("name", ""),
                                        params.get("arguments"))
            else:
                return {"jsonrpc": "2.0", "id": msg_id,
                        "error": {"code": -32601, "message": f"method not found: {method}"}}
        except Exception as exc:  # never crash the MCP loop
            return {"jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32603, "message": str(exc)}}
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def main():
    server = McpServer(Engine())
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": "parse error"}}),
                  flush=True)
            continue
        response = server.handle(msg)
        if response is not None:
            print(json.dumps(response), flush=True)
    server.engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
