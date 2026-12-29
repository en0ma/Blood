#!/usr/bin/env python3
"""Compare two B16 benchmark reports (#403).

Accepts blood-agent-benchmark/1 and blood-agent-unfamiliar-brief/1
reports (or the pinned merged #408 baseline with --baseline) and
emits the comparison verdict mirrored from native
spatial.benchmark_compare(): improvement requires at least the
same score at strictly fewer bytes. Different briefs are labelled
as such; cost comparison never claims identical-task improvement
unless both reports share a schema and prompt.

Usage:
  python3 tools/agent_benchmark_compare.py baseline.json cand.json
  python3 tools/agent_benchmark_compare.py --baseline cand.json
  ... --json
Exit 0 when the comparison is well-formed, 2 on bad input.
"""

import argparse
import json
import sys

SCHEMAS = {"blood-agent-benchmark/1",
           "blood-agent-unfamiliar-brief/1"}
# Mirror of spatial.benchmark_merged_baseline() (PR #408).
PINNED = {"schema": "blood-agent-benchmark/1", "status": "pass",
          "prompt": "Find the partially occluded object. Compare its "
          "apparent and physical proportions against the nearer "
          "comparison object. Move only the occluded object "
          "+0.25 m in x. Verify from a second camera, undo and "
          "redo, then save and reopen. The protected object "
          "must not change.",
          "task_totals": {"calls": 34, "total_bytes": 366319},
          "score": {"passed": 8, "total": 8}}


def load(path):
    with open(path) as fh:
        report = json.load(fh)
    if report.get("schema") not in SCHEMAS:
        raise ValueError(f"{path}: unknown schema "
                         f"{report.get('schema')!r}")
    task, score = report.get("task_totals"), report.get("score")
    if not task or not score:
        raise ValueError(f"{path}: missing task_totals/score")
    for key in ("calls", "total_bytes"):
        if not isinstance(task.get(key), int) or task[key] <= 0:
            raise ValueError(f"{path}: task_totals.{key} invalid")
    if not isinstance(score.get("passed"), int):
        raise ValueError(f"{path}: score.passed invalid")
    return report


def compare(baseline, candidate):
    b, c = baseline["task_totals"], candidate["task_totals"]
    bp, cp = baseline["score"]["passed"], candidate["score"]["passed"]
    byte_ratio = c["total_bytes"] / b["total_bytes"]
    identical = (baseline.get("schema") == candidate.get("schema")
                 and baseline.get("prompt") == candidate.get("prompt"))
    return {
        "schema": "blood-agent-benchmark-comparison/1",
        "identical_task": identical,
        "baseline": {"schema": baseline["schema"],
                     "calls": b["calls"],
                     "total_bytes": b["total_bytes"], "passed": bp},
        "candidate": {"schema": candidate["schema"],
                      "calls": c["calls"],
                      "total_bytes": c["total_bytes"], "passed": cp},
        "call_delta": c["calls"] - b["calls"],
        "byte_delta": c["total_bytes"] - b["total_bytes"],
        "call_ratio": round(c["calls"] / b["calls"], 6),
        "byte_ratio": round(byte_ratio, 6),
        "byte_saving_fraction": round(1.0 - byte_ratio, 6),
        "same_score": cp == bp,
        "cheaper": c["total_bytes"] < b["total_bytes"],
        "improved": cp >= bp and c["total_bytes"] < b["total_bytes"],
        "note": "identical task" if identical else
                "different brief/scene: cost at equal checks only",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("reports", nargs="+")
    parser.add_argument("--baseline", action="store_true",
                        help="compare one report against pinned #408")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        if args.baseline:
            if len(args.reports) != 1:
                raise ValueError("--baseline takes one report")
            result = compare(PINNED, load(args.reports[0]))
        else:
            if len(args.reports) != 2:
                raise ValueError("expected baseline and candidate")
            result = compare(load(args.reports[0]),
                             load(args.reports[1]))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"agent-benchmark-compare FAIL: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result))
    else:
        print(f"calls {result['baseline']['calls']} -> "
              f"{result['candidate']['calls']} "
              f"({result['call_delta']:+d}), bytes "
              f"{result['baseline']['total_bytes']} -> "
              f"{result['candidate']['total_bytes']} "
              f"({result['byte_delta']:+d}, ratio "
              f"{result['byte_ratio']}), score "
              f"{result['baseline']['passed']} -> "
              f"{result['candidate']['passed']}, improved="
              f"{result['improved']} ({result['note']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
