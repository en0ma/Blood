# `blood check` / `blood build` memory: measured profile and wrapper

## Measured (Blood v0.0.22, 384 source files / ~254k lines, 4-core Linux x86_64)

Peak RSS and wall time on this checkout:

### `blood check` (384 files, 10,462 roots)

| Scenario | Peak RSS | Wall | Notes |
| --- | ---: | ---: | --- |
| Cold, default (4 cores) | 968.8–1,032.2 MiB | 26.3–27.6 s | `stage` +284 MiB (315 MiB), `dispatch` +586 MiB (969 MiB) |
| Cold, `BLOOD_JOBS=2` | 1,065.7 MiB | 33.6 s | `stage` +280 MiB, `dispatch` +702 MiB |
| Cold, `BLOOD_JOBS=1` | 883.5 MiB | 66.7 s | `stage` +183 MiB, `dispatch` +610 MiB |
| Warm, unchanged | 21.7 MiB | 9.7 ms | Cache hit |
| Seeded by copy, identical tree | ~36 MiB | 0.05 s | Prior measurement |
| Seeded, one leaf file changed | ~524 MiB | 1.5 s | Prior measurement |
| Seeded, type error injected | ~485 MiB, rejected | 2.4 s | Prior measurement |
| **Cold, Blood v0.0.30** (4 cores) | **866.1 MiB** (-10.6%) | **15.3 s** (-1.8×) | `access` CPU 45.6 s → 22.1 s (-2.1×)* |

*\*On v0.0.30 (`BLOOD_TOOLCHAIN=local`), `blood check --all-errors` reported one direct ownership error (`interchange.blood:1051`, `return candidate`), with 666 dependent roots failing transitively.*

`dispatch` is **not** store loading: `blood check --self-profile` shows it is the full query/ownership check wave (`access`: 45.6 s CPU across 10,840 passes, `check`: 17.2 s across 10,694 passes, `contract`: 0.9 s across 16,438 passes, 31,388 producers, 6,623 retries). Even with `BLOOD_JOBS=1`, `dispatch` still adds +610 MiB.

### `blood build` (180 prod files / 190k lines / 6,553 roots)

| Scenario | Peak RSS | Wall | `emit.scan` | `lib_llvm` | Shards | Binary |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Default (release, 4 cores, 0/277 hits) | 1,777.5 MiB | 219.1 s | 80.3 s | 88.8 s | 277 | 12 MiB |
| Default (release, `BLOOD_JOBS=1`, 277/0 hits) | 1,593.4 MiB | 154.9 s | 83.1 s | 0 s (cached) | 277 | 12 MiB |
| **`--dev` (4 cores, 0/166 hits)** | **1,355.4 MiB** (-23.7%) | **50.7 s** (-4.3×) | **0.57 s** (-140×) | **10.8 s** (-8.2×) | 166 | 27 MiB |
| `--dev` (`BLOOD_JOBS=1`, 166/0 hits) | 1,263.0 MiB | 64.2 s | 1.9 s | 0 s (cached) | 166 | 27 MiB |
| Warm, unchanged | 62.9 MiB | 0.17 s | 0 s | 0 s | — | 12 MiB |

Phase waterfall for default `blood build` (release, 4 cores):
1. `stage`: +239 MiB → 270 MiB (0.7 s)
2. `dispatch` (prod query wave): +631 MiB → 982 MiB (23.9 s; `access` 28.7 s, 38,113 producers)
3. `close`: +399 MiB → 1.2 GiB (3.2 s; 42,007 reads, 4.2 MB link plan)
4. `release_for_emit`: -643 MiB (drops to ~689 MiB)
5. `emit`: spikes +845 MiB to **1,755–1,778 MiB** (`scan` 80.3 s across 9,380 units is single-threaded — 83.1 s at `BLOOD_JOBS=1`; `lib_llvm` holds ~1.78 GiB flat across 277 shards)
6. `link` (`clang-18`): 37 MiB child RSS (1.6 s)

Default `blood build` runs **release mode** (`scan-table.v19.release`). Passing `--dev` cuts build peak RSS by **422 MiB (-23.7%)** and wall time by **4.3×** with no toolchain change.

## Why repo-internal file splitting does not help

