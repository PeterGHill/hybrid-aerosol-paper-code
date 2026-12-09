#!/usr/bin/env python
"""Figure 8: mean profiles of aerosol extinction at 355 nm in three latitude bands of EarthCARE frame 01242D.

Three columns (36.3-38.3, 44-46 and 49-51 N) and three rows (forecasts started 0, 2 and 4 days before 16 August
00 UTC, lead times 18, 66 and 114 h, valid 18 UTC on 16 August).  Black line: mean EarthCARE extinction of the
profiles in the band (attenuated pixels filled with the extinction of the nearest unattenuated pixel above);
grey band: standard deviation of the filled, doubled and zero-filled extinction.  Coloured lines: the five
experiments (COMPO, COMPO-CYC, HYBRID, HYBRID-CYC, CLIM), taken from the nearest model track point,
interpolated to the EarthCARE heights, masked where the EarthCARE mean is missing (surface in most profiles) and
averaged over the profiles of the band.

Reads ``<data-dir>/fig08/wildfire_track_ext355_latitude_bands.nc`` (made by ``preprocess/wildfire_case.py``)
and the ESA EarthCARE files in ``--earthcare-dir`` (get them with ``tools/download_earthcare.py``).  Writes
``output/fig08_extinction_profiles.png`` and ``output/fig08_numbers.json``.

Data provided by the European Space Agency (ESA).

Usage:  python figures/fig08_extinction_profiles.py --earthcare-dir DIR [--data-dir DIR]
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
from matplotlib.ticker import MaxNLocator  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hybaer import paths, style  # noqa: E402
from preprocess import earthcare_obs  # noqa: E402

DATA_FILE = "wildfire_track_ext355_latitude_bands.nc"
FIGSIZE = (11, 9)
#: the original figure was drawn after other plot functions had set the font size to 11
FONT_SIZE = 11
XLABEL = r"Aerosol Extinction ($\mathregular{km^{-1}}$)"
YLABEL = "Altitude (km)"


def read_data(path):
    with netCDF4.Dataset(path) as ds:
        return {
            "experiments": [str(e) for e in ds.variables["experiment"][:]],
            "fc_offset": [int(h) for h in ds.variables["fc_offset"][:]],
            "lead_hours": [int(h) for h in ds.variables["lead_hours"][:]],
            "lat": np.ma.getdata(ds.variables["latitude"][:]),
            "lon": np.ma.getdata(ds.variables["longitude"][:]),
            "ext": np.ma.getdata(ds.variables["aerosol_ext_355"][:]),
            "height_fl": np.ma.getdata(ds.variables["height_fl"][:]),
            "bands": list(zip(np.atleast_1d(ds.band_lat_min), np.atleast_1d(ds.band_lat_max))),
            "track_lon_first": float(ds.track_lon_first), "track_lon_last": float(ds.track_lon_last),
        }


def band_profiles(data, ec):
    """Model extinction on the EarthCARE profiles of each band: ``out[band][(experiment, offset index)]``."""
    out = []
    for lat1, lat2 in data["bands"]:
        ind = np.where((ec["lat"] < lat2) & (ec["lat"] > lat1))[0]
        profiles = {}
        for i, name in enumerate(data["experiments"]):
            for j in range(len(data["fc_offset"])):
                model = {"lat": data["lat"], "lon": data["lon"], "ext": data["ext"][i, j],
                         "height_fl": data["height_fl"][i, j]}
                profiles[(name, j)] = earthcare_obs.match_model_to_track(model, ec, ind)["ext"]
        out.append((ind, profiles))
    return out


def band_statistics(ec, ind):
    """EarthCARE mean profile, its spread and the mean height of the profiles ``ind`` (original ``ext_comparison``)."""
    ncol = ind.size
    stack = np.concatenate((ec["ext_fill"][ind], ec["ext_max"][ind], ec["ext_min"][ind]))
    obs_prof = earthcare_obs.nan_mean(ec["ext_fill"][ind], axis=0)
    spread = earthcare_obs.nan_std(stack, axis=0)
    surface = np.sum(ec["simple_class"][ind] == -2, axis=0) > ncol / 2
    obs_prof[surface] = np.nan
    return obs_prof, spread, ec["height"][ind].mean(axis=0) / 1000.


def make_figure(ec, data, bands, path):
    plt.rcParams.update({"font.size": FONT_SIZE})
    n_rows, n_cols = len(data["fc_offset"]), len(bands)
    fig = plt.figure(figsize=FIGSIZE, constrained_layout=True)
    numbers = {}
    for ii, ((lat1, lat2), (ind, profiles)) in enumerate(zip(data["bands"], bands)):
        obs_prof, spread, height = band_statistics(ec, ind)
        for key in profiles:                      # model: no values where EarthCARE has none
            profiles[key][:, obs_prof != obs_prof] = np.nan
        model_mean = {key: earthcare_obs.nan_mean(value, axis=0) for key, value in profiles.items()}
        maxval_model = np.nanmax([np.nanmax(value) for value in model_mean.values()])
        maxval_obs = np.nanmax(obs_prof + spread)
        maxval = np.ceil(np.nanmax((maxval_model, maxval_obs)) * 1.0e4) * 1.0e-4
        numbers[ii] = {"xmax": 1000. * maxval, "obs_max": 1000. * float(np.nanmax(obs_prof)),
                       "model_max": {f"{key[0]}_T+{data['lead_hours'][key[1]]}h": 1000. * float(np.nanmax(v))
                                     for key, v in model_mean.items()}}
        for jj, hours in enumerate(data["lead_hours"]):
            ax = fig.add_subplot(n_rows, n_cols, 1 + ii + jj * n_cols)
            ax.xaxis.set_major_locator(MaxNLocator(6))
            ax.plot(1000. * obs_prof, height, color=style.OBS_COLOUR, label="EarthCARE")
            ax.fill_betweenx(height, 1000. * (obs_prof - spread), 1000. * (obs_prof + spread), color="grey",
                             alpha=0.2)
            for name in data["experiments"]:
                ax.plot(1000. * np.mean(profiles[(name, jj)], axis=0), height,
                        color=style.colour(name, "fig08"), label=name)
            if ii == 0 and jj == 0:
                ax.legend(loc=0)
            ax.set_title(f"({chr(97 + ii + jj * n_cols)}) {lat1:.1f} N to {lat2:.1f} N; T+{hours}h")
            ax.set_xlim([-0.01, 1000. * maxval])
            ax.set_ylim([0, 12])
            if ii == 0:
                ax.set_ylabel(YLABEL)
            if jj == n_rows - 1:
                ax.set_xlabel(XLABEL)
    fig.savefig(path)
    plt.close(fig)
    return numbers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--earthcare-dir", required=True, type=Path,
                        help="folder with the ESA EarthCARE files (tools/download_earthcare.py)")
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    data = read_data(paths.data_path("fig08", DATA_FILE, cli_value=args.data_dir))
    ec = earthcare_obs.frame_observations(args.earthcare_dir, data["track_lon_first"], data["track_lon_last"],
                                          kinds=())
    bands = band_profiles(data, ec)
    png = paths.output_path("fig08_extinction_profiles.png")
    stats = make_figure(ec, data, bands, png)

    numbers = {
        "panel_titles": [f"({chr(97 + ii + jj * len(bands))}) {lat1:.1f} N to {lat2:.1f} N; T+{hours}h"
                         for jj, hours in enumerate(data["lead_hours"])
                         for ii, (lat1, lat2) in enumerate(data["bands"])],
        "legend_labels": ["EarthCARE"] + data["experiments"],
        "xlabel": XLABEL,
        "ylabel": YLABEL,
        "profiles_per_band": [int(ind.size) for ind, _ in bands],
        "acknowledgement": earthcare_obs.ACKNOWLEDGEMENT,
    }
    for ii, (lat1, lat2) in enumerate(data["bands"]):
        label = f"{lat1:.1f}-{lat2:.1f}N"
        numbers[f"xmax_km-1_{label}"] = stats[ii]["xmax"]
        numbers[f"earthcare_max_km-1_{label}"] = stats[ii]["obs_max"]
        for key, value in stats[ii]["model_max"].items():
            numbers[f"max_km-1_{key}_{label}"] = value
    with open(paths.output_path("fig08_numbers.json"), "w") as f:
        json.dump(numbers, f, indent=2)
    print(f"wrote {png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
