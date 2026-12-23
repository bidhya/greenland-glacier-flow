# Step 1 Tests

Git-tracked tests for Step 1 (download, merge, clip). These travel with the code they test.

---

## Start here

Two kinds of test:

- **Pixel-perfect** — `compare_raster.py`. Same dates, against old output we already have. Proves a code or environment change did not alter the data.
- **Sanity** — everything else. Works on a new season.

**The template check is the most important Step 1 test.** Every scene is reprojected onto its region's template, and the workflow builds new templates each season rather than carrying them forward. Their pixel values differ year to year (Landsat's are random, Sentinel-2's come from a scene); everything else — width, height, grid origin, resolution, CRS — must match the previous season exactly. A 1-pixel shift has been seen occasionally. Easy to check, easy to fix: copy the old template.

| Tool | Answers | Kind |
|---|---|---|
| `check_templates.py` | does every region's template match last season's grid exactly? | sanity — **most important** |
| `compare_season.py` | does every scene keep last season's header, and are counts close? | sanity |
| `check_raster_sanity.py` | is every file well-formed (CRS, resolution, dtype, nodata, not empty/constant/duplicated)? | sanity |
| `check_output_structure.py` | did the run write every expected directory? | sanity |
| `check_environment.py` | is the conda environment the pinned one? | preflight |
| `check_job_generation.py` | does job generation still produce valid jobs? | preflight |
| `compare_raster.py` | is output bit-identical to old output for the same dates? | pixel-perfect |

### Exit codes — the same for all seven

| Code | Meaning |
|---|---|
| `0` | passed |
| `1` | **failed** — investigate |
| `2` | **could not check** — nothing found, or nothing to compare against. **Not a pass.** |

Always check the exit code, not just the output.

---

## New season checklist

For 2026 against 2025. Allocate, then change to the repo root:

```bash
srun --cpus-per-task=1 --mem=16gb -t 01:00:00 -p howat,batch --pty bash -i
```

```bash
cd ~/Github/greenland-glacier-flow
```

### 1. A few hours after the run starts — templates

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_templates.py sentinel2 --candidate /fs/project/howat.4-3/greenland_glacier_flow --year 2025; echo "EXIT=$?"
```

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_templates.py landsat --candidate /fs/project/howat.4-3/greenland_glacier_flow --year 2025; echo "EXIT=$?"
```

**Pass**: no `❌`. Exit `2` is expected — most templates are not created yet. On a `❌`, see *If a template does not match*.

### 2. After the run, and again after the January fill-in run

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_templates.py sentinel2 --candidate /fs/project/howat.4-3/greenland_glacier_flow --year 2025; echo "EXIT=$?"
```

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_templates.py landsat --candidate /fs/project/howat.4-3/greenland_glacier_flow --year 2025; echo "EXIT=$?"
```

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/compare_season.py sentinel2 --candidate /fs/project/howat.4-3/greenland_glacier_flow --year 2025; echo "EXIT=$?"
```

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/compare_season.py landsat --candidate /fs/project/howat.4-3/greenland_glacier_flow --year 2025; echo "EXIT=$?"
```

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_raster_sanity.py sentinel2 --candidate /fs/project/howat.4-3/greenland_glacier_flow; echo "EXIT=$?"
```

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_raster_sanity.py landsat --candidate /fs/project/howat.4-3/greenland_glacier_flow; echo "EXIT=$?"
```

**Pass**: all six exit `0`.

### Next year

Same commands. Pass the renamed previous-season tree as `--baseline` in place of `--year 2025`, or add it to `HPC_BASELINE_ROOTS` in `compare_raster.py` (and `qaqc/data_paths.yml`, which duplicates it). Always pass `--candidate` for production output — the default is the test tree.

---

## Why this folder exists

Step 1 testing used to live in `qaqc/Step1/`, which is **gitignored** — it never travelled with the repo, and had to be rsynced to HPC separately. `qaqc/` was a prototyping and proof-of-concept area, and it still holds prototypes, investigations, and superseded scripts alongside working ones.

**Anything in this folder is authoritative.** Where a script exists both here and in `qaqc/Step1/`, this copy is current and the `qaqc/` one is the older prototype.