All 383 engine/test files share a single namespace (`spatial`: 809 structs, 6,691 prod fns, 2,035 tests, 59,168 string literals, 13,709 `.clone()` calls; `protocol.blood` alone has 25,817 lines and 20,234 string literals, including `operation_registry` at 3,545 lines). Splitting files inside `spatial` keeps the same root/unit count, so cold RSS does not drop (PR #645 measured cold check 1,101 → 1,043 MB, cold build 1,859 → 2,012 MB). Test files are also only ~12% of check RSS because `blood build` over prod-only files still peaks at 982 MiB in `dispatch`.

## Disk cache layout and duplication

After `check` + `build` on v0.0.22, `.blood/store-main/` is ~582 MB:
- `k2/` (~41 MB): `objects` (22 MB) + immutable `backing` (18 MB, hardlinked to `std-store`)
- `k2-cache/` (~148 MB from `blood check`): `memo.a` (57 MB), `intern.a` (13 MB), `presentations-v2/` (18 MB), `std/` (46 MB immutable packs)
- `k2-cache/build/` (~181 MB separate cache from `blood build`): `memo.a` (95 MB), `intern.a` (15 MB), `close-cache/` (28 MB), `cursor/` (36 MB), `std/` (46 MB)
- `k2-objects/` (~213 MB from `blood build`): 277 `.o` files (32.4 MB) + 219 `.k2g` glue files (**169.1 MB**)

`blood check` and `blood build` maintain separate caches (`k2-cache/` vs `k2-cache/build/`), so running both checks all 180 prod files twice.

## False-green trap: do not share `--db`

`blood --db <other-checkout-cache> check` in a second clone warns `--db ... belongs to workspace <donor>; using its checkout root` and checks the **donor's** files, not this checkout's. Never share `--db` across clones.

Seeding by **copying** `.blood/` is safe: the checker revalidates this checkout's files against the seeded store. Verified: an injected type error is still rejected with `type_mismatch`.

## Wrapper: `tools/blood_check.py`

Always runs the real `blood check` or `blood build` on this checkout and preserves its exit code:

- `--verb check|build`: choose command (default `check`).
- `--seed-from DIR` / `$BLOOD_CHECK_SEED`: seed `.blood/` if absent. For `--verb check`, skips build-only `k2-objects/` and `k2-cache/build/` (~394 MB saved per copy). Immutable `std/*.pack` and `k2/backing` files are hardlinked when on the same filesystem (falling back to copy); mutable files are always copied.
- Serialization via flock (`$BLOOD_CHECK_LOCK`, default `/tmp/blood-check.lock`): cold checks and **all** builds serialize so parallel lanes do not multiply peak RSS. Seeding is retried after acquiring the lock.
- `--publish-to DIR` / `$BLOOD_CHECK_PUBLISH`: atomically publish `.blood/` after a successful run.
- Reports verb, exit code, wall time, and peak child RSS to stderr.

Typical parallel-lane use:

```sh
export BLOOD_CHECK_SEED=~/blood-cache-donor
export BLOOD_CHECK_PUBLISH=~/blood-cache-donor
python3 tools/blood_check.py
python3 tools/blood_check.py --verb build -- --dev
```

## Limits and next levers

- **Toolchain upgrade (`v0.0.22` → `v0.0.30`)**: Upstream releases after v0.0.22 landed `TypeMemo` reuse (`#8148`), batched `Access` demands (`#8367`), `UnitRef` drops after `close` (`#11437`), predecoded emit-wave frees (`#11882`/`#11902`), idle DAG program retirement (`#13419`), `malloc_trim(0)` at DAG wave boundaries (`#13463`), per-package head scoping (`#13072`/`#13370`), and RAM-aware `BLOOD_JOBS`. Note that v0.0.23+ moved default stores out of `<repo>/.blood/` to `<cache>/v1/ws/<key>/`, so CI caching must set `BLOOD_DB` or update its cache path when upgrading.
- **Package decomposition (after v0.0.29+)**: Once on a toolchain with per-package head scoping, splitting `spatial` into separate workspace packages (rather than files in the same namespace) lets `check`/`build` load only the changed package's dependency closure.
- **CI cache bloat**: CI run `53090097615` restored a ~1.29 GB compressed `.blood/` archive; keep donors pruned and delete lane `.blood/` directories after landing.
