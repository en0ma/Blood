"""Shared stdlib-only JSON-RPC client for external Blood tool scripts."""
import json
import subprocess
import time


class RpcError(RuntimeError):
    """Raised when an engine call fails or returns an unexpected status."""


class BloodClient:
    """One `blood serve` subprocess with revision-guard and error tracking."""

    def __init__(self, engine_path, transcript=None, shutdown_on_close=True):
        self.proc = subprocess.Popen(
            [engine_path, "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.next_id = 0
        self.revision = 0
        self.transcript = transcript
        self.shutdown_on_close = shutdown_on_close

    def call(self, method, guard=False, expect_error=None, **params):
        self.next_id += 1
        if guard and "expected_revision" not in params:
            params["expected_revision"] = self.revision
        req = {
            "jsonrpc": "2.0",
            "id": self.next_id,
            "method": method,
            "params": params,
        }
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        raw = self.proc.stdout.readline()
        ms = (time.perf_counter() - started) * 1000.0
        if not raw:
            stderr = self.proc.stderr.read()[:400] if self.proc.stderr else ""
            raise RpcError(f"{method}: engine closed stdout; stderr: {stderr}")
        resp = json.loads(raw)
        if self.transcript is not None:
            self.transcript.append({"method": method, "ms": round(ms, 3)})
        if resp.get("id") != self.next_id:
            raise RpcError(f"{method}: id mismatch {resp}")
        if "error" in resp:
            code = resp["error"].get("code")
            if expect_error is not None and code == expect_error:
                return resp["error"]
            raise RpcError(f"{method}: error {code} {resp['error']}")
        if expect_error is not None:
            raise RpcError(f"{method}: expected error {expect_error}, got success")
        res = resp["result"]
        if isinstance(res, dict) and "revision" in res:
            self.revision = res["revision"]
        return res

    def close(self):
        try:
            if self.shutdown_on_close:
                try:
                    self.call("server.shutdown")
                except Exception:
                    pass
            if self.proc.stdin:
                self.proc.stdin.close()
            code = self.proc.wait(timeout=30)
            if self.shutdown_on_close:
                return
            if code != 0:
                raise RpcError(f"engine exit code {code}")
        except RpcError:
            raise
        except Exception:
            self.proc.kill()
            self.proc.wait()