`qaqc/` is **not** being deleted. That decision belongs to the project owner, at a much later date.

---

## `check_environment.py` — preflight environment check

Verifies the conda environment matches Step 1's pinned dependencies **before** a run. Environment drift is the failure mode that changes delivered data without changing a line of code.

Run it from the repository root:

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_environment.py; echo "EXIT=$?"
```

### Two tiers, and why

`environment.yml` pins only `python=3.13` and `gdal=3.10.3`. rioxarray, xarray, geopandas and numpy all **float** — a legitimate `conda env create` months from now may resolve them differently. Hard-failing on those would fire on an honest rebuild, and a check that cries wolf gets switched off.

| Tier | Packages | On mismatch |
|---|---|---|
| **Pinned** | Python `3.13.x`, GDAL `3.10.3`, rasterio `1.4.x` | ❌ **hard fail**, exit 1 |
| **Advisory** | rioxarray, xarray, geopandas, numpy | ⚠️ warn, exit 0 |

- rasterio is checked at **minor** level. The constraint is "not 1.5"; a 1.4.5 patch is not a reason to block production.
- GDAL is checked **exactly** — `environment.yml` says `gdal=3.10.3`, not a range.
- GDAL comes from `rasterio.__gdal_version__`, **not** `from osgeo import gdal`. Step 1 has zero `osgeo` imports and this keeps it that way.

### Why the GDAL pin matters

`gdal=3.10.3` is the **single point of protection** against a rasterio upgrade — there is no separate `rasterio<1.5` guard anywhere:

```
rasterio 1.4.4  requires libgdal-core >=3.10.3,<3.11
rasterio 1.5.0  requires libgdal-core >=3.13.2
```

Relax the GDAL pin and rasterio moves too, reopening the 1.5.0 compatibility work (CPLE warnings, bilinear vs cubic resampling). Step 1 output goes to NSIDC, so a silent resampling change is a delivery bug.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | pinned dependencies match (advisory drift may still be reported) |
| `1` | a pinned dependency drifted, or a required package is missing |

### Escape hatch

`--allow-version-drift` downgrades a hard failure to a loud warning, so deliberate experiments in a `glacier_velocity1` environment stay possible:

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_environment.py --allow-version-drift; echo "EXIT=$?"
```

**Not for production runs.** The default is the safe path, so you get it by accident rather than by discipline.

**Verified** against five scenarios — real environment, simulated GDAL drift, drift with the escape hatch, unimportable rasterio, and advisory-only drift. Evidence in `docs/STEP1_TEST_PLAN.md`.

---

## `check_job_generation.py` — smoke test

Generates job files for both satellites with `--dry-run true` and asserts the important lines are present. Seconds, downloads nothing, submits nothing.

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_job_generation.py; echo "EXIT=$?"
```

Catches config/argparse breakage before a production run — a renamed flag, a `config.ini` key that stopped resolving, a broken f-string in the job template. None of that surfaces until a job is submitted and fails hours later, or worse, runs on the wrong interpreter and *succeeds* with the wrong output.

**The activation guard is the line most worth protecting.** Job scripts have no `set -e`, and `eval "$(conda shell.bash hook)"` exits 0 even when broken — so a failed activation falls through to the ambient PATH and the job appears to succeed on the wrong Python. If the guard ever disappears from the template, this test fails.

**Both job builders are exercised.** `submit_satellite_job.py` has `create_bash_job` (local) and `create_slurm_job` (HPC), and only one runs on a given machine. `--execution-mode` forces each in turn, so 4 combinations are checked from either machine.

> ⚠️ **Redirection uses a temporary `--config`, not `--base-dir`.** In local execution mode the generator overrides `base_dir` with `config.ini`'s `local_base_dir`, so `--base-dir` alone does not redirect a local-mode run — it would write into the real output tree. Rewriting both keys in a temp config is the only way to redirect both modes. This is pre-existing generator behaviour and is **not** worked around anywhere else.

`--generator PATH` points the test at a modified generator, to check one before committing it. `--keep` retains the generated job files for inspection.

| Code | Meaning |
|---|---|
| `0` | all 4 job files generated with expected content |
| `1` | a job file was missing, or missing expected content |

**Verified**: passes against the real generator; against a generator with the guard stripped it fails all 4 combinations with `missing: activation guard`.

---

## `check_output_structure.py` — output completeness

Asserts each processed region has the directories its workflow should produce. Directory stats only, no raster reads.

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_output_structure.py sentinel2 --run-mode hpc; echo "EXIT=$?"
```

