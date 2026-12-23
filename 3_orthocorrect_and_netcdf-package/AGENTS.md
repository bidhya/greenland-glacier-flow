# Step 3 — Orthocorrection & NetCDF Packaging

**AI agent guide.** Step 3 corrects orthorectification errors in Sentinel-2 velocity fields and
packages Sentinel-2 + Landsat results into NetCDF for delivery to **NSIDC**.

**HPC only.** No Step 3 data exists locally. Host and account details are deliberately kept out of
this file — do not add them.

---

## ⚠️ Hard constraints

1. **Legacy format is non-negotiable.** Output must match the delivered format. **"Better" is a
   defect.** Odd conventions and pinned versions are usually deliberate.
2. **Do not modify processing code** — `processing_chain/`, `lib/`, `orthocorrect_netcdf-package.py`,
   `batch_glacier_processor.py` — without explicit instruction.
3. **Approval before changes.** Investigate, propose with rationale and risks, wait.
4. **Never claim "verified."** State what was checked and what it does not cover.
5. **Use only information from inside this folder.** Root-level configs are Step 1's.

---

## Status — *likely sound, not proven*

The 2025 season has been reproduced from the delivered baseline repeatedly: 184/184 on all three
tests. **Not covered**: only 2025 has been exercised, every check is automated, no manual or notebook
inspection. Reruns tested the code cleanup and the environment rebuild **separately — never
together**.

- Last processing-code change: `git log -1 -- processing_chain/ lib/`.
- Library versions per season, and what to do if results drift: `docs/ENVIRONMENT_PROVENANCE.md`.
- **2024 is superseded.** The 2025 delivery (accepted by NSIDC after format corrections) is the only
  reference. Do not propose 2024 as a baseline.

---

## 🔧 Running a season

### 1. Check `lib/config.py`

**`WD`, `IMGDIR` and `START_DATE`/`END_DATE` must all point at the same season.** Check the three
together before every run.

| Setting | Role |
|---|---|
| `WD` | output root → `--base_dir` for every glacier. Must be **empty or nonexistent** (below) |
| `IMGDIR` | Step 1 Sentinel-2 tree; its subfolders are the glacier list. Earlier seasons sit commented above the live line — confirm which is uncommented |
| `START_DATE` / `END_DATE` | filter the velocity pairs |
| `VELDIR` / `VELDIR_LS` | Step 2 output, shared across years — never changes |

⚠️ `LOG_DIR` does not follow `WD`; per-glacier logs overwrite the previous run's. Copy them aside if
they matter.

### 2. Run

```bash
cd ~/Github/greenland-glacier-flow/slurm_step3
```

```bash
sbatch orthocorrect_netcdf-package_batch.sh
```

Submit from `slurm_step3/` — the script locates the code relative to it. No flag = every glacier in
`IMGDIR`. Test a few first with `--glaciers "049_jakobshavn,001_alison"`. Budget: 4 h, 90 cpus, 290 G.

### 3. Confirm it finished

```bash
sacct -j <JOBID> --format=JobID,State,Elapsed,MaxRSS,ExitCode
```

```bash
cat ~/Github/greenland-glacier-flow/slurm_step3/logs/errored_glaciers.log
```

```bash
ls {WD}/nsidic_v01.1_delivery/*.nc | wc -l
```

`COMPLETED 0:0` rules out timeout and OOM, not glacier failures. **The file count is the real
check** — expect `192 − ~8 = ~184` (see *Failure modes*).

### 4. Test the output — `tests/README.md`

| Test | Delivered year (regression) | New season |
|---|---|---|
| `compare_netcdf.py --mode pixel-perfect` | ✅ | — |
| `compare_netcdf.py --mode encoding` | ✅ | ✅ |
| `validate_netcdf.py` | ✅ | ✅ |

**Regression = all three**; one or two is not a regression result. Pixel-perfect needs delivered
data for the same dates, so a new season runs the other two. Never use the `qaqc/Step3/` copies.

### 5. Accept — rename by hand

```
3_orthocorrect_and_netcdf-package/   →   {year}_3_orthocorrect_and_netcdf-package/
```

Moves delivered data out of the write path and frees `WD` for the next run. **Must stay manual.**
Filenames already carry the year (`4c` writes them).

---

## ⚠️ The silent-skip trap

Step 3 **skips any glacier whose output folder already exists**. A run into an occupied `WD` writes
nothing, **exits 0**, and leaves the old output — which then passes every test as if new.

Practice: keep `WD` on the unprefixed path; before a rerun, rename old output with an `x1_`/`x2_`
prefix. An automated guard was offered and **declined — do not implement it unasked.**

---

## 📌 Directories

| Folder | Meaning |
|---|---|
| `{year}_3_orthocorrect_and_netcdf-package/` | ⭐ delivered to NSIDC — the baseline. **The only folder that can be assumed to exist** |
| `3_orthocorrect_and_netcdf-package/` | unprefixed `WD` — a candidate run, transient |
| `x1_`, `x2_` … | superseded runs, kept temporarily |

