#!/usr/bin/env python
"""Figure 9: mean aerosol optical depth at 550 nm of each aerosol species in three latitude bands, 16 August 2024.

One panel per latitude band (36.3-38.3, 44-46 and 49-51 N of EarthCARE frame 01242D), one cluster of eight
bars (sea salt, dust, organic matter, black carbon, sulphate, nitrate, ammonium, secondary organic aerosol) per
experiment (COMPO, COMPO-CYC, HYBRID, HYBRID-CYC, CLIM), for forecasts started at 00 UTC on 16 August
(lead time 18 h).  The species AOD is the model column AOD at 550 nm (not 355 nm, whatever the caption of the
paper says) averaged over the track profiles inside each band.

Reads ``<data-dir>/fig09/wildfire_species_aod550_fc_offset0.nc`` (made by ``preprocess/wildfire_case.py``).
No EarthCARE data are used.  Writes ``output/fig09_species_aod.png`` and ``output/fig09_numbers.json`` (all
plotted values).

Usage:  python figures/fig09_species_aod.py [--data-dir DIR]
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import netCDF4  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hybaer import paths  # noqa: E402

DATA_FILE = "wildfire_species_aod550_fc_offset0.nc"
YLABEL = "Aerosol Optical Depth at 550 nm"
XLABEL = "Experiment"
DPI = 150
#: the original figure was drawn after other plot functions had set the font size to 11
FONT_SIZE = 11


def read_data(path):
    with netCDF4.Dataset(path) as ds:
        return {
            "experiments": [str(e) for e in ds.variables["experiment"][:]],
            "species": [str(s) for s in ds.variables["species"][:]],
            "lat_min": np.ma.getdata(ds.variables["lat_min"][:]),
            "lat_max": np.ma.getdata(ds.variables["lat_max"][:]),
            "lead_hours": int(ds.variables["lead_hours"][...]),
            "aod": np.ma.getdata(ds.variables["aod550"][:]),         # experiment x band x species
        }


def make_figure(data, path):
    plt.rcParams.update({"font.size": FONT_SIZE})
    n_bands, n_species = len(data["lat_min"]), len(data["species"])
    colours = plt.get_cmap("tab10")(np.arange(n_species))
    positions = np.arange(len(data["experiments"]))
    width = 0.8 / n_species
    fig, axes = plt.subplots(1, n_bands, figsize=(5 * n_bands, 5), sharey=False, constrained_layout=True,
                             squeeze=False)
    axes = axes[0]
    for ii, ax in enumerate(axes):
        for jj, species in enumerate(data["species"]):
            ax.bar(positions + (jj - (n_species - 1) / 2) * width, data["aod"][:, ii, jj], width=width,
                   color=colours[jj], label=species)
        ax.set_xticks(positions, data["experiments"], rotation=35, ha="right")
        ax.set_xlabel(XLABEL)
        ax.set_title(f"({chr(97 + ii)}) {data['lat_min'][ii]:.1f}-{data['lat_max'][ii]:.1f} N; "
                     f"T+{data['lead_hours']}h")
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.3)
        ax.set_axisbelow(True)
    axes[0].set_ylabel(YLABEL)
    axes[n_bands // 2].legend(loc="upper right")
    fig.savefig(path, dpi=DPI, bbox_inches="tight")
    plt.close(fig)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    data = read_data(paths.data_path("fig09", DATA_FILE, cli_value=args.data_dir))
    png = paths.output_path("fig09_species_aod.png")
    make_figure(data, png)

    numbers = {
        "panel_titles": [f"({chr(97 + i)}) {lo:.1f}-{hi:.1f} N; T+{data['lead_hours']}h"
                         for i, (lo, hi) in enumerate(zip(data["lat_min"], data["lat_max"]))],
        "ylabel": YLABEL,
        "xlabel": XLABEL,
        "legend_labels": data["species"],
        "experiments": data["experiments"],
    }
    for i, experiment in enumerate(data["experiments"]):
        for j, (lo, hi) in enumerate(zip(data["lat_min"], data["lat_max"])):
            label = f"{lo:.1f}-{hi:.1f}N"
            for k, species in enumerate(data["species"]):
                numbers[f"aod550_{experiment}_{label}_{species}"] = float(data["aod"][i, j, k])
            numbers[f"aod550_{experiment}_{label}_total"] = float(np.sum(data["aod"][i, j]))
    with open(paths.output_path("fig09_numbers.json"), "w") as f:
        json.dump(numbers, f, indent=2)
    print(f"wrote {png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
