#!/usr/bin/env python3
"""Memory-aware `blood check` / `blood build` wrapper.

Measured on this repo (384 source files, ~254k lines, Blood v0.0.22):
  cold check (no .blood cache):     ~0.97-1.03 GB peak RSS, ~26-28 s
  cached check:                     ~22 MB peak RSS, <1 s
  cold build (default release):     ~1.78 GB peak RSS, ~219 s
  cold build --dev:                 ~1.36 GB peak RSS, ~51 s
  warm build (unchanged):           ~63 MB peak RSS, <1 s

Parallel cold checks (~1 GB each) and builds (~1.36-1.78 GB each)
multiply peak RSS and trigger shared-VM OOMs and load timeouts.

This wrapper never weakens the check: it always runs the real
`blood check` or `blood build` against *this* checkout and preserves
its exit code. It only avoids redundant cold work and copy bloat:

1. Seed by copy (lean for check): if `.blood/` is absent and a donor
   cache is given (--seed-from DIR or $BLOOD_CHECK_SEED, a checkout
   or its .blood dir), copy it in first. For `--verb check`, skip
   build-only directories (`k2-objects/` and `k2-cache/build/`,
   ~394 MB after a release build). Immutable std/backing pack files
   are hardlinked when on the same filesystem (falling back to copy);
   mutable store files are always copied. Never use
   `blood --db <other-checkout>`: the toolchain then checks the
   donor's checkout root, a false green.
2. Serialize cold checks and all builds: when `.blood/` is absent
   or `--verb build` is used, take an flock ($BLOOD_CHECK_LOCK,
   default /tmp/blood-check.lock) so parallel lanes do not multiply
   peak RSS. After acquiring the lock, seeding is retried so waiters
   can pick up a cache published by the lane that ran first.
3. Publish: --publish-to DIR (or $BLOOD_CHECK_PUBLISH) copies this
   checkout's .blood cache there atomically after a successful run
   for the next lane to seed from.
4. Report: peak child RSS and wall time go to stderr.

Usage:
  python3 tools/blood_check.py [--verb check|build]
                               [--seed-from DIR] [--publish-to DIR]
                               [--blood PATH] [--] [blood args...]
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


# Directories inside .blood/<store>/ that are only used by `blood build`
# (object files, .k2g shard glue, release scan tables, build memo cache).
CHECK_SKIP_REL_DIRS = (
    "k2-objects",
    os.path.join("k2-cache", "build"),
)


def _is_immutable_pack(rel_parts, filename):
    """Return True for read-only toolchain packs safe to hardlink across lanes."""
    if filename == "backing" and "k2" in rel_parts:
        return True
    if filename.endswith(".pack") and "std" in rel_parts:
        return True
    return False


def _should_skip_dir(rel_path, skip_rel_dirs):
    if not skip_rel_dirs:
        return False
    norm = os.path.normpath(rel_path)
    parts = norm.split(os.sep)
    # Match both directly under .blood/ and under .blood/<store>/
    for skip in skip_rel_dirs:
        skip_parts = os.path.normpath(skip).split(os.sep)
        n = len(skip_parts)
        if len(parts) >= n and parts[-n:] == skip_parts:
            return True
    return False


def _copy_store_tree(src, dst, skip_rel_dirs=()):
    """Copy a .blood cache tree, optionally skipping build-only subdirs.

    Immutable std/*.pack and k2/backing files are hardlinked when possible
    (falling back to shutil.copy2 across filesystems); mutable files are
    always copied so parallel lanes never mutate each other's store.
    """
    os.makedirs(dst, exist_ok=True)
    for root, dirs, files in os.walk(src):
        rel_root = os.path.relpath(root, src)
        rel_root = "" if rel_root == "." else rel_root
        dirs[:] = [
            d
            for d in dirs
            if not _should_skip_dir(
                os.path.join(rel_root, d) if rel_root else d, skip_rel_dirs
            )
        ]
        target_root = os.path.join(dst, rel_root) if rel_root else dst
        os.makedirs(target_root, exist_ok=True)
        rel_parts = rel_root.split(os.sep) if rel_root else []
        for name in files:
            src_file = os.path.join(root, name)
            dst_file = os.path.join(target_root, name)
            if os.path.islink(src_file):
                os.symlink(os.readlink(src_file), dst_file)
            elif _is_immutable_pack(rel_parts, name):
                try:
                    os.link(src_file, dst_file)
                except OSError:
                    shutil.copy2(src_file, dst_file)
            else:
                shutil.copy2(src_file, dst_file)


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


def seed_cache(checkout, seed_from, verb="check"):
    """Copy a donor .blood cache into checkout if it has none.

    For `verb == "check"`, skips build-only `k2-objects/` and
    `k2-cache/build/` directories. Returns True if seeded.
    Never overwrites an existing cache.
    """
    target = os.path.join(checkout, ".blood")
    if os.path.exists(target):
        return False
    donor = donor_cache(seed_from)
    if donor is None or os.path.abspath(donor) == os.path.abspath(target):
        return False
    tmp = target + ".seed-tmp-%d" % os.getpid()
    shutil.rmtree(tmp, ignore_errors=True)
    skip = CHECK_SKIP_REL_DIRS if verb == "check" else ()
    _copy_store_tree(donor, tmp, skip_rel_dirs=skip)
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
    _copy_store_tree(source, tmp)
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
        "blood_check: verb=%s exit=%d wall=%.2fs peak_child_rss=%.1fMB"
        % (verb, proc.returncode, wall, peak_mb),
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
        help="do not flock cold checks/builds (peak RSS multiplies per lane)",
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
        if seed_cache(checkout, args.seed_from, verb=args.verb):
            print("blood_check: seeded .blood cache (%s)" % args.verb, file=sys.stderr)
            cold = False
        if cold:
            expected = "1.8GB (or ~1.36GB with --dev)" if args.verb == "build" else "1GB"
            print(
                "blood_check: WARNING cold %s, expect ~%s peak RSS"
                % (args.verb, expected),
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