A Step 1 run can fail partway and still exit 0. The clipped rasters may be fine while `metadata/` or `template/` never got written, and nothing complains until Step 2 or Step 3 does.

### Expected layout

| Sentinel-2 | Landsat |
|---|---|
| `{region}/clipped/` — feeds Step 2 | `{region}/` — scenes directly, no subdirectories |
| `{region}/metadata/` | `_reference/` — shared, satellite level |
| `{region}/template/` | |
| `{region}/download/` — **optional** | |

> ⚠️ The two layouts are **not symmetric**, deliberately — they were written by different people. Do not "fix" the asymmetry here.
>
> ⚠️ `download/` is **optional by design**: it is deleted after processing to reclaim storage (~15.56 TB freed for 2024). A missing `download/` is a note, not a failure. `clipped/` is the one that feeds Step 2 and must exist.

| Code | Meaning |
|---|---|
| `0` | every region has its required directories |
| `1` | a required directory is missing |
| `2` | nothing found to check — **not a pass** |

**Verified**: complete region passes; region missing `metadata/` fails with exit 1; region missing only `download/` passes with a note; Landsat missing `_reference/` fails with exit 1; nonexistent tree exits 2.

---

## `check_raster_sanity.py` — baseline-free sanity checks

Validates Step 1 output against known invariants **without** a production baseline.

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/check_raster_sanity.py sentinel2 --region 138_SermiitsiaqInTasermiut --run-mode hpc; echo "EXIT=$?"
```

Checks each file against fixed rules — it does not know a region's grid; `check_templates.py` and `compare_season.py` do. It would have caught the historical `x_` prefix corruption.

### Invariants

Derived by inspecting real production rasters on August 14, 2026 — not assumed:

| | CRS | Resolution | dtype | nodata | bands |
|---|---|---|---|---|---|
| **Sentinel-2** | EPSG:3413 | 10 m | uint16 | 0 | 1 |
| **Landsat** | EPSG:3413 | 15 m | uint16 | 0 | 1 |

> ⚠️ `landsat/_reference/*.tif` are **uint8** templates, not scene output. They sit in a directory starting with `_` and are excluded by region discovery, exactly as in `compare_raster.py`. Do not "fix" the dtype expectation to accommodate them.

### Content checks

- **not entirely nodata** — an all-nodata raster is a failed clip
- **not constant** — a single-valued raster is not imagery
- **not pixel-identical to a sibling** — two names, identical bytes means the same scene was written twice

### Exit codes

| Code | Meaning |
|---|---|
| `0` | all rasters passed |
| `1` | at least one raster failed a check |
| `2` | nothing found to check — **not a pass** |

**Verified** against ten fixtures, each isolating one defect — wrong CRS, wrong resolution, wrong dtype, all-nodata, constant value, duplicated scene, wrong band count, empty tree, missing tree, plus a correct raster as control. Evidence in `docs/STEP1_TEST_PLAN.md`.

### Known noise

rasterio 1.4.4 with numpy 2.5.2 emits a `DeprecationWarning` about setting array shape on `src.read()`. Harmless, and **not suppressed on purpose** — it is a genuine early signal of library drift, and hiding it would defeat the point of `check_environment.py`.

---

## `compare_season.py` — scenes against the previous season

Region by region: every scene's header must exactly match one from the same region last season, and scene counts must be close.

| Check | Fails when |
|---|---|
| **Headers** | driver, bands, dtype, CRS, resolution, width, height, grid transform, nodata, compression, tiling or block layout has no exact match in last season's files for that region |
| **Counts** | fewer than `--min-count-ratio` (default `0.8`) of last season's scenes, or a region from last season is missing |
| **Templates** | missing, or header differs (`check_templates.py` is the dedicated check) |
| **Values** | never fails — min, max, mean and valid fraction on `--sample` files (default 8), printed side by side to spot a gross shift |

Options: `--region` (repeatable), `--baseline PATH` instead of `--year`, `--sample 0` for headers only. Commands in the *New season checklist*.

Run it on a finished season — a partial run legitimately has low counts and missing regions; use `--region` for one.

| Code | Meaning |
|---|---|
| `0` | headers and counts match |
| `1` | a header differs, a count is too low, or a region or template is missing |
| `2` | nothing to check, or a region has no previous-season data |

**Verified**: eleven fixtures, plus real 2026 test output (1 Sentinel-2 and 6 Landsat regions, exit 0). Evidence in `docs/STEP1_TEST_PLAN.md`.

---

## `check_templates.py` — the most important Step 1 test

| | Template | Built from |
|---|---|---|
| **Sentinel-2** | `{region}/template/{region}.tif` | first acquisition covering ≥ 95% of the region, snapped to the region outline |
| **Landsat** | `_reference/{region}.tif` | the region outline (random pixel values) |

Compares every region's template with last season's: width, height, grid transform, resolution, CRS, dtype, nodata, compression, tiling must match exactly; pixel values are not compared. Shifts are reported in pixels. Header reads only — a minute or two for the whole domain.

Templates are written early, so run it a few hours into a production run, and again at the end. Commands in the *New season checklist*. Options: `--region` (repeatable), `--baseline PATH` instead of `--year`.

### If a template does not match

1. Copy last season's template over the new one — the script prints the `cp` command.
2. Remove that region's scenes made on the bad template: Sentinel-2 `{region}/clipped/*.tif`, Landsat `{region}/*.tif`. The workflow skips scenes that already exist, so they would otherwise stay on the bad grid. Sentinel-2 `download/` can stay.
3. Rerun the workflow for that region. It reuses an existing template.
4. Run `check_templates.py` again.

| Code | Meaning |
|---|---|
| `0` | every template matches |
| `1` | a template differs, is unreadable, or is missing while its region has scenes |
| `2` | templates not created yet, or no previous-season template — expected early in a run |

**Verified**: ten fixtures, plus real 2026 test output (1 Sentinel-2 and 6 Landsat templates matched). Evidence in `docs/STEP1_TEST_PLAN.md`.

---

## `compare_raster.py` — raster regression test

Compares Step 1 output against a known-good production baseline and asserts the rasters are **bit-identical** (`xr.testing.assert_identical` — values, coordinates, dtype, and attributes).

This is the test that proves a code or environment change did not alter delivered data. Step 1 output feeds NSIDC and must match the legacy format, so "close enough" is not a pass.

**Copied from `qaqc/Step1/compare_raster.py` on August 14, 2026** and hardened.

### Usage

Each command is a single line so it pastes cleanly into an HPC terminal.

**1. On HPC only — allocate resources first.** Do not run comparisons on a login node:

```bash
srun --cpus-per-task=1 --mem=16gb -t 01:00:00 -p howat,batch --pty bash -i
```

**2. Change to the repository root, once.** Every command below is relative to it:

```bash
cd ~/Github/greenland-glacier-flow
```

**3. Run a comparison.**

Sentinel-2, one region:

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/compare_raster.py sentinel2 --region 138_SermiitsiaqInTasermiut --run-mode hpc; echo "EXIT=$?"
```

Landsat, one region:

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/compare_raster.py landsat --region 191_Hagen_Brae --run-mode hpc; echo "EXIT=$?"
```

All regions — omit `--region` to compare every region found in the candidate output:

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/compare_raster.py sentinel2 --run-mode hpc; echo "EXIT=$?"
```

Locally on WSL2 — drop `--run-mode hpc` and it auto-detects (`detect_execution_mode()` picks `local` when `sbatch` is absent):

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/compare_raster.py sentinel2 --region 138_SermiitsiaqInTasermiut; echo "EXIT=$?"
```

The trailing `; echo "EXIT=$?"` is there on purpose — see the exit codes below. Drop it if you only want the output.

### Exit codes

| Code | Meaning | Action |
|---|---|---|
| `0` | every raster compared was identical | pass |
| `1` | at least one raster differed | **regression — investigate** |
| `2` | a baseline was missing or unreadable; nothing mismatched | comparison could not be made — **not a pass** |

`1` outranks `2`: if anything mismatched, the exit code is `1`.

**Check the exit code, not just the output.** That is the whole point of the hardening below.

### Outcomes per region

| Situation | Reported as | Exit contribution |
|---|---|---|
| Rasters identical | `✅` matched | 0 |
| Rasters differ | `❌ MISMATCH` | 1 |
| Baseline file missing/unreadable | `🚫 No baseline` | 2 |
| Candidate region has no `.tif` files | `⚠️ Skipped` | 0 — see below |

**The skip is deliberate.** Downloading a subset of regions is routine, so regions with no candidate data are skipped without failing. This behaviour is preserved exactly as the prototype had it.

---

## ⛔ Do not fall back to `qaqc/Step1/compare_raster.py`

The prototype in `qaqc/Step1/` has two defects, both verified empirically on August 14, 2026:

1. **In all-regions mode a real mismatch prints `⚠️ Skipped` and exits `0`** — with a `🎉`. A genuine regression looks like a clean run. (Single-region `--region` mode is correct and exits 1, which is why the August 14 verification runs were trustworthy — all used `--region`.)
2. **A missing baseline crashes** with an uncaught `RasterioIOError` — an `OSError`, not a `FileNotFoundError`, so the handler never caught it.

Both are fixed here. Side by side on identical fixtures containing one real mismatch:

```
PROTOTYPE EXIT=0    ⚠️  Skipped 002_mismatch: ...not identical
                    🎉 Completed: 1/3 regions compared successfully

HARDENED  EXIT=1    ❌ MISMATCH 002_mismatch: ...not identical
                    ❌ FAILED - output differs from baseline
```

**Full verification evidence for every tool — every fixture, every exit code, and the reasoning behind each design decision — is in `docs/STEP1_TEST_PLAN.md`** (tracked, travels with the repo).

---

## Choosing a baseline

`--year` selects which production tree to compare against on HPC:

| `--year` | Baseline tree | Notes |
|---|---|---|
| `2025` | `/fs/project/howat.4-3/greenland_glacier_flow_2025` | **default** — the delivered 2025 season, in its own renamed tree |
| `2024` | `/fs/project/howat.4/greenland_glacier_flow` | shorter lifetime, may be cleared |

To compare against the 2024 tree instead:

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/compare_raster.py sentinel2 --region 138_SermiitsiaqInTasermiut --run-mode hpc --year 2024; echo "EXIT=$?"
```

> ⚠️ **The year must match the dates the candidate was produced with.** Comparing 2024-dated output against the 2025 tree reports mismatches that are **not** regressions.
>
> To reproduce the August 14, 2026 verification runs — which used 2024-dated data — pass `--year 2024` explicitly. The resolved baseline prints at the top of every run; check that line before trusting a result.

**Local mode has no year** — it holds a single saved snapshot at `/home/bny/greenland_glacier_flow_prod` (**do not delete**). Passing `--year` locally prints a warning saying it was ignored, rather than silently doing nothing.

For a tree that is not one of the known years, override the roots entirely:

```bash
mamba run -n glacier_velocity python 1_download_merge_and_clip/tests/compare_raster.py sentinel2 --baseline /path/to/baseline --candidate /path/to/candidate; echo "EXIT=$?"
```

The resolved roots are printed at the top of every run, so what you compared is always visible in the log.

**If the baseline tree is missing entirely** — e.g. the 2024 allocation gets cleared — the run stops immediately with exit `2` and names the known baselines, instead of emitting a confusing pile of per-region "no baseline" messages.

## Known limitations

- `compare_raster.py` assumes a two-environment candidate-vs-baseline layout. Only one conda environment exists; it works today because `_prod` is a saved snapshot.
- `compare_season.py` and `check_templates.py` label the previous season `(explicit path override)` whenever `--candidate` is passed, even if it came from `--year`. The label comes from the shared `resolve_roots()`; the path beside it is correct.
- `compare_season.py` assumes the previous season is complete.
- Year → path mapping is duplicated from `qaqc/data_paths.yml`, which is gitignored and so cannot be imported by tracked code. **Adding a year means updating both.**
