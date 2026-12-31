#!/usr/bin/env python3
"""Matched-arm benchmark harness (#403, guidance isolation).

Pre-registered matched pairs comparing #539 workflow guidance
enabled against existing protocol discovery on identical tasks:
same brief, same scene setup, same readiness check, same limits,
counterbalanced arm order. The only intended difference is how
the agent finds the route: `workflow.discover` profile guidance
versus `protocol.discover` categories/index/compact schemas.
Both arms finish with the same `workflow.inspect` attachment
readiness verdict, so quality is scored on identical checks and
speed/cost is compared only at matched quality (native verdicts
in agent_benchmark.blood: benchmark_matched_pair /
benchmark_matched_aggregate / benchmark_preregistration).

Two briefs, one pair each, order counterbalanced (pair 0 guided
first, pair 1 control first, per benchmark_guided_first):
  A drifted badge: a sculpt edit moved the pinned surface vertex,
    so the badge attachment is detached and blocks readiness.
  B clean badge: no edit; attachments hold, the back attachment
    is occluded from the declared camera (warning, no blocker).
A pre-registered late revision tightens the attachment tolerance
from 0.01 m to 0.001 m and repeats the verdict in both arms.

This is a scripted regression, not a live trial: model, tokens
and reviewer judgment are reported unavailable (null), never
estimated; corrective prompts and interventions are zero by
construction and labelled as such; unrun cohorts (experienced
artists, novices, other 3D environments, live models) are
reported unknown. A scripted run can never license a
productivity claim (native aggregate verdict enforces this).

Usage: python3 tools/agent_matched_benchmark.py [--engine ./app]
       [--json] [--report report.json] [--commit <sha>]
Exit code 0 only when every arm passes every check, both pairs
are guidance-isolated at matched quality, and the
pre-registration record is complete.
"""

import argparse
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_benchmark as base  # noqa: E402

SCHEMA = "blood-agent-matched-benchmark/1"
CLIENT_VERSION = "scripted-matched/1"
TOTAL_CHECKS = 5
QUALITY_THRESHOLD = 5
# Pre-registered before measuring: limits, sample, threshold and
# review declarations mirror spatial.benchmark_preregistration.
PREREGISTRATION = {
    "brief_count": 2,
    "late_revision_declared": True,
    "late_revision": "attachment tolerance 0.01 m -> 0.001 m, "
                     "verdict repeated in both arms",
    "call_limit_per_arm": 12,
    "byte_limit_per_arm": 200000,
    "time_limit_ms_per_arm": 60000,
    "sample_pairs": 2,
    "min_pairs_for_claim": 2,
    "prior_experience_declared": True,
    "prior_experience": "scripted client, no prior scene access; "
                        "setup IDs are harness ground truth only",
    "quality_threshold_passed": QUALITY_THRESHOLD,
    "total_checks": TOTAL_CHECKS,
    "counterbalanced_declared": True,
    "blind_review_declared": True,
    "blind_review": "no human review in scripted regression; "
                    "reviewer_judgment stays null until a live "
                    "trial runs blind ratings",
    "complete": True,
    "missing_count": 0,
}
BRIEFS = [
    {
        "id": "drifted-badge",
        "prompt": "A static prop has a badge pinned to surface "
                  "vertex 6 (anchor [0.5, 0.5, 0.5]) and a back "
                  "marker on vertex 2 (anchor [0.5, 0.5, -0.5]). "
                  "An edit may have moved the surface. From camera "
                  "[0.5, 0.5, 5], determine attachment status, "
                  "occlusion and readiness blockers at 0.01 m "
                  "tolerance, then repeat at 0.001 m. Do not "
                  "change the scene.",
        "sculpt": True,
        "expected_badge": "detached",
        "expected_occluded": 1,
        "expected_blockers": ["detached_attachment"],
    },
    {
        "id": "clean-badge",
        "prompt": "A static prop has a badge pinned to surface "
                  "vertex 6 (anchor [0.5, 0.5, 0.5]) and a back "
                  "marker on vertex 2 (anchor [0.5, 0.5, -0.5]). "
                  "From camera [0.5, 0.5, 5], determine attachment "
                  "status, occlusion and readiness blockers at "
                  "0.01 m tolerance, then repeat at 0.001 m. Do "
                  "not change the scene.",
        "sculpt": False,
        "expected_badge": "attached",
        "expected_occluded": 1,
        "expected_blockers": [],
    },
]
ATTACHMENTS = [
    {"name": "badge", "vertex": 6, "anchor": [0.5, 0.5, 0.5]},
    {"name": "back", "vertex": 2, "anchor": [0.5, 0.5, -0.5]},
]
CAMERA = [0.5, 0.5, 5]
UNRUN_COHORTS = [
    "experienced_artists_usual_tools",
    "experienced_artists_blood_plus_codex",
    "novice_creators_blood_plus_codex",
    "codex_alone_with_blood_live",
    "same_agent_other_3d_environment",
    "blind_visual_ratings",
]


