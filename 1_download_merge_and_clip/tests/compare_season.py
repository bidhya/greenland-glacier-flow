#!/usr/bin/env python3
"""
Step 1 season-to-season comparison: properties and file counts.

Compares a NEW season's Step 1 output against a PREVIOUS season's, region by
region, where the filenames (dates) differ and pixel-level comparison is
therefore impossible.

WHY THIS EXISTS
---------------
compare_raster.py needs the same scenes on both sides, so it only works for a
season that has already been produced once. check_raster_sanity.py works on any
data, but checks each file against fixed rules only - it does not know each
region's grid. This tool fills the gap between them:

  1. PROPERTIES - every raster's header must match one already present for the
     same region in the previous season: driver, band count, dtype, CRS,
     resolution, width, height, grid transform, nodata, compression, tiling,
     block layout. Step 2 and Step 3 rely on each region keeping its grid.
  2. COUNTS - each region's scene count must be at least --min-count-ratio of
     the previous season's, and every region in the previous season must exist
     in the new one. Catches regions that quietly produced nothing or far less.
  3. VALUES (information only, never fails) - min, max, mean and valid fraction
     on a small random sample, side by side. Different dates mean these will
     not be equal; look for a gross shift (scaling or offset), not equality.

Sentinel-2 also checks {region}/template/, Landsat also checks
_reference/{region}.tif (uint8 templates, compared like-for-like).

EXIT CODES
----------
  0  all checked regions match in properties and counts
  1  a property differs, a count is too low, or a region/template is missing
  2  nothing could be checked, or a region has no previous-season data (not a pass)

USAGE
-----
    python compare_season.py sentinel2 --candidate /path/to/new_tree --baseline /path/to/previous_tree
    python compare_season.py landsat --region 001_alison --region 004_balgoni --candidate ... --baseline ...

See 1_download_merge_and_clip/tests/README.md for copy-paste ready commands.
"""

import random
from collections import Counter
from pathlib import Path
from typing import List, Optional

import numpy as np
import rasterio
import typer
from rasterio.errors import RasterioIOError

# Reuse path logic rather than restating it. Sentinel-2 and Landsat nest at
# different depths, and duplicating that asymmetry is a known way to get it wrong.
from compare_raster import (
    DEFAULT_YEAR,
    build_paths,
    detect_execution_mode,
    discover_regions,
    resolve_roots,
)

app = typer.Typer()

FIELDS = ["driver", "count", "dtypes", "crs", "res", "width", "height", "transform",
          "nodata", "compress", "tiled", "blockx", "blocky", "interleave"]


def signature(path: Path):
    """Header properties that must not change between seasons. No pixel reads."""
    with rasterio.open(path) as d:
        p = d.profile
        return (d.driver, d.count, tuple(d.dtypes), str(d.crs), d.res, d.width, d.height,
                tuple(round(v, 6) for v in d.transform[:6]), d.nodata,
                p.get("compress"), p.get("tiled"), p.get("blockxsize"), p.get("blockysize"),
                p.get("interleave"))


def value_stats(files: List[Path], n: int, rng: random.Random):
    """Valid fraction, min, max, mean over a random sample. Information only."""
    rows = []
    for f in rng.sample(files, min(n, len(files))):
        with rasterio.open(f) as d:
            a = d.read(1, masked=True)
        v = a.compressed()
        if v.size:
            rows.append((v.size / a.size, float(v.min()), float(v.max()), float(v.mean())))
    if not rows:
        return None
    m = np.array(rows)
    return m[:, 0].mean(), m[:, 1].min(), m[:, 2].max(), m[:, 3].mean()


def compare_set(label: str, cand: List[Path], base: List[Path]):
    """
    Compare header signatures of two file sets.
    Returns (problems, unreadable) - lists of strings; empty problems = match.
    """
    problems, unreadable = [], []
    base_sigs = Counter()
    for f in base:
        try:
            base_sigs[signature(f)] += 1
        except (RasterioIOError, OSError) as e:
            unreadable.append(f"previous season {f.name}: {e}")
    if not base_sigs:
        return problems, unreadable

    ref = base_sigs.most_common(1)[0][0]
    bad = Counter()
    for f in cand:
        try:
            s = signature(f)
        except (RasterioIOError, OSError) as e:
            problems.append(f"{label}: {f.name} unreadable ({e})")
            continue
        if s not in base_sigs:
            diff = tuple((FIELDS[i], s[i], ref[i]) for i in range(len(FIELDS)) if s[i] != ref[i])
            bad[diff] += 1
    for diff, n in bad.items():
        detail = "; ".join(f"{k} {new} vs {old}" for k, new, old in diff)
        problems.append(f"{label}: {n} file(s) differ from previous season - {detail}")
    return problems, unreadable


