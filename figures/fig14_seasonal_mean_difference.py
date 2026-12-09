#!/usr/bin/env python
"""Fig. 14: season-mean HYBRID minus CLIM differences on forecast day 1, 925 hPa.

Five rows (heating, thickness, 925 hPa geopotential height, meridional wind, zonal wind)
for DJF 2024/25 (left column) and JJA 2024 (right column), Mollweide maps.  Reads
``<data-dir>/fig14/fig14_mean_difference_925hPa.nc`` (made by ``preprocess/seasonal_impact.py``).

Writes ``output/fig14_seasonal_mean_difference.png`` and ``output/fig14_numbers.json``.

Usage:  python figures/fig14_seasonal_mean_difference.py [--data-dir DIR]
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

DATA_FILE = ("fig14", "fig14_mean_difference_925hPa.nc")
PNG_NAME = "fig14_seasonal_mean_difference.png"
JSON_NAME = "fig14_numbers.json"

# Rows: variable in the data file, title, colour-bar label, grid names (heating is on a 1 degree grid).
ROWS = [
    ("heating_diff", "Clear-sky net atmospheric radiative\nheating difference (T+0 to T+24h)",
     "W m$^{-2}$", "latitude_1deg", "longitude_1deg"),
    ("thickness_diff", "Thickness difference (z700 - z1000, T+24h)", "m", "latitude", "longitude"),
    ("z925_diff", "925 hPa geopotential difference (T+24h)", "m", "latitude", "longitude"),
    ("v925_diff", "925 hPa meridional wind difference (T+24h)", "m s$^{-1}$", "latitude", "longitude"),
    ("u925_diff", "925 hPa zonal wind difference (T+24h)", "m s$^{-1}$", "latitude", "longitude"),
]

# Boxes (south, north, west, east; longitudes east, -180..180) for the regional means in the numbers file.
BOXES = {
    "SE_Atlantic": (-30.0, 0.0, -15.0, 10.0),
    "NW_Africa": (15.0, 30.0, -5.0, 15.0),
}


def robust_symmetric_limit(values, pct=99.5):
    """Colour limit: ``pct`` percentile of ``|values|`` (as in the original code)."""
    arr = np.asarray(values, dtype=np.float64)
    finite = arr[np.isfinite(arr)]
    vmax = float(np.nanpercentile(np.abs(finite), pct))
    return vmax if np.isfinite(vmax) and vmax > 0 else float(np.nanmax(np.abs(finite)))


def plot_map(ax, lat, lon, field, vmin, vmax):
    data_cyclic, lon_cyclic = add_cyclic_point(np.asarray(field), coord=np.asarray(lon))
    mesh = ax.pcolormesh(lon_cyclic, np.asarray(lat), data_cyclic, cmap="coolwarm", vmin=vmin, vmax=vmax,
                         shading="auto", transform=ccrs.PlateCarree())
    ax.coastlines(linewidth=0.5, color="black")
    ax.add_feature(cfeature.BORDERS, linewidth=0.3, edgecolor="gray")
    return mesh


def reference_arrow(ax, x, y, dx, dy):
    """White outlined arrow in PlateCarree coordinates showing the wind-sign convention."""
    ax.arrow(x, y, dx, dy, head_width=8.0, head_length=4.8, width=4.5, fill=False, ec="white",
             linewidth=2.0, transform=ccrs.PlateCarree())


def box_mean(field, lat, lon, box):
    """Area-weighted (cos latitude) mean of ``field[lat, lon]`` in a box."""
    south, north, west, east = box
    lon180 = (np.asarray(lon) + 180.0) % 360.0 - 180.0
    mask = ((lat[:, None] >= south) & (lat[:, None] <= north)
            & (lon180[None, :] >= west) & (lon180[None, :] <= east))
    weights = np.cos(np.deg2rad(lat))[:, None] * mask
    return float(np.nansum(field * weights) / np.sum(weights * np.isfinite(field)))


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
    seasons = [str(s) for s in ds["season_key"][:]]       # ["DJF", "JJA"]
    labels = [str(s).split()[0] for s in ds["season"][:]]  # "DJF", "JJA"

    fig, axes = plt.subplots(len(ROWS), 2, figsize=(12.5, max(16, 3 * len(ROWS))),
                             subplot_kw={"projection": ccrs.Mollweide()}, constrained_layout=True)
    numbers = {"level_hPa": float(ds.getncattr("level_hPa"))}

    for i, (name, title, units, lat_name, lon_name) in enumerate(ROWS):
        lat, lon = np.asarray(ds[lat_name][:]), np.asarray(ds[lon_name][:])
        fields = [np.asarray(ds[name][k], dtype=np.float64) for k in range(2)]
        lim = robust_symmetric_limit(np.concatenate([f.ravel() for f in fields]))
        numbers[f"colorbar_limit_{name}"] = lim
        for k in range(2):
            mesh = plot_map(axes[i, k], lat, lon, fields[k], -lim, lim)
            axes[i, k].set_title(f"({chr(97 + 2 * i + k)}) {labels[k]} | {title}", fontsize=13)
            for boxname, box in BOXES.items():
                numbers[f"{name}_{seasons[k]}_{boxname}_mean"] = box_mean(fields[k], lat, lon, box)
            numbers[f"{name}_{seasons[k]}_global_mean"] = box_mean(fields[k], lat, lon, (-90, 90, -180, 180))
        cbar = fig.colorbar(mesh, ax=[axes[i, 0], axes[i, 1]], orientation="vertical", pad=0.01,
                            fraction=0.03, label=units)
        cbar.ax.tick_params(labelsize=13)
        cbar.set_label(units, fontsize=13)

        # White reference arrows (sign convention) on the JJA wind panels.
        if name == "v925_diff":
            reference_arrow(axes[i, 1], -7.0, 12.0, 0.0, -14.2)
            reference_arrow(axes[i, 1], -7.0, -31.0, 0.0, 14.2)
        elif name == "u925_diff":
            reference_arrow(axes[i, 1], -14.0, -5.0, 15.2, 0.0)
            reference_arrow(axes[i, 1], 6.0, -20.0, -15.2, 0.0)

    for boxname, box in BOXES.items():
        numbers[f"box_{boxname}"] = box_label(box)
    # Signs of the JJA regional means that the paper text describes (main.html:1244-1259).
    for name in ("heating_diff", "thickness_diff", "z925_diff", "v925_diff"):
        for boxname in BOXES:
            numbers[f"{name}_JJA_{boxname}_sign"] = sign_word(numbers[f"{name}_JJA_{boxname}_mean"])

    ds.close()
    out_png = paths.output_path(PNG_NAME)
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    with open(paths.output_path(JSON_NAME), "w") as f:
        json.dump(numbers, f, indent=2, sort_keys=True)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
