# Step 3 Tests

Two git-tracked tools, HPC only. Evidence and coverage: `STEP3_TEST_PLAN.md`.

## Which tests, when

| Test | Command | Checks | Delivered year (regression) | New season |
|---|---|---|---|---|
| **Pixel-perfect** | `compare_netcdf.py --mode pixel-perfect` | every value, coordinate, attribute vs the baseline | ✅ | — |
| **Encoding** | `compare_netcdf.py --mode encoding` | on-disk dtype, `_FillValue`, compression, variable and attribute sets vs the baseline | ✅ | ✅ |
| **NSIDC spec** | `validate_netcdf.py` | each file against a fixed spec — no baseline | ✅ | ✅ |

- **Regression = all three.** One or two is not a regression result.
- **New season = encoding + spec.** Pixel-perfect needs delivered data for the same dates.

Each covers a gap in another:

- **Pixel-perfect ignores encoding** (`assert_identical()` skips it). In 2025 a library update changed
  on-disk encoding, pixel-perfect passed, and NSIDC flagged the delivery.
- **The spec check is a whitelist** — it sees what is missing, never what is added. Encoding mode
  compares sets, so it catches additions.
- **Encoding mode matches by glacier id**, so `_2026_` files compare against `_2025_` ones. It skips
  `creation_date` and `data_acknowledgement`, which change every run or year.

**Exit codes**: `0` pass · `1` fail · `2` could not check (path missing, nothing found) — **not a
pass**. Every command ends in `; echo "EXIT=$?"`; do not pipe into `tail`/`grep`, which replaces `$?`.

---

## Running

Allocate first — never on a login node:

```bash
srun --cpus-per-task=2 --mem=32gb -t 03:00:00 -p howat,batch --pty bash -i
```

```bash
cd ~/Github/greenland-glacier-flow
```

```bash
mamba run -n glacier_velocity python 3_orthocorrect_and_netcdf-package/tests/compare_netcdf.py --mode pixel-perfect; echo "EXIT=$?"
```

```bash
mamba run -n glacier_velocity python 3_orthocorrect_and_netcdf-package/tests/compare_netcdf.py --mode encoding; echo "EXIT=$?"
```

```bash
mamba run -n glacier_velocity python 3_orthocorrect_and_netcdf-package/tests/validate_netcdf.py; echo "EXIT=$?"
```

Run them one after another (~28 min for a full pixel-perfect run). Backgrounding with `&` loses the
exit code.

### Paths

Defaults live in `compare_netcdf.py` (`BASELINES`, `CANDIDATE_DEFAULT`); `validate_netcdf.py`
imports them. **Neither tool reads `lib/config.py`.**

- **Baseline**: `--year` picks a delivered year (default: latest); `--baseline <root>` overrides.
- **Candidate**: defaults to the unprefixed run folder. If the run is elsewhere, add
  **`--candidate <run root>`**.

Both take the run **root** (the folder holding `nsidic_v01.1_delivery/`). **The resolved paths print
at the top of every run — check them.**

---

## `compare_netcdf.py`

Matches files by `{3-digit}_{Name}` prefix; the candidate drives the file list.

| `--mode` | Use |
|---|---|
| `pixel-perfect` | exact-value match |
| `encoding` | format drift, including additions |
| `structure` (**default**) | diagnostic only — not a gate. Always pass `--mode` |

| Situation | Exit |
|---|---|
| all match | 0 |
| any differ, or a file will not open | 1 |
| glacier absent from baseline | skipped (0) — but 2 if *everything* skipped |
| candidate or baseline empty | 2 |

**`Skipped 0` matters** — it confirms every file was actually compared.

## `validate_netcdf.py`

Checks dimensions, variables, coordinates, per-variable encoding, and 20 global attributes. The spec
is a **format contract, not a year** (first read from a 2024 file — provenance only; 2025 passes it
184/184).

Three attributes are presence-only: `glacier_id`, `data_acknowledgement`, `creation_date`. Compare
skips only the last two — it pairs a glacier with itself. **Do not reconcile the lists.**

Other targets: `--year 2025` (a delivered baseline), `--glacier 014_Courtauld`, `--file <path.nc>`.

---

## Verifying the tools

A passing run proves only exit 0. These prove 2 and 1 in about a minute.

**Exit 2**:

```bash
mamba run -n glacier_velocity python 3_orthocorrect_and_netcdf-package/tests/compare_netcdf.py --baseline /fs/project/howat.4-3/does_not_exist --mode pixel-perfect; echo "EXIT=$?"
```

**Exit 1** — build a mismatch: copy two delivery files, then overwrite the first with the second's
content under the first's name:

```bash
mkdir -p ~/step3_mismatch_fixture/nsidic_v01.1_delivery && cp $(ls /fs/project/howat.4-3/greenland_glacier_flow_2025/2025_3_orthocorrect_and_netcdf-package/nsidic_v01.1_delivery/*.nc | head -2) ~/step3_mismatch_fixture/nsidic_v01.1_delivery/
```

```bash
F=~/step3_mismatch_fixture/nsidic_v01.1_delivery; cp $(ls $F/*.nc | sed -n 2p) $(ls $F/*.nc | sed -n 1p)
```

```bash
mamba run -n glacier_velocity python 3_orthocorrect_and_netcdf-package/tests/compare_netcdf.py --candidate ~/step3_mismatch_fixture --mode pixel-perfect; echo "EXIT=$?"
```

Expect `Compared 1 | Skipped 0 | Failed 1`, exit 1. The validator on the same fixture should **pass**
(a valid file, wrong glacier) — the two-tool argument in one run:

```bash
mamba run -n glacier_velocity python 3_orthocorrect_and_netcdf-package/tests/validate_netcdf.py --candidate ~/step3_mismatch_fixture; echo "EXIT=$?"
```

Delete `~/step3_mismatch_fixture` by hand afterwards.

---

## Known limitations

- **Use these copies, not `qaqc/Step3/`** — the prototypes exit 0 on failure.
- `validate_netcdf.py` imports from `compare_netcdf.py`; keep both in this folder.
- **`--glacier`**: compare matches by prefix, validate by exact id. Pass the full public id
  (`014_Courtauld`, case-sensitive) to both.
- Baselines are duplicated in gitignored `qaqc/data_paths.yml`; adding a year means updating both.
- **Run completeness is not checked** — attempted vs delivered vs errored is reconciled by hand
  against `errored_glaciers.log`.
- **Silent-skip trap**: a run into an occupied `WD` writes nothing and exits 0, and the tests then
  pass on the old output. Confirm `WD` was empty before the run.
