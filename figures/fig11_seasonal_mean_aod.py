#!/usr/bin/env python
"""Fig. 11: season-mean 550 nm aerosol optical depth of CLIM, HYBRID and COMPO, DJF 2024/25 and JJA 2024.

Left column DJF 2024/25, right column JJA 2024 (Mollweide maps).  Top row: the CLIM mean AOD
(first forecast day of forecasts started on every day of the season); second and third rows:
HYBRID minus CLIM and COMPO minus CLIM.  The global (cos latitude weighted) means are given in
the panel titles.  The colour range of the top row is the 1st to 99th percentile of all six
mean fields, that of the difference rows the 99th percentile of the absolute differences
(as in the original code).  Reads ``<data-dir>/fig11/fig11_seasonal_mean_aod550.nc`` (made by
``preprocess/seasonal_aod.py``).

Writes ``output/fig11_seasonal_mean_aod.png`` and ``output/fig11_numbers.json``.

Usage:  python figures/fig11_seasonal_mean_aod.py [--data-dir DIR]
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from hybaer import paths  # noqa: E402

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import cartopy.crs as ccrs  # noqa: E402
import cartopy.feature as cfeature  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from cartopy.util import add_cyclic_point  # noqa: E402
from matplotlib import cm  # noqa: E402
from matplotlib.colors import Normalize  # noqa: E402
from netCDF4 import Dataset  # noqa: E402

DATA_FILE = ("fig11", "fig11_seasonal_mean_aod550.nc")
PNG_NAME = "fig11_seasonal_mean_aod.png"
JSON_NAME = "fig11_numbers.json"
REFERENCE = "CLIM"
# The paper figure was made in a session whose font size had been set to 14 by an earlier plot
# (make_ver0d_fc_range_plots.py:101); it sets the colour bar label and tick size.
FONT_SIZE = 14


def area_weighted_mean(data, lat):
    """cos(latitude) weighted mean of ``data[lat, lon]``, ignoring NaN."""
    weights = np.broadcast_to(np.cos(np.deg2rad(lat))[:, np.newaxis], data.shape)
    valid = np.isfinite(data)
    if np.nansum(weights * valid) == 0:
        return np.nan
    return float(np.nansum(data * weights) / np.nansum(weights * valid))


def plot_map(ax, lat, lon, field, **kwargs):
    """Mollweide map of ``field[lat, lon]`` with coastlines and borders."""
    data_cyclic, lon_cyclic = add_cyclic_point(field, coord=lon)
    mesh = ax.pcolormesh(lon_cyclic, lat, data_cyclic, shading="auto", transform=ccrs.PlateCarree(), **kwargs)
    ax.coastlines(linewidth=0.5, color="black")
    ax.add_feature(cfeature.BORDERS, linewidth=0.3, edgecolor="gray")
    return mesh


def add_colorbar(fig, mappable, axes, label, **kwargs):
    """Shared vertical colour bar for a group of axes."""
    cbar = fig.colorbar(mappable, ax=list(axes), orientation="vertical", pad=0.02, fraction=0.04, **kwargs)
    cbar.set_label(label)
    return cbar


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    with Dataset(paths.data_path(*DATA_FILE, cli_value=args.data_dir)) as ds:
        ds.set_auto_mask(False)                      # plain arrays, NaN stays NaN
        season_keys = [str(s) for s in ds["season_key"][:]]
        season_labels = [str(s) for s in ds["season"][:]]
        models = [str(m) for m in ds["model"][:]]
        lat, lon = np.asarray(ds["latitude"][:]), np.asarray(ds["longitude"][:])
        aod = np.asarray(ds["aod550"][:])            # [season, model, lat, lon]
    ref = models.index(REFERENCE)
    others = [i for i in range(len(models)) if i != ref]

    # Colour ranges (eval_model_aer_rad_clim.py:1135-1143, :1262-1286)
    vmin, vmax = np.nanpercentile(aod, 1.0), np.nanpercentile(aod, 99.0)
    diffs = np.stack([aod[s, i] - aod[s, ref] for s in range(len(season_keys)) for i in others])
    diff_lim = np.nanpercentile(np.abs(diffs), 99.0)
    norm = Normalize(vmin=vmin, vmax=vmax)
    diff_norm = Normalize(vmin=-diff_lim, vmax=diff_lim)
    cmap, diff_cmap = plt.get_cmap("viridis"), plt.get_cmap("coolwarm")

    plt.rcParams.update({"font.size": FONT_SIZE})
    nrows = len(models)
    fig, axes = plt.subplots(nrows, len(season_keys), figsize=(12.5, 3.8 * nrows),
                             subplot_kw={"projection": ccrs.Mollweide()}, constrained_layout=True)
    numbers = {"abs_colorbar_min": float(vmin), "abs_colorbar_max": float(vmax),
               "diff_colorbar_limit": float(diff_lim)}
    # Row 0: the reference model; rows 1...: the other models minus the reference.
    for col, key in enumerate(season_keys):
        for row, model_index in enumerate([ref] + others):
            ax = axes[row, col]
            model = models[model_index]
            if row == 0:
                field = aod[col, ref]
                plot_map(ax, lat, lon, field, cmap=cmap, norm=norm)
                gmean = area_weighted_mean(field, lat)
                text = f"{model} (reference)\n(mean: {gmean:.4f})"
                name = f"{key}_{model}"
            else:
                field = aod[col, model_index] - aod[col, ref]
                plot_map(ax, lat, lon, field, cmap=diff_cmap, norm=diff_norm)
                gmean = area_weighted_mean(field, lat)
                text = f"{model} - {REFERENCE}\n(mean: {gmean:+.4f})"
                name = f"{key}_{model}_minus_{REFERENCE}"
            title = f"({chr(97 + row * len(season_keys) + col)}) {text}"
            ax.set_title(title, fontsize=13)
            numbers[f"title_{name}"] = title
            numbers[f"mean_{name}"] = gmean
            numbers[f"min_{name}"] = float(np.nanmin(field))
            numbers[f"max_{name}"] = float(np.nanmax(field))

    abs_mappable = cm.ScalarMappable(norm=norm, cmap=cmap)
    abs_mappable.set_array([])
    diff_mappable = cm.ScalarMappable(norm=diff_norm, cmap=diff_cmap)
    diff_mappable.set_array([])
    add_colorbar(fig, abs_mappable, axes[0, :], "Aerosol Optical Depth at 550 nm", extend="max", aspect=10)
    add_colorbar(fig, diff_mappable, axes[1:, :].ravel(), "Aerosol Optical Depth at 550 nm difference",
                 extend="both")
    for col, label in enumerate(season_labels):
        axes[0, col].text(0.5, 1.18, label, transform=axes[0, col].transAxes, ha="center", va="bottom",
                          fontsize=14, fontweight="bold")

    # Give the top colour bar the width of the difference colour bar.
    fig.canvas.draw()
    cb_axes = [a for a in fig.axes if a not in axes.ravel()]
    top = cb_axes[0].get_position()
    cb_axes[0].set_position([top.x0, top.y0, cb_axes[1].get_position().width, top.height])

    out_png = paths.output_path(PNG_NAME)
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    with open(paths.output_path(JSON_NAME), "w") as f:
        json.dump(numbers, f, indent=2, sort_keys=True)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
