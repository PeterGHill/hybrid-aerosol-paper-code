#!/usr/bin/env python
"""Figure 1: VIIRS true-colour image and simulated AOD at 550 nm, 12 UTC 30 March 2024.

Panel (a) is the NASA Worldview VIIRS (Suomi NPP) true-colour image; panels (b)-(f) are the
total aerosol optical depth at 550 nm of CLIM, HYBRID, HYBRID-CYC, COMPO and COMPO-CYC
(forecasts started at 00 UTC on 30 March, step 12 h).

Reads (in ``<data-dir>/fig01/``): ``dust_aod550_maps_20240330_1200UTC.nc`` and
``NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png`` (made by ``preprocess/dust_case.py``).
Writes ``output/fig01_aod_maps.png`` and ``output/fig01_numbers.json``.

Usage:  python3 figures/fig01_aod_maps.py [--data-dir DIR]
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import cartopy.crs as ccrs  # noqa: E402
import cartopy.feature as cfeature  # noqa: E402
import matplotlib.image as mpimg  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import netCDF4  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import BoundaryNorm, ListedColormap  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hybaer import paths, style  # noqa: E402

AOD_FILE = "dust_aod550_maps_20240330_1200UTC.nc"
IMAGE_FILE = "NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png"
PLOTTED_REGION = (-20, 40, 0, 60)           # lon_min, lon_max, lat_min, lat_max
ROME = (12.65, 41.84)                       # Rome Tor Vergata AERONET site (lon, lat)

# InitialIFSAerosolAnalysis.py:455-471 ("CAMS_like" colours, 15 classes of 1/15).
COLOURS = ["#ffffff", "#e6e9f4", "#cfd6ec", "#aeb6da", "#8f97c3", "#a7ad8f", "#c6c96a",
           "#e0df3a", "#f4ef00", "#f7cc00", "#f6a000", "#f77a00", "#f94c00", "#ff1f00",
           "#ff0000"]
CBAR_TICKS = [0, 0.2, 0.4, 0.6, 0.8, 1.0]


def read_data(folder):
    with netCDF4.Dataset(folder / AOD_FILE) as ds:
        names = list(ds.variables["experiment"][:])
        data = {
            "lon": np.asarray(ds.variables["longitude"][:]),
            "lat": np.asarray(ds.variables["latitude"][:]),
            "aod": {n: np.ma.filled(ds.variables["aod550"][i], np.nan)
                    for i, n in enumerate(names)},
            "valid_time": ds.valid_time,
            "units": ds.variables["aod550"].units,
        }
    return data


def make_figure(data, image_path, out_png):
    order = style.FIGURE_EXPERIMENT_ORDER["fig01"]
    n_panels = len(order) + 1
    ncols = int(np.floor(np.sqrt(n_panels)))
    nrows = int(np.ceil(n_panels / ncols))
    cmap = ListedColormap(COLOURS)
    norm = BoundaryNorm(np.arange(16) / 15, cmap.N)

    fig = plt.figure(figsize=(11, nrows * 4 + 1))
    ax = fig.add_subplot(nrows, ncols, 1)
    ax.imshow(mpimg.imread(image_path))
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("(a) NPP-SUOMI true-colour reflectance")
    titles = {"a": "(a) NPP-SUOMI true-colour reflectance"}

    proj = ccrs.PlateCarree()
    for i, name in enumerate(order):
        ax = fig.add_subplot(nrows, ncols, 2 + i, projection=proj)
        mesh = ax.pcolormesh(data["lon"], data["lat"], data["aod"][name], cmap=cmap,
                             norm=norm, transform=proj)
        ax.gridlines(color="black", alpha=0.5, linestyle="--")
        ax.add_feature(cfeature.COASTLINE, linewidth=1)
        ax.add_feature(cfeature.BORDERS, linewidth=1)
        ax.set_extent(PLOTTED_REGION, crs=proj)
        title = f"({chr(98 + i)}) {style.label(name)}"
        # The last panel carries the colour bar as an inset axes; y=1.0 stops matplotlib
        # from lifting its title above the inset.
        ax.set_title(title, y=1.0 if i == len(order) - 1 else None)
        titles[chr(98 + i)] = title

    cax = ax.inset_axes([1.1, 0.5, 0.1, 1.0 * (nrows - 1)])     # beside the last panel
    cbar = fig.colorbar(mesh, cax=cax, orientation="vertical", extend="neither",
                        ticks=CBAR_TICKS)
    cbar_label = "Aerosol Optical Depth"
    cbar.ax.set_ylabel(cbar_label)
    fig.subplots_adjust(left=0.03, bottom=0.03, right=0.89, top=0.95, wspace=0.04, hspace=0.1)
    fig.savefig(out_png)
    plt.close(fig)
    return titles, cbar_label


def key_numbers(data, titles, cbar_label):
    numbers = {f"title_panel_{k}": v for k, v in titles.items()}
    numbers["colourbar_label"] = cbar_label
    numbers["valid_time"] = data["valid_time"]
    numbers["aod_units"] = data["units"]
    i_lon = int(np.argmin(np.abs(data["lon"] - ROME[0])))
    i_lat = int(np.argmin(np.abs(data["lat"] - ROME[1])))
    numbers["rome_grid_lon"] = float(data["lon"][i_lon])
    numbers["rome_grid_lat"] = float(data["lat"][i_lat])
    for name in style.FIGURE_EXPERIMENT_ORDER["fig01"]:
        field = data["aod"][name]
        numbers[f"mean_aod550_{name}"] = float(np.nanmean(field))
        numbers[f"max_aod550_{name}"] = float(np.nanmax(field))
        numbers[f"rome_aod550_{name}"] = float(field[i_lat, i_lon])
    return numbers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    folder = paths.data_path("fig01", cli_value=args.data_dir)
    data = read_data(folder)
    out_png = paths.output_path("fig01_aod_maps.png")
    titles, cbar_label = make_figure(data, folder / IMAGE_FILE, out_png)
    numbers = key_numbers(data, titles, cbar_label)
    with open(paths.output_path("fig01_numbers.json"), "w") as f:
        json.dump(numbers, f, indent=2)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
