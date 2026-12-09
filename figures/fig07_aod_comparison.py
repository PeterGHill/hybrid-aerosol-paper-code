#!/usr/bin/env python
"""Figure 7: aerosol optical depth at 355 nm along EarthCARE frame 01242D, 16 August 2024: EarthCARE and models.

Five panels (COMPO, COMPO-CYC, HYBRID, HYBRID-CYC, CLIM), latitude 60 to 30 N.  Black line and light grey
band: EarthCARE AOD (A-EBD extinction integrated over height; attenuated pixels filled with the extinction of
the nearest unattenuated pixel above for the line, with twice that and with zero for the band) smoothed with
a 15-profile running mean.  Coloured lines: AOD of the model, from the extinction of the nearest model track
point interpolated to the EarthCARE heights and integrated over height, smoothed in the same way, for
forecasts started 0, 1, 2, 3 and 4 days before 16 August 00 UTC (lead times 18, 42, 66, 90, 114 h; all valid
at 18 UTC on 16 August).

Reads ``<data-dir>/fig07/wildfire_track_ext355_all_offsets.nc`` (made by ``preprocess/wildfire_case.py``) and
the ESA EarthCARE files in ``--earthcare-dir`` (get them with ``tools/download_earthcare.py``).  Writes
``output/fig07_aod_comparison.png`` and ``output/fig07_numbers.json``.

Data provided by the European Space Agency (ESA).

Usage:  python figures/fig07_aod_comparison.py --earthcare-dir DIR [--data-dir DIR]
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
from preprocess import earthcare_obs  # noqa: E402

DATA_FILE = "wildfire_track_ext355_all_offsets.nc"
LAT_RANGE = [60, 30]
AOD_LIMITS = [0, 6]
YLABEL = "Aerosol Optical Depth at 355 nm"
FIGSIZE = (11, 9)
#: the original figure was drawn after other plot functions had set the font size to 11
FONT_SIZE = 11
EDGE = 0.02        # degrees: stay this far inside the stored latitude window (nearest-neighbour matching)


def read_data(path):
    with netCDF4.Dataset(path) as ds:
        return {
            "experiments": [str(e) for e in ds.variables["experiment"][:]],
            "lead_hours": [int(h) for h in ds.variables["lead_hours"][:]],
            "lat": np.ma.getdata(ds.variables["latitude"][:]),
            "lon": np.ma.getdata(ds.variables["longitude"][:]),
            "ext": np.ma.getdata(ds.variables["aerosol_ext_355"][:]),
            "height_fl": np.ma.getdata(ds.variables["height_fl"][:]),
            "track_lon_first": float(ds.track_lon_first), "track_lon_last": float(ds.track_lon_last),
        }


def model_aod(data, ec, columns):
    """Smoothed model AOD ``[experiment][offset]`` on the EarthCARE profiles ``columns``."""
    aod = {}
    for i, name in enumerate(data["experiments"]):
        aod[name] = []
        for j in range(len(data["lead_hours"])):
            model = {"lat": data["lat"], "lon": data["lon"], "ext": data["ext"][i, j],
                     "height_fl": data["height_fl"][i, j]}
            matched = earthcare_obs.match_model_to_track(model, ec, columns)
            column = {"height": ec["height"][columns], "ext": matched["ext"]}
            aod[name].append(earthcare_obs.optical_depth(column, kinds=("",))["SmoothedOpticalDepth"])
    return aod


def make_figure(ec, lat, aod, data, path):
    plt.rcParams.update({"font.size": FONT_SIZE})
    fig = plt.figure(figsize=FIGSIZE, constrained_layout=True)
    n = len(data["experiments"])
    for ii, name in enumerate(data["experiments"]):
        ax = fig.add_subplot(n, 1, ii + 1)
        ax.plot(ec["lat"], ec["SmoothedOpticalDepth_fill"], label="EarthCARE", color="k")
        ax.fill_between(ec["lat"], ec["SmoothedOpticalDepth_min"], ec["SmoothedOpticalDepth_max"],
                        color="lightgrey")
        for j, hours in enumerate(data["lead_hours"]):
            ax.plot(lat, aod[name][j], label=f"T+{hours}h", color=f"C{j}")
        if ii == 0:
            ax.legend(loc=0, ncol=2)
        ax.set_title(f"({chr(97 + ii)}) {name}")
        ax.set_xlim(LAT_RANGE)
        ax.set_ylim(AOD_LIMITS)
        if ii == n // 2:
            ax.set_ylabel(YLABEL)
    ax.set_xlabel("Latitude")
    fig.savefig(path)
    plt.close(fig)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--earthcare-dir", required=True, type=Path,
                        help="folder with the ESA EarthCARE files (tools/download_earthcare.py)")
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    data = read_data(paths.data_path("fig07", DATA_FILE, cli_value=args.data_dir))
    ec = earthcare_obs.frame_observations(args.earthcare_dir, data["track_lon_first"], data["track_lon_last"],
                                          kinds=("_fill", "_max", "_min"))
    columns = np.where((ec["lat"] >= data["lat"].min() + EDGE) & (ec["lat"] <= data["lat"].max() - EDGE))[0]
    lat = ec["lat"][columns]
    aod = model_aod(data, ec, columns)

    png = paths.output_path("fig07_aod_comparison.png")
    make_figure(ec, lat, aod, data, png)

    window = (lat > min(LAT_RANGE)) & (lat < max(LAT_RANGE))            # plotted latitudes 30-60 N
    ec_window = (ec["lat"] > min(LAT_RANGE)) & (ec["lat"] < max(LAT_RANGE))
    fill = ec["SmoothedOpticalDepth_fill"][ec_window]
    low, high = ec["SmoothedOpticalDepth_min"][ec_window], ec["SmoothedOpticalDepth_max"][ec_window]
    numbers = {
        "panel_titles": [f"({chr(97 + i)}) {name}" for i, name in enumerate(data["experiments"])],
        "legend_labels": ["EarthCARE"] + [f"T+{h}h" for h in data["lead_hours"]],
        "ylabel": YLABEL,
        "latitude_range": LAT_RANGE,
        "aod_limits": AOD_LIMITS,
        "earthcare_aod_fill_mean": float(np.nanmean(fill)),
        "earthcare_aod_fill_max": float(np.nanmax(fill)),
        "earthcare_aod_max_band_mean": float(np.nanmean(high)),
        "earthcare_aod_min_band_mean": float(np.nanmean(low)),
        "acknowledgement": earthcare_obs.ACKNOWLEDGEMENT,
    }
    for name in data["experiments"]:
        for j, hours in enumerate(data["lead_hours"]):
            values = aod[name][j][window]
            numbers[f"aod_mean_{name}_T+{hours}h"] = float(np.nanmean(values))
            numbers[f"aod_max_{name}_T+{hours}h"] = float(np.nanmax(values))
    # fraction of the EarthCARE-valid points of the window where the model AOD lies inside the EarthCARE range
    lat_all = ec["lat"]
    for name in data["experiments"]:
        for j, hours in enumerate(data["lead_hours"]):
            model_all = np.full(lat_all.size, np.nan)
            model_all[columns] = aod[name][j]
            values = model_all[ec_window]
            ok = np.isfinite(values) & np.isfinite(low) & np.isfinite(high)
            numbers[f"fraction_within_earthcare_range_{name}_T+{hours}h"] = \
                float(np.count_nonzero(ok & (values >= low) & (values <= high)) / np.count_nonzero(ok))
    with open(paths.output_path("fig07_numbers.json"), "w") as f:
        json.dump(numbers, f, indent=2)
    print(f"wrote {png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
