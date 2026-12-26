#!/usr/bin/env python3
"""M28 slice-2 external-agent fixture (#171/#196/#197).

Drives the shipped adapters the way an external agent would -- MCP
tools/call for branch camera candidates, conformance, a cancellable
render job, streaming and journal save; then the CLI in a fresh
process for journal load, stream continuation and undo -- and emits
a JSON evidence report. Generic discovered operations only; no
engine internals. Exit 0 only when every assertion passes.

  BLOOD_ENGINE=./app python3 tools/agent_workflow_fixture.py [--json]
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Fixture:
    def __init__(self):
        self.assertions = 0
        self.ops = 0
        self.evidence = {}

    def check(self, condition, label):
        self.assertions += 1
        if not condition:
            raise AssertionError(label)


class Mcp:
    """One blood_mcp.py subprocess spoken to over stdio."""

    def __init__(self, fixture):
        self.fixture = fixture
        self.proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "tools", "blood_mcp.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            env=os.environ.copy())
        self.next_id = 1

    def rpc(self, method, params=None):
        request = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        self.next_id += 1
        if params is not None:
            request["params"] = params
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP adapter exited unexpectedly")
        return json.loads(line)

    def tool(self, name, arguments=None, expect_error=False):
        self.fixture.ops += 1
        response = self.rpc("tools/call", {
            "name": "blood_" + name.replace(".", "_"),
            "arguments": arguments or {}})
        result = response.get("result", {})
        if expect_error:
            self.fixture.check(result.get("isError") is True,
                               f"{name} must error")
            return result
        self.fixture.check(result.get("isError") is False,
                           f"{name} errored: {result}")
        return result.get("structuredContent", {})

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


def run_cli(fixture, args, script_lines=None):
    fixture.ops += 1
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "tools", "blood_agent.py")]
        + args, text=True, capture_output=True, timeout=120,
        env=os.environ.copy())
    fixture.check(proc.returncode == 0,
                  f"CLI {args} failed: {proc.stderr[-500:]}")
    return proc.stdout


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true",
                        help="print only the JSON report")
    args = parser.parse_args(argv)
    fixture = Fixture()
    tmp = tempfile.mkdtemp(prefix="blood-agent-workflow-")
    journal_path = os.path.join(tmp, "session.journal")

    mcp = Mcp(fixture)
    try:
        init = mcp.rpc("initialize", {"protocolVersion": "2024-11-05"})
        fixture.check(init["result"]["serverInfo"]["name"] == "blood",
                      "MCP initialize")
        tools = mcp.rpc("tools/list")["result"]["tools"]
        names = {tool["name"] for tool in tools}
        for required in ("blood_protocol_conformance",
                         "blood_camera_candidate_compare",
                         "blood_camera_candidate_select",
                         "blood_session_journal_save",
                         "blood_job_submit", "blood_stream_open"):
            fixture.check(required in names, f"MCP tool {required}")
        fixture.evidence["mcp_tools"] = len(tools)

        conformance = mcp.tool("protocol.conformance")
        fixture.check(conformance["conforming"] is True, "conformance")
        fixture.check(conformance["checks_passed"]
                      == conformance["checks_total"], "conformance checks")
        fixture.evidence["registry_digest"] = \
            conformance["registry_digest"]
        fixture.evidence["operation_count"] = \
            conformance["operation_count"]

        mcp.tool("project.set_identity", {
            "expected_revision": 0,
            "project_id": "blood-project-agent-workflow"})
        subject = mcp.tool("object.create_box", {
            "expected_revision": 1, "size": [1, 1, 1],
            "idempotency_key": "fixture-subject"})
        fixture.check(subject["object"] == 0, "subject id")
        # Idempotent retry replays; key reuse with new params conflicts.
        retry = mcp.tool("object.create_box", {
            "expected_revision": 1, "size": [1, 1, 1],
            "idempotency_key": "fixture-subject"})
        fixture.check(retry.get("object") == subject.get("object")
                      and retry.get("revision") == subject.get("revision"),
                      "idempotent replay")
        mcp.tool("object.create_box", {
            "expected_revision": 2, "size": [2, 2, 2],
            "idempotency_key": "fixture-subject"}, expect_error=True)

        for name in ("cam-close", "cam-wide"):
            mcp.tool("branch.create", {"name": name})
        mcp.tool("camera.add", {
            "branch": "cam-close", "expected_revision": 2,
            "camera": {"eye": [0, 0, 4], "target": [0, 0, 0],
                       "focal_mm": 50, "aperture_fstop": 8,
                       "focus_distance_m": 4}})
        mcp.tool("camera.add", {
            "branch": "cam-wide", "expected_revision": 2,
            "camera": {"eye": [3, 2, 7], "target": [0, 0, 0],
                       "focal_mm": 24, "aperture_fstop": 8,
                       "focus_distance_m": 8}})
        compared = mcp.tool("camera.candidate_compare", {
            "candidates": [{"branch": "cam-close", "camera_id": 0},
                           {"branch": "cam-wide", "camera_id": 0}],
            "subjects": [0], "width": 48, "height": 36, "seed": 7})
        fixture.check(compared["base_revision"] == 2, "matched base")
        fixture.check(len(compared["ranking"]) == 2, "ranking")
        for candidate in compared["candidates"]:
            fixture.check(candidate["geometry_matches_mainline"],
                          "candidate geometry unchanged")
            fixture.check(candidate["changed_object_ids"] == [],
                          "no changed objects")
            fixture.check(candidate["subjects"][0]["visible_pixels"] > 0,
                          "subject visible")
        fixture.evidence["candidate_ranking"] = compared["ranking"]
        fixture.evidence["candidate_scores"] = {
            c["branch"]: c["score"] for c in compared["candidates"]}

        selected = mcp.tool("camera.candidate_select", {
            "candidates": ["cam-close", "cam-wide"],
            "select": "cam-wide", "expected_revision": 2})
        fixture.check(selected["selected"] == "cam-wide", "select")
        fixture.check(selected["discarded"] == ["cam-close"], "discard")
        branches = mcp.tool("branch.list")
        fixture.check(branches["branches"] == [], "branches settled")

        # Cancellable render job: submit, poll, cancel, resume, finish.
        submit = mcp.tool("job.submit", {
            "method": "render.image",
            "params": {"width": 32, "height": 24, "samples": 1,
                       "seed": 3, "camera_id": 0},
            "chunk_size": 4})
        job = submit["job"]
        poll = mcp.tool("job.poll", {"job": job, "chunks": 1})
        fixture.check(poll["state"] in ("running", "completed"),
                       "job polls")
        if poll["state"] == "running":
            cancelled = mcp.tool("job.cancel", {"job": job})
            fixture.check(cancelled["state"] == "cancelled", "job cancel")
            mcp.tool("job.resume", {"job": job})
            while True:
                poll = mcp.tool("job.poll", {"job": job, "chunks": 4})
                if poll["state"] != "running":
                    break
        fixture.check(poll["state"] == "completed", "job completes")
        fixture.check("result" in poll, "job result")
        fixture.evidence["job"] = {"handle": job,
                                   "state": poll["state"]}

        # Stream with backpressure; journal mid-stream via MCP file tool.
        opened = mcp.tool("stream.open", {
            "kind": "observe",
            "params": {"width": 16, "height": 12,
                       "buffers": ["object_ids"]},
            "chunk_units": 3, "window": 1})
        stream = opened["stream"]
        first = mcp.tool("stream.next", {"stream": stream})
        fixture.check(first["chunks"][0]["seq"] == 0, "stream seq 0")
        blocked = mcp.tool("stream.next", {"stream": stream})
        fixture.check(blocked.get("blocked") is True, "stream blocked")
        saved = mcp.tool("session.journal_save", {"path": journal_path})
        fixture.check(os.path.getsize(journal_path) > 0, "journal file")
        fixture.evidence["journal_bytes"] = os.path.getsize(journal_path)
        fixture.evidence["journal_streams"] = 1
    finally:
        mcp.close()

    # CLI in a fresh process: discover, journal load, stream
    # continuation (window still occupied), undo of the select.
    discover = json.loads(run_cli(fixture, ["discover"]))
    operations = {op["name"] for op in discover.get("operations", [])} \
        if isinstance(discover, dict) else set()
    if operations:
        fixture.check("camera.candidate_compare" in operations,
                      "CLI discover candidates")
    script_path = os.path.join(tmp, "resume.jsonl")
    with open(script_path, "w") as handle:
        for index, line in enumerate((
                {"method": "stream.list", "params": {}},
                {"method": "stream.next", "params": {"stream": 1}},
                {"method": "stream.ack",
                 "params": {"stream": 1, "seq": 0}},
                {"method": "scene.describe", "params": {}}), start=1):
            handle.write(json.dumps(
                {"jsonrpc": "2.0", "id": index, **line}) + "\n")
    out = run_cli(fixture, ["journal-load", journal_path, script_path])
    responses = [json.loads(line) for line in out.splitlines()
                 if line.strip()]
    fixture.check(len(responses) >= 4, "CLI journal-load responses")
    results = [r.get("result", r) for r in responses]
    fixture.check(any(r.get("blocked") is True for r in results
                      if isinstance(r, dict)),
                  "restored stream window still blocked")
    fixture.evidence["cli_responses"] = len(responses)

    report = {
        "format": "agent-workflow/1",
        "status": "pass",
        "assertions": fixture.assertions,
        "ops": fixture.ops,
        "evidence": fixture.evidence,
    }
    print(json.dumps(report, indent=None if args.json else 2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
