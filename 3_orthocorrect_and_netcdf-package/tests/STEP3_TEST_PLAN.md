# Step 3 — Test Suite Reference

What the tests have established, why they are shaped this way, and what they do not cover.
**How to run them**: `tests/README.md`.

⚠️ **The tools are verified; Step 3 is not.** Reproducing a known-good answer proves the instrument
works. Step 3 is *likely sound, not proven* — only 2025 exercised, all checks automated.

---

## The rule

**Regression on a delivered year = all three tests** (pixel-perfect, encoding, `validate_netcdf.py`).
**A new season = encoding + `validate_netcdf.py`.**

| Test | Blind to |
|---|---|
| pixel-perfect | **encoding** — `assert_identical()` ignores it |
| encoding | values |
| `validate_netcdf.py` | **anything added** — it iterates its spec, never the file |

**Library upgrades, not code edits, are the live threat.** In 2025 one silently changed a fill
value; pixel-perfect passed and NSIDC flagged the delivery. A library that *adds* a variable or
attribute (e.g. netCDF4's `_NCProperties`) would pass the validator — only encoding mode sees it.

Both passing on the same files cannot prove whether encoding mode and the validator are redundant —
only a disagreement would. An "unexpected additions" check in the validator would close the gap, but
that is new tooling and out of scope.

---

## Known-good results

Baseline: the 2025 delivery (NSIDC, April 19, 2026) — path in `BASELINES` in `compare_netcdf.py`.

| Run | validate | pixel-perfect | encoding |
|---|---|---|---|
| First full-domain rerun | 184 \| 0 | 184 \| 0 \| 0 | — |
| Tracked-tool verification | exit 0 | exit 0 | — |
| Independent rerun, all modes | 184 \| 0 | 184 \| 0 \| 0 | 184 \| 0 \| 0 |

**`Skipped 0` is load-bearing**: every file was compared, which rules out testing stale output after
a silent skip. Encoding mode's three historical false positives (NaN≠NaN, a hardcoded units string,
the `data_acknowledgement` year) did not recur.

---

## Failure modes are proven

All on HPC against the real delivery, exit codes captured:

| Check | Expected | Result |
|---|---|---|
| validate, fresh run | exit 0 | ✅ |
| pixel-perfect, fresh run | exit 0 | ✅ |
| nonexistent baseline | exit 2 | ✅ |
| constructed mismatch, pixel-perfect | exit 1 | ✅ |
| constructed mismatch, `structure` | exit 1 | ✅ |
| validator on that fixture | exit 0 | ✅ |

**Shown both ways.** `001_Alison` holding `002_Anoritup`'s data: pixel-perfect fails it, the
validator passes it. Mirror case (synthetic): correct values with `float64` datetimes pass
pixel-perfect and fail the validator — the actual April 2026 bug.

> ⚠️ An early exit-2 attempt ran on a cleared scratchpad and exited 0 for the trivial reason. **An
> exit code alone is not evidence — check the run compared what you think it did.**

---

## Why not the `qaqc/Step3/` prototype

Two defects, reproduced before being fixed:

1. **No exit code on comparison failure** — exited 0 whether `Failed` was 0 or 184.
2. **`--mode structure` counted a failure as a success** — and `structure` is the default.

On a missing baseline it printed 184 "skipped" lines and exited 0 — indistinguishable from a clean
run. The tracked copy prints `COULD NOT CHECK` with both paths and exits 2. `validate_netcdf.py` had
no defect. ⛔ **Do not use or edit the `qaqc/` copies** — they hold the original evidence.

---

## Not covered

| Risk | Covered? |
|---|---|
| Silent skip — occupied `WD`, nothing written, exit 0 | ❌ |
| Path misconfiguration in `lib/config.py` — the #1 failure cause | ❌ |
| Step 2 input availability | ❌ |
| Run completeness (attempted vs delivered vs errored) | ❌ by hand |
| Graceful degradation (4b failure → valid S2-only output) | ⚠️ implicitly via validate |
| NSIDC format conformance | ✅ validate + encoding |
| Regression vs a delivered baseline | ✅ all three |

Step 3's biggest risks are **pre-flight** — they occur before any science, on a ~4 h × 90-core run.

## Out of scope

- Changes to Step 3 processing code
- Pre-flight checks (config paths, `WD`-empty guard, Step 2 inputs)
- Run-completeness reconciler
- Anything in `qaqc/`
- New-season tooling — none needed (encoding + validate)
