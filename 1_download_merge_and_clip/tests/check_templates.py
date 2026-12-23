#!/usr/bin/env python3
"""
Step 1 template check: does each region's template match the previous season's exactly?

WHY THIS EXISTS
---------------
Every Step 1 scene is reprojected onto its region's template, so the template
sets the grid of everything downstream:

    sentinel2   {region}/template/{region}.tif    built from the first downloaded
                                                  acquisition covering >= 95% of the region
    landsat     _reference/{region}.tif           built from the region outline alone

A new season builds fresh templates. They should match the previous season's
exactly, but a 1-pixel shift has been seen occasionally. If a template does not
match, every scene in that region is on a different grid.

Templates are among the first files a run writes, so this check can run a few
hours into a production run, long before the scenes are finished. Header reads
only - no pixel data is read.

WHAT MUST MATCH EXACTLY
-----------------------
driver, band count, dtype, CRS, resolution, width, height, grid transform,
nodata, compression, tiling, block layout. A shifted transform is reported in
pixels.

IF A TEMPLATE DOES NOT MATCH
----------------------------
Copy the previous season's template over the new one and rerun the workflow.
Both workflows reuse an existing template - but they also skip scenes that
already exist, so that region's scenes made on the bad template must be removed
first, or they stay on the bad grid. This script prints the copy command; it
changes nothing itself.

EXIT CODES
----------
  0  every template present in both seasons matches exactly
  1  at least one template differs, is unreadable, or is missing in the new season
     while that region already has scenes
  2  nothing to check, or some templates are not created yet / have no
     previous-season template (not a pass - rerun later)

USAGE
-----
    python check_templates.py sentinel2 --candidate /path/to/new_tree --year 2025
    python check_templates.py landsat --candidate /path/to/new_tree --baseline /path/to/previous_tree

See 1_download_merge_and_clip/tests/README.md for copy-paste ready commands.
"""

from pathlib import Path
from typing import List, Optional

import typer
from rasterio.errors import RasterioIOError

# Reuse path logic and the header signature rather than restating them.
from compare_raster import DEFAULT_YEAR, build_paths, detect_execution_mode, discover_regions, resolve_roots
from compare_season import FIELDS, signature

app = typer.Typer()


def template_path(satellite: str, root: str, region: str) -> Path:
    """Where each workflow writes its template. Layouts differ deliberately."""
    if satellite == "sentinel2":
        return Path(f"{root}/1_download_merge_and_clip/sentinel2/{region}/template/{region}.tif")
    return Path(f"{root}/1_download_merge_and_clip/landsat/_reference/{region}.tif")


def has_scenes(satellite: str, root: str, region: str) -> bool:
    scene_dir = build_paths(satellite, region, root, root)[0]
    return any(scene_dir.glob("*.tif"))


def describe(new, old):
    """Human-readable differences between two signatures, shift in pixels."""
    out = []
    for i, k in enumerate(FIELDS):
        if new[i] == old[i]:
            continue
        if k == "transform":
            xres, yres = old[FIELDS.index("res")]
            dx = (new[i][2] - old[i][2]) / xres
            dy = (new[i][5] - old[i][5]) / yres
            out.append(f"grid origin shifted {dx:+g} px east, {dy:+g} px north "
                       f"(x {old[i][2]} -> {new[i][2]}, y {old[i][5]} -> {new[i][5]})")
            if new[i][0] != old[i][0] or new[i][4] != old[i][4]:
                out.append(f"pixel size {old[i][0]},{old[i][4]} -> {new[i][0]},{new[i][4]}")
        else:
            out.append(f"{k} {old[i]} -> {new[i]}")
    return out


@app.command()
def main(
    satellite: str = typer.Argument(..., help="Satellite type: 'sentinel2' or 'landsat'"),
    region: Optional[List[str]] = typer.Option(None, help="Region to check; repeat for several (default: every region in either season)"),
    run_mode: str = typer.Option("auto", help="Run mode: 'auto' (detect), 'local', or 'hpc'"),
    year: str = typer.Option(DEFAULT_YEAR, help="Previous season selecting the HPC baseline tree, as in compare_raster.py"),
    baseline: str = typer.Option(None, help="Explicit previous-season root (overrides --year)"),
    candidate: str = typer.Option(None, help="Explicit new-season root to check"),
):
    """
    Check every region's template against the previous season's. Exact match required.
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

    matched, failed, pending, no_baseline = [], [], [], []

    for r in regions:
        new_t = template_path(satellite, candidate_root, r)
        old_t = template_path(satellite, baseline_root, r)

        if not old_t.exists():
            if new_t.exists():
                no_baseline.append(r)
                typer.echo(f"🚫 {r}: no previous-season template to compare against")
            continue

        if not new_t.exists():
            if has_scenes(satellite, candidate_root, r):
                failed.append(r)
                typer.echo(f"❌ {r}: template MISSING but the region already has scenes")
            else:
                pending.append(r)
            continue

        try:
            s_new, s_old = signature(new_t), signature(old_t)
        except (RasterioIOError, OSError) as e:
            failed.append(r)
            typer.echo(f"❌ {r}: unreadable ({e})")
            continue

        if s_new == s_old:
            matched.append(r)
            typer.echo(f"✅ {r}: {s_new[FIELDS.index('width')]} x {s_new[FIELDS.index('height')]}, matches")
        else:
            failed.append(r)
            typer.echo(f"❌ {r}: MISMATCH")
            for d in describe(s_new, s_old):
                typer.echo(f"     {d}")
            typer.echo(f"     fix: cp {old_t} {new_t}")

    typer.echo("")
    typer.echo("=" * 60)
    typer.echo(f"Templates matched:               {len(matched)}")
    typer.echo(f"Not created yet in new season:   {len(pending)}")
    typer.echo(f"No previous-season template:     {len(no_baseline)}")
    typer.echo(f"FAILED:                          {len(failed)}")
    typer.echo("=" * 60)

    if failed:
        scenes = "{region}/clipped/*.tif" if satellite == "sentinel2" else "{region}/*.tif"
        typer.echo("")
        typer.echo(f"❌ TEMPLATE CHECK FAILED: {', '.join(failed)}", err=True)
        typer.echo("   For each failed region: copy the previous template over the new one", err=True)
        typer.echo(f"   (commands above), remove that region's scenes ({scenes}) made on", err=True)
        typer.echo("   the bad template - the workflow skips scenes that already exist -", err=True)
        typer.echo("   then rerun the workflow normally.", err=True)
        raise typer.Exit(1)

    if not matched or pending or no_baseline:
        if pending:
            typer.echo(f"🚫 {len(pending)} template(s) not created yet - rerun later. This is NOT a pass.", err=True)
        if no_baseline:
            typer.echo(f"🚫 {len(no_baseline)} template(s) have nothing to compare against. This is NOT a pass.", err=True)
        if not matched and not pending and not no_baseline:
            typer.echo("🚫 No templates found to check. This is NOT a pass.", err=True)
        raise typer.Exit(2)

    typer.echo(f"✅ All {len(matched)} templates match the previous season exactly.")


if __name__ == "__main__":
    app()