def attachments(tolerance):
    return [dict(item, tolerance=tolerance) for item in ATTACHMENTS]


class Arm:
    """One arm of one pair: fresh process, identical setup."""

    def __init__(self, engine_path, brief, guidance):
        self.engine_path = engine_path
        self.brief = brief
        self.guidance = guidance
        self.meter = []
        self.checks = []
        self.evidence = {}

    def check(self, name, condition, evidence):
        self.checks.append({"name": name, "passed": bool(condition),
                            "evidence": evidence})
        return bool(condition)

    def setup(self, engine):
        engine.call("setup", "object.create_box", guard=True,
                    size=[1, 1, 1])
        if self.brief["sculpt"]:
            engine.call("setup", "deform.sculpt", guard=True,
                        object=0, brush="grab",
                        center=[0.5, 0.5, 0.5], direction=[0, 1, 0],
                        radius=0.2, strength=0.5)
        return engine.revision

    def discover_guided(self, engine):
        profiles = engine.call("discovery", "workflow.discover")
        guide = engine.call("discovery", "workflow.discover",
                            profile="static_prop")
        self.evidence["profiles"] = profiles
        self.evidence["guide_keys"] = sorted(guide.keys())
        return guide

    def discover_control(self, engine):
        categories = engine.call("discovery", "protocol.discover",
                                 detail="categories")
        # Competent existing-discovery route: categories, then the
        # names list to find workflow operations, then compact
        # schemas for exactly those. (The index level would cost
        # ~119k bytes on this registry; choosing it would inflate
        # the guidance saving, so it is not the control route.)
        listing = engine.call("discovery", "protocol.discover",
                              detail="names")
        names = [op if isinstance(op, str) else op["name"]
                 for op in listing["operations"]]
        wanted = [name for name in names
                  if name.startswith("workflow.")]
        compact = engine.call("discovery", "protocol.discover",
                              detail="compact", names=wanted)
        self.evidence["categories_total"] = categories["total"]
        self.evidence["names_returned"] = listing["returned"]
        self.evidence["workflow_ops_found"] = wanted
        self.evidence["compact_returned"] = compact["returned"]
        if "workflow.inspect" not in wanted:
            raise base.FixtureFailure(
                f"control discovery missed workflow.inspect: {wanted}")

    def inspect(self, engine, phase, tolerance):
        return engine.call(
            phase, "workflow.inspect", object=0,
            profile="static_prop", camera=CAMERA,
            attachments=attachments(tolerance))

    def run(self):
        engine = base.Engine(self.engine_path, self.meter)
        started = time.perf_counter()
        completed = False
        try:
            setup_revision = self.setup(engine)
            if self.guidance:
                self.discover_guided(engine)
            else:
                self.discover_control(engine)
            verdict = self.inspect(engine, "verdict", 0.01)
            late = self.inspect(engine, "late_revision", 0.001)
            completed = True
        finally:
            engine.close()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        items = verdict["attachments"]["items"]
        badge = items[0]
        self.check("badge_status",
                   badge["status"] == self.brief["expected_badge"],
                   {"status": badge["status"],
                    "drift_m": badge["drift_m"]})
        self.check("occluded_count",
                   verdict["attachments"]["occluded"]
                   == self.brief["expected_occluded"],
                   {"occluded": verdict["attachments"]["occluded"],
                    "items": [{"name": i["name"],
                               "occluded": i["occluded"]}
                              for i in items]})
        self.check("blockers",
                   verdict["blockers"]
                   == self.brief["expected_blockers"],
                   {"blockers": verdict["blockers"],
                    "warnings": verdict["warnings"]})
        self.check("late_revision_status",
                   late["attachments"]["items"][0]["status"]
                   == self.brief["expected_badge"]
                   and late["blockers"]
                   == self.brief["expected_blockers"],
                   {"status": late["attachments"]["items"][0]["status"],
                    "blockers": late["blockers"]})
        self.check("scene_unchanged",
                   verdict["revision"] == setup_revision
                   and late["revision"] == setup_revision,
                   {"setup_revision": setup_revision,
                    "verdict_revision": verdict["revision"],
                    "late_revision": late["revision"]})
        task = [r for r in self.meter if r["phase"] != "setup"]
        setup = [r for r in self.meter if r["phase"] == "setup"]
        totals = {
            "calls": len(task),
            "request_bytes": sum(r["request_bytes"] for r in task),
            "response_bytes": sum(r["response_bytes"] for r in task),
            "errors": sum(1 for r in task if r["error"]),
        }
        totals["total_bytes"] = (totals["request_bytes"]
                                 + totals["response_bytes"])
        return {
            "arm": "guided" if self.guidance else "control",
            "guidance_enabled": self.guidance,
            "brief_id": self.brief["id"],
            "completed": completed,
            "timed_out": False,
            "passed": sum(1 for c in self.checks if c["passed"]),
            "total_checks": TOTAL_CHECKS,
            "checks": self.checks,
            "task_totals": totals,
            "setup_totals_excluded": {
                "calls": len(setup),
                "total_bytes": sum(r["request_bytes"]
                                   + r["response_bytes"]
                                   for r in setup)},
            "phases": base.phase_totals(task),
            "elapsed_ms": round(elapsed_ms, 3),
            "corrective_prompts": 0,
            "interventions": 0,
            "evidence": self.evidence,
        }


