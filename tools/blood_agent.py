#!/usr/bin/env python3
"""Blood agent CLI client (agent alpha, M12 #115). Stdlib only.

  blood_agent.py discover                 list operations with schemas
  blood_agent.py request '<json>'         one request, fresh scene
  blood_agent.py script examples/district.jsonl
                                          run requests in one session
  blood_agent.py serve                    passthrough to engine serve
  blood_agent.py project-inspect <path>   validate authored project file
  blood_agent.py project-save <script> <path>
                                          run script, atomically save project
  blood_agent.py project-open <path> [script]
                                          open project file, then run script
  blood_agent.py journal-save <script> <path>
                                          run script, save session journal
  blood_agent.py journal-load <path> [script]
                                          restore journal, then run script
  blood_agent.py http [--port N] [--project ID]
                                          authenticated HTTP transport
                                          (needs BLOOD_HTTP_TOKEN)

Engine location: $BLOOD_ENGINE, else repo-root app/blood-engine, else
blood-engine on PATH. Exit code 1 if any response is a JSON-RPC error.
Render/observe, branch/job/stream and camera-candidate operations are
all protocol operations; run `discover` for the typed registry and
`protocol.conformance` for the registry self-check. `blood-engine`
with no arguments renders the reference scene.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blood_mcp import Engine, find_engine  # noqa: E402


def emit(resp):
    print(json.dumps(resp))
    return 1 if "error" in resp else 0


def main(argv):
    if not argv or argv[0] in ("help", "--help", "-h"):
        print(__doc__)
        return 0
    mode = argv[0]
    if mode == "http":
        import blood_http
        return blood_http.main(argv[1:])
    if mode in ("journal-save", "journal-load"):
        verb = mode.split("-", 1)[1]
        proc = subprocess.run([find_engine(), "journal", verb] + argv[1:],
                              text=True, capture_output=True)
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        return proc.returncode
    if mode in ("project-inspect", "project-save", "project-open"):
        verb = mode.split("-", 1)[1]
        proc = subprocess.run([find_engine(), "project", verb] + argv[1:],
                              text=True, capture_output=True)
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        return proc.returncode
    if mode == "serve":
        os.execv(find_engine(), [find_engine(), "serve"])
    engine = Engine()
    try:
        if mode == "discover":
            ops, offset, total = [], 0, None
            while total is None or offset < total:
                resp = engine.call("protocol.discover",
                                   {"offset": offset, "limit": 100})
                if "error" in resp:
                    return emit(resp)
                page = resp["result"]["operations"]
                total = resp["result"]["total"]
                ops.extend(page)
                offset += len(page)
                if not page:
                    break
            resp["result"]["operations"] = ops
            resp["result"]["offset"] = 0
            return emit(resp)
        if mode == "request":
            if len(argv) < 2:
                print("request needs a JSON argument", file=sys.stderr)
                return 2
            req = json.loads(" ".join(argv[1:]))
            return emit(engine.call(req["method"], req.get("params")))
        if mode == "script":
            if len(argv) < 2:
                print("script needs a .jsonl file path", file=sys.stderr)
                return 2
            code = 0
            with open(argv[1]) as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    req = json.loads(line)
                    code = emit(engine.call(req["method"], req.get("params"))) or code
            return code
        print(f"unknown mode: {mode}", file=sys.stderr)
        return 2
    finally:
        engine.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