@app.command()
def main(
    satellite: str = typer.Argument(..., help="Satellite type: 'sentinel2' or 'landsat'"),
    region: Optional[List[str]] = typer.Option(None, help="Region to check; repeat for several (default: every region in either season)"),
    run_mode: str = typer.Option("auto", help="Run mode: 'auto' (detect), 'local', or 'hpc'"),
    year: str = typer.Option(DEFAULT_YEAR, help="Previous season selecting the HPC baseline tree, as in compare_raster.py"),
    baseline: str = typer.Option(None, help="Explicit previous-season root (overrides --year)"),
    candidate: str = typer.Option(None, help="Explicit new-season root to check"),
    min_count_ratio: float = typer.Option(0.8, help="Fail a region whose scene count is below this fraction of the previous season's. 0 disables."),
    sample: int = typer.Option(8, help="Files per region sampled for value statistics (information only). 0 skips pixel reads."),
    seed: int = typer.Option(0, help="Random seed for the value sample"),
):
    """
    Compare a new season's Step 1 output against a previous season: properties and counts.
    """
    if satellite not in ("sentinel2", "landsat"):
        typer.echo(f"Error: Unsupported satellite '{satellite}'. Use 'sentinel2' or 'landsat'.", err=True)
        raise typer.Exit(1)

    if run_mode == "auto":
        run_mode = detect_execution_mode()
    try:
        candidate_root, baseline_root, source = resolve_roots(run_mode, year, baseline, candidate)
    except ValueError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(1)

    typer.echo(f"Satellite:        {satellite}")
    typer.echo(f"New season:       {candidate_root}")
    typer.echo(f"Previous season:  {baseline_root}  ({source})")
    typer.echo(f"Min count ratio:  {min_count_ratio:g}")
    typer.echo("")

    try:
        cand_regions = discover_regions(satellite, candidate_root)
    except FileNotFoundError as e:
        typer.echo(f"🚫 {e}", err=True)
        typer.echo("   Nothing to check. This is NOT a pass.", err=True)
        raise typer.Exit(2)
    try:
        base_regions = discover_regions(satellite, baseline_root)
    except FileNotFoundError as e:
        typer.echo(f"🚫 Previous season not found: {e}", err=True)
        typer.echo("   Nothing to compare against. This is NOT a pass.", err=True)
        raise typer.Exit(2)

    regions = list(region) if region else sorted(set(cand_regions) | set(base_regions))
    sat_dir = lambda root: Path(f"{root}/1_download_merge_and_clip/{satellite}")
    rng = random.Random(seed)

    failed, no_baseline, checked = [], [], 0

    for r in regions:
        cand_dir, base_dir = build_paths(satellite, r, candidate_root, baseline_root)
        cand = sorted(cand_dir.glob("*.tif"))
        base = sorted(base_dir.glob("*.tif"))

        if not base:
            typer.echo(f"🚫 {r}: no previous-season scenes to compare against ({len(cand)} new)")
            no_baseline.append(r)
            continue
        if not cand:
            typer.echo(f"❌ {r}: MISSING - previous season has {len(base)} scenes, new season has none")
            failed.append(f"{r}: missing (previous season {len(base)})")
            continue

        checked += 1
        problems, notes = compare_set("scenes", cand, base)

        ratio = len(cand) / len(base)
        if min_count_ratio > 0 and ratio < min_count_ratio:
            problems.append(f"count {len(cand)} is {ratio:.2f} of previous {len(base)} (below {min_count_ratio:g})")

        # The per-region template each workflow writes alongside the scenes.
        if satellite == "sentinel2":
            t_label, t_cand, t_base = "template", sorted((cand_dir.parent / "template").glob("*.tif")), sorted((base_dir.parent / "template").glob("*.tif"))
        else:
            t_label, t_cand, t_base = "_reference", sorted((sat_dir(candidate_root) / "_reference").glob(f"{r}.tif")), sorted((sat_dir(baseline_root) / "_reference").glob(f"{r}.tif"))
        if t_cand and t_base:
            p, n = compare_set(t_label, t_cand, t_base)
            problems += p
            notes += n
        elif t_base:
            problems.append(f"{t_label} missing in new season")
        elif t_cand:
            notes.append(f"{t_label}: previous season has none to compare against")

        mark = "❌" if problems else "✅"
        typer.echo(f"{mark} {r}: scenes {len(cand)} new / {len(base)} previous ({ratio:.2f})")
        for p in problems:
            typer.echo(f"     {p}")
            failed.append(f"{r}: {p}")
        for n in notes:
            typer.echo(f"     note: {n}")

        if sample > 0:
            for label, files in (("new", cand), ("previous", base)):
                s = value_stats(files, sample, rng)
                if s:
                    typer.echo(f"     values {label:>8} (n={min(sample, len(files))}): valid {s[0]:.2f}  "
                               f"min {s[1]:.0f}  max {s[2]:.0f}  mean {s[3]:.0f}")
                else:
                    typer.echo(f"     values {label:>8}: every sampled file is empty")

    typer.echo("")
    typer.echo("=" * 60)
    typer.echo(f"Regions compared:            {checked}")
    typer.echo(f"No previous-season data:     {len(no_baseline)}")
    typer.echo(f"FAILED:                      {len(failed)}")
    typer.echo("=" * 60)

    if failed:
        typer.echo("")
        typer.echo("❌ SEASON COMPARISON FAILED", err=True)
        for f in failed:
            typer.echo(f"     - {f}", err=True)
        raise typer.Exit(1)

    if checked == 0 or no_baseline:
        typer.echo("🚫 Some regions could not be compared. This is NOT a pass.", err=True)
        raise typer.Exit(2)

    typer.echo(f"✅ All {checked} regions match the previous season in properties and counts.")
    typer.echo("   Value lines are information only.")


if __name__ == "__main__":
    app()