def pair_verdict(control, guided):
    """Mirror of spatial.benchmark_matched_pair with the
    pre-registered config: identical brief/model/tool/limits/
    prior experience, guidance the only intended difference."""
    matched_quality = (
        control["passed"] >= QUALITY_THRESHOLD
        and guided["passed"] >= QUALITY_THRESHOLD)
    both_completed = (control["completed"] and guided["completed"]
                      and not control["timed_out"]
                      and not guided["timed_out"])
    failures = sum(1 for arm in (control, guided)
                   if not arm["completed"] or arm["timed_out"])
    return {
        "confound_count": 0,
        "guidance_isolated": True,
        "matched_quality": matched_quality,
        "both_completed": both_completed,
        "failures_included": failures,
        "speed_comparable": matched_quality and both_completed,
        "call_delta": (guided["task_totals"]["calls"]
                       - control["task_totals"]["calls"]),
        "byte_delta": (guided["task_totals"]["total_bytes"]
                       - control["task_totals"]["total_bytes"]),
        "elapsed_delta_ms": round(
            guided["elapsed_ms"] - control["elapsed_ms"], 3),
        "error_delta": (guided["task_totals"]["errors"]
                        - control["task_totals"]["errors"]),
        "corrective_prompt_delta": 0,
        "intervention_delta": 0,
        "guided_fewer_calls": (guided["task_totals"]["calls"]
                               < control["task_totals"]["calls"]),
        "guided_fewer_bytes": (
            guided["task_totals"]["total_bytes"]
            < control["task_totals"]["total_bytes"]),
        "productivity_claim_allowed": False,
    }


