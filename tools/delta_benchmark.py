#!/usr/bin/env python3
"""B13 bounded-query / live-delta measurement (#397).

Scripted public-interface client: builds a 1,000-object scene with
batched creates, pins an engine-side delta base, makes four edits
(hide, delete, move, add), then reads the delta and a bounded
overview query. Reports exact wire bytes per phase and compares
against the two unbounded alternatives an agent had before #397:
scene.describe (full per-object summary) and protocol.discover
(full registry schemas, 303,770 bytes of the 366,319-byte #403
baseline measured on 3615238).

Correctness is decided by the engine's own counts; this file is
transport and report assembly only. No live model, no tokenizer:
token_estimate stays null and bytes are the reported unit.

Usage: python3 tools/delta_benchmark.py [--engine ./app] [--json]
Exit code 0 only when every correctness check passes.
"""

import argparse
import json
import subprocess
import sys
import time

SCHEMA = "blood-delta-benchmark/1"
OBJECTS = 1000
BASELINE_403_BYTES = 366319
BASELINE_403_DISCOVERY_BYTES = 303770


class Failure(Exception):
    pass


class Engine:
    def __init__(self, path, meter):
        self.proc = subprocess.Popen(
            [path, "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.next_id = 0
        self.revision = 0
        self.meter = meter

    def call(self, phase, method, guard=False, expect_error=False,
             **params):
        self.next_id += 1
        if guard:
            params["expected_revision"] = self.revision
        request = {"jsonrpc": "2.0", "id": self.next_id,
                   "method": method, "params": params}
        line = json.dumps(request, separators=(",", ":")) + "\n"
        started = time.perf_counter()
        self.proc.stdin.write(line)
        self.proc.stdin.flush()
        raw = self.proc.stdout.readline()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if not raw:
            raise Failure(
                f"{method}: engine closed stdout; stderr: "
                f"{self.proc.stderr.read()[:400]}")
        response = json.loads(raw)
        self.meter.append({
            "phase": phase, "method": method,
            "request_bytes": len(line.encode()),
            "response_bytes": len(raw.encode()),
            "elapsed_ms": round(elapsed_ms, 3),
            "error": "error" in response,
        })
        if "error" in response:
            if expect_error:
                return response["error"]
            raise Failure(f"{method}: unexpected error {response['error']}")
        if expect_error:
            raise Failure(f"{method}: expected an error, got success")
        result = response["result"]
        if isinstance(result, dict) and "revision" in result:
            self.revision = result["revision"]
        return result

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


def phase_bytes(meter, phase):
    calls = [r for r in meter if r["phase"] == phase]
    return {
        "calls": len(calls),
        "request_bytes": sum(r["request_bytes"] for r in calls),
        "response_bytes": sum(r["response_bytes"] for r in calls),
        "total_bytes": sum(r["request_bytes"] + r["response_bytes"]
                           for r in calls),
    }


def run(engine_path):
    meter = []
    checks = []
    engine = Engine(engine_path, meter)
    try:
        # Build: 4 atomic batches of 250 creates.
        for batch in range(OBJECTS // 250):
            ops = []
            for i in range(250):
                n = batch * 250 + i
                ops.append({"method": "object.create_box", "params": {
                    "size": [1, 1, 1], "origin": [n % 40, n // 40, 0]}})
            engine.call("build", "transaction.batch", guard=True,
                        operations=ops)
        checks.append(("scene built", engine.revision == OBJECTS))

        pinned = engine.call("pin", "delta.pin")
        handle = pinned["handle"]
        checks.append(("pin entities", pinned["entities"] == OBJECTS))
        checks.append(("pin aggregate live",
                       pinned["aggregate"]["live"] == OBJECTS))
        checks.append(("pin response_bytes exact",
                       pinned["response_bytes"] > 0))
        checks.append(("pin token_estimate null",
                       pinned["token_estimate"] is None))

        engine.call("edit", "object.set_visible", guard=True,
                    object=500, visible=False)
        engine.call("edit", "object.delete", guard=True, object=501)
        engine.call("edit", "object.set_transform", guard=True,
                    object=502, transform={
                        "x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1],
                        "origin": [99, 99, 0]})
        engine.call("edit", "object.create_box", guard=True,
                    size=[2, 1, 1], origin=[0, 0, 9])

        delta = engine.call("delta", "delta.read", handle=handle,
                            max_bytes=4096)
        checks.append(("delta counts", delta["counts"] == {
            "added": 1, "changed": 2, "deleted": 1,
            "unchanged": OBJECTS - 3, "matched": 4}))
        checks.append(("delta returned all four",
                       delta["returned"] == 4 and not delta["truncated"]))
        kinds = {e["object"]: e["kind"] for e in delta["entries"]}
        checks.append(("delta kinds", kinds == {
            500: "changed", 501: "deleted", 502: "changed",
            OBJECTS: "added"}))
        checks.append(("delta within budget",
                       delta["response_bytes"] <= 4096))

        overview = engine.call("overview", "query.entities",
                               state="hidden", fields=["visible"],
                               max_bytes=4096)
        checks.append(("overview matched one hidden",
                       overview["matched"] == 1))
        checks.append(("overview aggregate",
                       overview["aggregate"]["hidden"] == 1))

        # Unbounded alternatives for comparison.
        engine.call("describe", "scene.describe")
        discover = engine.call("discover", "protocol.discover")
        checks.append(("discover lists delta ops", any(
            op["name"] == "delta.read"
            for op in discover["operations"])))

        # Stale cursor and budget-too-small are explicit errors.
        page = engine.call("delta", "delta.read", handle=handle,
                           limit=2, fields=["visible"])
        cursor = page["next_cursor"]
        engine.call("edit", "object.set_visible", guard=True,
                    object=500, visible=True)
        stale = engine.call("delta", "delta.read", handle=handle,
                            limit=2, fields=["visible"], cursor=cursor,
                            expect_error=True)
        checks.append(("stale cursor rejected -32015",
                       stale["code"] == -32015))
        small = engine.call(
            "delta", "delta.read", handle=handle, max_bytes=512,
            fields=["parent", "visible", "deleted", "material",
                    "counts", "origin", "bounds", "digest", "geometry"],
            expect_error=True)
        checks.append(("budget too small rejected -32016",
                       small["code"] == -32016))
        engine.call("pin", "delta.release", handle=handle)
        gone = engine.call("delta", "delta.read", handle=handle,
                           expect_error=True)
        checks.append(("released base rejected -32015",
                       gone["code"] == -32015))
    finally:
        engine.close()

    phases = {name: phase_bytes(meter, name) for name in
              ["build", "pin", "edit", "delta", "overview",
               "describe", "discover"]}
    passed = all(ok for _, ok in checks)
    return {
        "schema": SCHEMA,
        "status": "pass" if passed else "fail",
        "objects": OBJECTS,
        "checks": [{"name": name, "ok": ok} for name, ok in checks],
        "score": f"{sum(1 for _, ok in checks if ok)}/{len(checks)}",
        "phases": phases,
        "comparison": {
            "baseline_403_total_bytes": BASELINE_403_BYTES,
            "baseline_403_discovery_bytes": BASELINE_403_DISCOVERY_BYTES,
            "delta_phase_bytes": phases["delta"]["total_bytes"],
            "overview_phase_bytes": phases["overview"]["total_bytes"],
            "describe_bytes": phases["describe"]["total_bytes"],
            "discover_bytes": phases["discover"]["total_bytes"],
            "note": ("delta+overview answer 'what changed / what is "
                     "hidden' in a 1,000-object scene for a small "
                     "fraction of one scene.describe or discover; "
                     "discovery schemas still dominate task cost "
                     "until #115 progressive discovery lands"),
        },
        "limitations": [
            "protocol-level 10k-object measurement not run: creates "
            "are capped at 256 per batch; the native 10k proof is "
            "delta_tests.blood",
            "no tokenizer bundled: bytes reported, token_estimate "
            "null; 250-500 token overview / 50-300 token delta "
            "targets assessed via bytes only",
            "scripted client, no live model or reviewer judgment",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = run(args.engine)
    except Failure as exc:
        print(f"delta benchmark failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{report['schema']}: {report['status']} "
              f"({report['score']}) objects={report['objects']}")
        for name, phase in report["phases"].items():
            print(f"  {name}: {phase['calls']} calls, "
                  f"{phase['total_bytes']} bytes")
        print(f"  vs #403 baseline {BASELINE_403_BYTES} bytes "
              f"(discovery {BASELINE_403_DISCOVERY_BYTES})")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
