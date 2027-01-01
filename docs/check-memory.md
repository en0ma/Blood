# `blood check` memory: measured profile and the seeded/serialized wrapper

## Measured (Blood v0.0.22, 385 `.blood` files, ~254k lines)

Peak child RSS (`ru_maxrss`) and wall time, this checkout:

| Scenario | Peak RSS | Wall |
| --- | ---: | ---: |
| Cold check, no `.blood/` cache | ~1.04 GB | ~36 s |
| Cached check, unchanged | ~22 MB | 0.25 s |
| Seeded by copying a sibling clone's `.blood/`, identical tree | ~36 MB | 0.05 s |
| Seeded, one leaf file changed (literal) | ~524 MB | 1.5 s |
| Seeded, type error injected in changed file | ~485 MB, rejected | 2.4 s |
| Scoped cold `blood check protocol.blood` | ~715 MB | 19.5 s |

`blood check --self-profile` attributes the cold peak: the `stage`
phase adds ~283 MB and `dispatch` adds ~683 MB (loading the store);
the check stage itself is ~31 s of the ~35 s wall. The memory is in
the pinned toolchain's store loading, not in any one engine module:
`protocol.blood` is the largest file (25.8k lines) but a scoped cold
check of it alone still peaks at ~715 MB, so splitting modules would
not fix cold-check memory. Test files are 204 of 385 files / 64k of
254k lines; excluding them would weaken the check and is not done.

Six parallel lanes cold-checking at once need ~6 GB before
tests/builds/renders on a 7.8 GB VM -- the root cause of the shared-VM
OOMs and load timeouts seen across parallel workstreams.

## False-green trap: do not share `--db`

`blood --db <other-checkout-cache> check` in a second clone returns
in 0.01 s at 22 MB -- because it warns `--db ... belongs to workspace
<donor>; using its checkout root` and checks the **donor's** files,
not this checkout's. That is a false green and must never be used to
"share" the cache between clones.

Seeding by **copying** `.blood/` is different and safe: the checker
revalidates this checkout's files against the seeded store. Verified:
after seeding, an injected type error
(`fn probe() -> i64 { return "nope"; }`) is rejected with
`type_mismatch`, and a one-file literal change rechecks at ~524 MB
instead of ~1.04 GB cold.

## Wrapper: `tools/blood_check.py`

Always runs the real `blood check` on this checkout and preserves its
exit code; it only avoids redundant cold work:

- `--seed-from DIR` / `$BLOOD_CHECK_SEED`: copy a donor checkout's
  `.blood/` in first, only if this checkout has none.
- Cold checks take an flock (`$BLOOD_CHECK_LOCK`, default
  `/tmp/blood-check.lock`) so parallel lanes serialize instead of
  multiplying peak RSS; seeding is retried after the lock is acquired.
- `--publish-to DIR` / `$BLOOD_CHECK_PUBLISH`: after a successful
  check, publish this `.blood/` (copy-to-temp + rename) for the next
  lane to seed from.
- Peak child RSS and wall time are reported to stderr; a cold check
  prints a warning first.

Typical parallel-lane use:

```sh
export BLOOD_CHECK_SEED=~/blood-cache-donor
export BLOOD_CHECK_PUBLISH=~/blood-cache-donor
python3 tools/blood_check.py
```

## Limits

- The cold peak itself (~1.04 GB) is toolchain store loading; this
  repo cannot reduce it without a toolchain change. The wrapper
  ensures it is paid once, serialized, and then reused by copy.
- A seeded cache is ~188 MB on disk; publish/seed copies cost disk
  I/O, still far cheaper than a cold check. Delete lane `.blood/`
  caches after landing as before; keep at most one donor.
- CI still cold-checks (`.github/workflows/ci.yml`); caching `.blood/`
  between CI runs would need a workflow change, which the GitHub App
  used here cannot push (no `workflows` permission).

## Repo structure experiment (2027-01-01): splitting monoliths

`protocol.blood` (25,817 lines) split into `protocol.blood` +
`protocol2..5.blood` (~5.1k each), `scene.blood` (9,141) into
`scene.blood` + `scene2..3.blood` (~3.0k each), `main.blood` (7,028)
into `main.blood` + `main2.blood`. Same namespaces, declarations moved
verbatim at top-level boundaries; no API or behaviour change. Largest
file is now `protocol.blood` at ~5.2k lines.

Measured cold (no `.blood/`), same VM, Blood v0.0.22:

| Scenario | Peak RSS | Wall |
| --- | ---: | ---: |
| Cold check, before split (385 files) | ~1,101 MB | ~38 s |
| Cold check, after split (392 files) | ~1,043 MB | ~36 s |
| Cold check, test files removed (181 files, experiment only) | ~977 MB | ~25 s |
| Cold build, before split | ~1,859 MB | ~309 s |
| Cold build, after split | ~2,012 MB | ~314 s |

Honest read: splitting is maintainability, not a memory fix — the
~60 MB delta is within run-to-run noise, and even deleting all 204
test files (64k lines) only saves ~124 MB of check peak. Test files
are already in their own batch that `blood build` skips (Blood guide:
packages), so the 1.86 GB build peak is production code (181 files,
~190k lines) plus toolchain store loading. The cold peak is
toolchain-bound; this repo's levers are seeding/serializing (above)
and keeping files small enough that a seeded one-file recheck stays
cheap.

`tools/blood_check.py --verb build` now applies the same
seed/serialize/publish discipline to builds, and builds always
serialize: four parallel cold builds would need ~7.4 GB on a 7.8 GB
VM. Upstream fix (incremental/lazy store loading) belongs to
anomalyco/blood; we do not own the toolchain.