The 2025 baseline: `/fs/project/howat.4-3/greenland_glacier_flow_2025/2025_3_orthocorrect_and_netcdf-package/`.
In December 2026 the 2025 tree was renamed `greenland_glacier_flow` → `greenland_glacier_flow_2025`,
so the unsuffixed tree now belongs to 2026. **A 2025 rerun must point `WD` and `IMGDIR` at the
`_2025` tree** and pass `--candidate` to the tests.

**2026**: set the dates to 2026, point `IMGDIR` and `WD` at the 2026 tree, confirm `WD` is empty,
run, test (encoding + validate), rename `WD` → `2026_3_...` once accepted.

*Caveat*: 2025 passing proves 2026 only for code paths 2025 exercised. A new satellite or a different
mix of degradation cases could reach untested branches.

### 🟡 OPEN — the 2025 fixture can expire

`VELDIR` is shared across years and owned by Step 2. If Step 2 reprocesses 2025, the regression will
differ permanently, with no way to tell Step 3 changes from input changes. Cheap insurance: a
one-time manifest of `VELDIR`/`VELDIR_LS` for 2025 (per-glacier counts + mtimes). **Not requested —
do not build unprompted.**

---

## Architecture

```
SLURM (slurm_step3/orthocorrect_netcdf-package_batch.sh)
  └─ batch_glacier_processor.py          (parallel, one subprocess per glacier)
       └─ orthocorrect_netcdf-package.py (per-glacier orchestrator — the key file)
            └─ processing_chain/
```

| Script | Purpose |
|---|---|
| `1_match_to_orbits.py` | orbit metadata → `{glacier}_orbits.csv` |
| `2_get_orbital_average_offset.py` | correction fields (offset GeoTIFFs) |
| `3_correct_fields.py` | apply corrections |
| `4a_netcdf_stack_sentinel.py` | package Sentinel-2 |
| `4b_netcdf_stack_landsat.py` | package Landsat |
| `4c_..._combined.py` | merge → final delivery file |
| `4d_..._dem_switch.py` | **deprecated** — the 2021 DEM discontinuity no longer exists in the data |

Scripts 1–3 correct Sentinel-2 only; Landsat bypasses correction.

```
{WD}/
├── nsidic_v01.1/{glacier}/          # intermediate
└── nsidic_v01.1_delivery/           # ⭐ the only thing delivered
    └── {PublicID}_{year}_v01.1.nc
```

**Config priority**: CLI > `lib/config.py` > `lib/config_template.py`. Other key settings: `AOI_SHP`
(master glacier list), `AOI_NAMES` (internal `001_alison` → public `001_Alison`, used by `4c` for
filenames — and by the test tools' `--glacier`), `OUTDIRNAME`.

---

## Failure modes

A full run yields ~184 of 192 glaciers. The shortfall is data, not bugs:

| Mode | Cause | Fixable? |
|---|---|---|
| Step 2 hard failure (~8) | cross-track data only — no repeat-track pairs, so no orbital reference | ❌ |
| 4b graceful degradation (~4) | no Landsat; S2-only NetCDF still produced | ✅ by design |
| No velocity data | Step 2 produced nothing | ❌ upstream |

### Troubleshooting

1. `slurm_step3/logs/errored_glaciers.log` (exists only if errors occurred)
2. `slurm_step3/logs/{glacier}_step3.log`
3. `slurm_step3/logs/ortho_nc_pkg_{JOBID}.out`
4. **Paths in `lib/config.py`** — the most common cause by far
5. Step 2 velocity data present — the second most common

Dates: control script `YYYY-MM-DD`, Python scripts `YYYYMMDD`. **Quirk**: omitting `--end_date` sets
`start_date = END_DATE` — always pass both (the batch processor does).

---

## Domain notes

- **Orbital correction** — same-track pairs build an *a priori* median field; cross-track pairs give
  the offset. `THRESH_COUNT=5` minimum samples. Chudley et al., https://doi.org/10.5194/tc-2022-33
- **S2C** needs no changes — `S2*.tif` glob and positional parsing are satellite-agnostic.
- Code reaches HPC by `git pull`; `qaqc/` is gitignored and reaches HPC only via `sync_to_hpc.sh`.

## Working with this code

- **Line numbers**: read the file and echo the line before editing. Never assume.
- Preserve legacy comments and multi-author patterns; minimal diffs; test on one glacier first.
- Never `rm -rf`. List the target, confirm, then remove.

## Known technical debt — documented, not fixed

- `tindexiindexme` typo in `4b` (worked around in `4c`)
- Bare `except` in `4c`
- Data overwrite by year within a glacier
- xarray FutureWarnings
- Per-field JSON metadata from `lib/correct_fields_parts.py → generate_metadata()` — location
  undocumented; `find {WD} -name "*metadata*.json" -maxdepth 6 | head`
