#!/usr/bin/env python3
"""Memory-aware `blood check`/`blood build` wrapper.

Measured on this repo (385 .blood files, ~254k lines, Blood v0.0.22):
  cold check (no .blood cache): ~1.04 GB peak RSS, ~36 s
  cached check:                  ~22-36 MB peak RSS, <1 s
  one-file change, seeded cache: ~0.52 GB peak RSS, ~1.5 s

Six parallel lanes cold-checking at once therefore need ~6 GB before
tests/builds/renders -- the root cause of shared-VM OOMs and timeouts.

This wrapper never weakens the check: it always runs the real
`blood check` against *this* checkout and preserves its exit code.
It only avoids redundant cold work:

1. Seed by copy: if `.blood/` is absent and a donor cache is given
   (--seed-from DIR or $BLOOD_CHECK_SEED, a checkout or its .blood
   dir), copy it in first. The checker still revalidates every file
   in this checkout against the seeded store (a type error injected
   after seeding is still rejected; see docs/check-memory.md).
   Never use `blood --db <other-checkout>` for this: the toolchain
   then checks the donor's checkout root, a false green.
2. Serialize cold checks: when `.blood/` is absent, take an flock
   ($BLOOD_CHECK_LOCK, default /tmp/blood-check.lock) so parallel
   lanes cold-check one at a time instead of multiplying peak RSS.
   After acquiring the lock, seeding is retried, so waiters can
   pick up a cache published by the lane that ran first.
3. Publish: --publish-to DIR (or $BLOOD_CHECK_PUBLISH) copies this
   checkout's .blood cache there after a successful check, for the
   next lane to seed from. Publishing is copy-to-temp + rename.
4. Report: peak child RSS and wall time go to stderr, so a cold
   check is visible instead of mysterious.

Usage:
  python3 tools/blood_check.py [--verb check|build]
                               [--seed-from DIR] [--publish-to DIR]
                               [--blood PATH] [--] [blood args...]

`--verb build` applies the same seed/serialize/publish discipline to
`blood build` (cold ~1.86 GB peak RSS, ~309 s measured 2027-01-01;
test files are already in their own batch that builds skip, so that
peak is production code plus toolchain store loading). Builds always
serialize, cached or not: four parallel cold builds need ~7.4 GB.
Environment: BLOOD_BIN, BLOOD_CHECK_SEED, BLOOD_CHECK_PUBLISH,
             BLOOD_CHECK_LOCK.
"""

import argparse
import fcntl
import os
import resource
import shutil
import subprocess
import sys
import time


def find_blood(explicit=None):
    candidates = [explicit, os.environ.get("BLOOD_BIN"), shutil.which("blood")]
    for cand in candidates:
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def donor_cache(seed_from):
    """Return the .blood dir inside a donor checkout, or seed_from itself."""
    if not seed_from:
        return None
    nested = os.path.join(seed_from, ".blood")
    if os.path.isdir(nested):
        return nested
    if os.path.isdir(seed_from) and os.path.basename(
        os.path.normpath(seed_from)
    ) == ".blood":
        return seed_from
    return None


def seed_cache(checkout, seed_from):
    """Copy a donor .blood cache into checkout if it has none.

    Returns True if seeded. Never overwrites an existing cache.
    """
    target = os.path.join(checkout, ".blood")
    if os.path.exists(target):
        return False
    donor = donor_cache(seed_from)
    if donor is None or os.path.abspath(donor) == os.path.abspath(target):
        return False
    tmp = target + ".seed-tmp-%d" % os.getpid()
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(donor, tmp)
    try:
        os.rename(tmp, target)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
        return os.path.exists(target)
    return True


def publish_cache(checkout, publish_to):
    """Publish checkout's .blood cache to publish_to/.blood atomically."""
    source = os.path.join(checkout, ".blood")
    if not publish_to or not os.path.isdir(source):
        return False
    os.makedirs(publish_to, exist_ok=True)
    target = os.path.join(publish_to, ".blood")
    if os.path.abspath(source) == os.path.abspath(target):
        return False
    tmp = os.path.join(publish_to, ".blood.publish-tmp-%d" % os.getpid())
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(source, tmp)
    old = os.path.join(publish_to, ".blood.old-%d" % os.getpid())
    shutil.rmtree(old, ignore_errors=True)
    if os.path.exists(target):
        os.rename(target, old)
    os.rename(tmp, target)
    shutil.rmtree(old, ignore_errors=True)
    return True


def run_check(blood, checkout, extra_args, verb="check"):
    start = time.time()
    proc = subprocess.run([blood, verb] + extra_args, cwd=checkout)
    wall = time.time() - start
    peak_mb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024.0
    print(
        "blood_check: exit=%d wall=%.2fs peak_child_rss=%.1fMB"
        % (proc.returncode, wall, peak_mb),
        file=sys.stderr,
    )
    return proc.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--verb", choices=["check", "build"], default="check")
    parser.add_argument("--seed-from", default=os.environ.get("BLOOD_CHECK_SEED"))
    parser.add_argument(
        "--publish-to", default=os.environ.get("BLOOD_CHECK_PUBLISH")
    )
    parser.add_argument("--blood", default=None)
    parser.add_argument("--checkout", default=os.getcwd())
    parser.add_argument(
        "--no-serialize",
        action="store_true",
        help="do not flock cold checks (peak RSS multiplies per lane)",
    )
    parser.add_argument("check_args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    extra = args.check_args[1:] if args.check_args[:1] == ["--"] else args.check_args

    blood = find_blood(args.blood)
    if blood is None:
        print("blood_check: no blood binary found (set BLOOD_BIN)", file=sys.stderr)
        return 2
    checkout = os.path.abspath(args.checkout)
    cold = not os.path.exists(os.path.join(checkout, ".blood"))

    lock_file = None
    if (cold or args.verb == "build") and not args.no_serialize:
        lock_path = os.environ.get("BLOOD_CHECK_LOCK", "/tmp/blood-check.lock")
        lock_file = open(lock_path, "w")
        print("blood_check: waiting for %s lock" % args.verb, file=sys.stderr)
        fcntl.flock(lock_file, fcntl.LOCK_EX)
    try:
        if seed_cache(checkout, args.seed_from):
            print("blood_check: seeded .blood cache by copy", file=sys.stderr)
            cold = False
        if cold:
            print(
                "blood_check: WARNING cold %s, expect ~%s peak RSS"
                % (args.verb, "1.9GB" if args.verb == "build" else "1GB"),
                file=sys.stderr,
            )
        code = run_check(blood, checkout, extra, verb=args.verb)
        if code == 0 and publish_cache(checkout, args.publish_to):
            print("blood_check: published .blood cache", file=sys.stderr)
        return code
    finally:
        if lock_file is not None:
            fcntl.flock(lock_file, fcntl.LOCK_UN)
            lock_file.close()


if __name__ == "__main__":
    sys.exit(main())