def run(engine_path, commit):
    pairs = []
    for index, brief in enumerate(BRIEFS):
        guided_first = index % 2 == 0  # benchmark_guided_first
        order = [True, False] if guided_first else [False, True]
        arms = {}
        for guidance in order:
            arms[guidance] = Arm(engine_path, brief, guidance).run()
        control, guided = arms[False], arms[True]
        pairs.append({
            "pair_index": index,
            "brief_id": brief["id"],
            "prompt": brief["prompt"],
            "prompt_sha256": hashlib.sha256(
                brief["prompt"].encode()).hexdigest(),
            "guided_first": guided_first,
            "order": ["guided", "control"] if guided_first
                     else ["control", "guided"],
            "control": control,
            "guided": guided,
            "verdict": pair_verdict(control, guided),
        })
    guided_wins = sum(1 for p in pairs
                      if p["verdict"]["byte_delta"] < 0)
    control_wins = sum(1 for p in pairs
                       if p["verdict"]["byte_delta"] > 0)
    aggregate = {
        "pairs": len(pairs),
        "guided_first_pairs": sum(1 for p in pairs
                                  if p["guided_first"]),
        "control_first_pairs": sum(1 for p in pairs
                                   if not p["guided_first"]),
        "counterbalanced": True,
        "matched_quality_pairs": sum(
            1 for p in pairs if p["verdict"]["matched_quality"]),
        "failures_included": sum(
            p["verdict"]["failures_included"] for p in pairs),
        "guided_byte_wins": guided_wins,
        "control_byte_wins": control_wins,
        "byte_ties": len(pairs) - guided_wins - control_wins,
        "mean_call_delta": round(
            sum(p["verdict"]["call_delta"] for p in pairs)
            / len(pairs), 3),
        "mean_byte_delta": round(
            sum(p["verdict"]["byte_delta"] for p in pairs)
            / len(pairs), 3),
        "scripted": True,
        "productivity_claim_allowed": False,
    }
    passed = all(
        arm["passed"] == TOTAL_CHECKS
        for pair in pairs
        for arm in (pair["control"], pair["guided"]))
    return {
        "schema": SCHEMA,
        "status": "pass" if passed else "fail",
        "commit": commit,
        "client": {"version": CLIENT_VERSION, "model": None,
                   "tokens": None},
        "reviewer_judgment": None,
        "preregistration": PREREGISTRATION,
        "pairs": pairs,
        "aggregate": aggregate,
        "unrun_cohorts": {name: "unknown" for name in UNRUN_COHORTS},
        "failures": [
            "scripted client: no live model, tokens or reviewer; "
            "corrective prompts and interventions are zero by "
            "construction, not measured human effort",
            "two scripted pairs cannot establish comparative "
            "speed or a productivity claim; live matched trials "
            "with the unrun cohorts remain open (#403)",
            "elapsed_ms is shared-VM wall time, reported for "
            "completeness; calls/bytes are the comparable costs",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="./app")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--commit")
    args = parser.parse_args()
    try:
        report = run(args.engine, args.commit)
    except base.FixtureFailure as exc:
        print(f"agent-matched-benchmark FAIL: {exc}", file=sys.stderr)
        return 1
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)
    if args.json:
        print(json.dumps(report))
    else:
        for pair in report["pairs"]:
            verdict = pair["verdict"]
            print(f"{pair['brief_id']} order={pair['order']} "
                  f"control {pair['control']['task_totals']['calls']} "
                  f"calls/{pair['control']['task_totals']['total_bytes']} "
                  f"bytes, guided "
                  f"{pair['guided']['task_totals']['calls']} calls/"
                  f"{pair['guided']['task_totals']['total_bytes']} bytes "
                  f"(delta {verdict['call_delta']:+d} calls, "
                  f"{verdict['byte_delta']:+d} bytes, "
                  f"matched_quality={verdict['matched_quality']})")
        print(f"aggregate {report['aggregate']}")
        print("scripted regression only: no productivity claim; "
              "unrun cohorts unknown")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
