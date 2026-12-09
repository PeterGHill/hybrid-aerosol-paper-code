#!/usr/bin/env python
"""Fig. 13: normalised difference in RMSE against the operational analysis, HYBRID vs CLIM, 925 hPa.

Four rows (temperature T+48 h, temperature T+96 h, vector wind T+48 h, vector wind T+96 h) for
DJF 2024/25 (left column) and JJA 2024 (right column), Mollweide maps of
``100 * (RMSE_HYBRID - RMSE_CLIM) / RMSE_CLIM`` in percent.  Reads
``<data-dir>/fig13/fig13_rmse_difference_925hPa.nc`` (made by ``preprocess/seasonal_impact.py``).

Writes ``output/fig13_rmse_difference.png`` and ``output/fig13_numbers.json``.

Usage:  python figures/fig13_rmse_difference.py [--data-dir DIR]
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
from netCDF4 import Dataset  # noqa: E402
from cartopy.util import add_cyclic_point  # noqa: E402

DATA_FILE = ("fig13", "fig13_rmse_difference_925hPa.nc")
PNG_NAME = "fig13_rmse_difference.png"
JSON_NAME = "fig13_numbers.json"
VMIN, VMAX = -15.0, 15.0     # fixed colour range in percent, as in the original code

# Row order: (variable, lead time in hours, title word).
ROWS = [
    ("rmse_t925_diff_pct", 48.0, "temperature", "T+48h"),
    ("rmse_t925_diff_pct", 96.0, "temperature", "T+96h"),
    ("rmse_wind925_diff_pct", 48.0, "vector wind", "T+48h"),
    ("rmse_wind925_diff_pct", 96.0, "vector wind", "T+96h"),
]

# Boxes (south, north, west, east; longitudes east, -180..180) for the regional means in the numbers file.
BOXES = {
    "SE_Atlantic": (-30.0, 0.0, -15.0, 10.0),
}


def plot_map(ax, lat, lon, field):
    data_cyclic, lon_cyclic = add_cyclic_point(np.asarray(field), coord=np.asarray(lon))
    mesh = ax.pcolormesh(lon_cyclic, np.asarray(lat), data_cyclic, cmap="coolwarm", vmin=VMIN, vmax=VMAX,
                         shading="auto", transform=ccrs.PlateCarree())
    ax.coastlines(linewidth=0.5, color="black")
    ax.add_feature(cfeature.BORDERS, linewidth=0.3, edgecolor="gray")
    return mesh


def box_mean(field, lat, lon, box):
    """Area-weighted (cos latitude) mean of ``field[lat, lon]`` in a box, ignoring NaN."""
    south, north, west, east = box
    lon180 = (np.asarray(lon) + 180.0) % 360.0 - 180.0
    mask = ((lat[:, None] >= south) & (lat[:, None] <= north)
            & (lon180[None, :] >= west) & (lon180[None, :] <= east))
    weights = np.cos(np.deg2rad(lat))[:, None] * mask
    valid = np.isfinite(field)
    return float(np.nansum(field * weights) / np.sum(weights * valid))


def box_label(box):
    """Text such as ``30S-0N, 15W-10E`` for a (south, north, west, east) box."""
    def deg(v, pos, neg):
        return f"{abs(v):g}{pos if v >= 0 else neg}"
    south, north, west, east = box
    return f"{deg(south, 'N', 'S')}-{deg(north, 'N', 'S')}, {deg(west, 'E', 'W')}-{deg(east, 'E', 'W')}"


def sign_word(x):
    return "positive" if x > 0 else "negative"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    ds = Dataset(paths.data_path(*DATA_FILE, cli_value=args.data_dir))
    ds.set_auto_mask(False)    # plain arrays, NaN stays NaN
    seasons = [str(s) for s in ds["season_key"][:]]         # ["DJF", "JJA"]
    labels = [str(s).split()[0] for s in ds["season"][:]]   # "DJF", "JJA"
    lat, lon = np.asarray(ds["latitude"][:]), np.asarray(ds["longitude"][:])
    level = int(ds.getncattr("level_hPa"))
    leads = [float(v) for v in ds["lead_hours"][:]]

    fig, axes = plt.subplots(4, 2, figsize=(12.5, 14.29), subplot_kw={"projection": ccrs.Mollweide()},
                             constrained_layout=True)
    numbers = {"colorbar_min_pct": VMIN, "colorbar_max_pct": VMAX, "level_hPa": float(level)}
    mesh = None
    for i, (name, lead, word, lead_label) in enumerate(ROWS):
        title = f"RMSE of {level} hPa {word} {lead_label}"
        for k in range(2):
            field = np.asarray(ds[name][k, leads.index(lead)], dtype=np.float64)
            m = plot_map(axes[i, k], lat, lon, field)
            mesh = mesh or m
            axes[i, k].set_title(f"({chr(97 + 2 * i + k)}) {labels[k]} | {title}", fontsize=13)
            key = f"{name.split('_')[1]}_{seasons[k]}_T{int(lead)}h"
            numbers[f"{key}_global_mean_pct"] = box_mean(field, lat, lon, (-90, 90, -180, 180))
            for boxname, box in BOXES.items():
                numbers[f"{key}_{boxname}_mean_pct"] = box_mean(field, lat, lon, box)
            numbers[f"{key}_min_pct"] = float(np.nanmin(field))
            numbers[f"{key}_max_pct"] = float(np.nanmax(field))
    cbar = fig.colorbar(mesh, ax=axes.ravel().tolist(), orientation="vertical", pad=0.01, fraction=0.03,
                        label="%")
    cbar.ax.tick_params(labelsize=13)
    cbar.set_label("%", fontsize=13)

    for boxname, box in BOXES.items():
        numbers[f"box_{boxname}"] = box_label(box)
    # Text of main.html:1181-1188: in JJA the RMSE change over the south east Atlantic switches to a
    # decrease by T+96h.
    for var in ("t925", "wind925"):
        numbers[f"{var}_JJA_T96h_SE_Atlantic_sign"] = sign_word(numbers[f"{var}_JJA_T96h_SE_Atlantic_mean_pct"])

    ds.close()
    out_png = paths.output_path(PNG_NAME)
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    with open(paths.output_path(JSON_NAME), "w") as f:
        json.dump(numbers, f, indent=2, sort_keys=True)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
