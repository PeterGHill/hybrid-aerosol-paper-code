#!/usr/bin/env python
"""Figure 2: AERONET and simulated AOD at 440 nm at four sites, 28 March - 7 April 2024.

Black dots are AERONET V3 Level 2.0 measurements (clear-sky daytime only); lines are the
five forecasts (COMPO, COMPO-CYC, HYBRID, HYBRID-CYC, CLIM) started at 00 UTC on 28 March.
Sites: Burjassot (Spain), Rome Tor Vergata (Italy), Poprad-Ganovce (Slovakia), Leipzig
(Germany).

Reads ``<data-dir>/fig02/dust_aeronet_timeseries_20240328_20240407.nc`` (made by
``preprocess/dust_case.py``).  Writes ``output/fig02_aeronet_timeseries.png`` and
``output/fig02_numbers.json``.

Usage:  python3 figures/fig02_aeronet_timeseries.py [--data-dir DIR]
"""

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import netCDF4  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hybaer import paths, style  # noqa: E402

DATA_FILE = "dust_aeronet_timeseries_20240328_20240407.nc"
YLABEL = "Aerosol optical depth at 440 nm"
OBS_LABEL = "Aeronet L2"


def read_data(path):
    with netCDF4.Dataset(path) as ds:
        def times(var):
            values = np.ma.filled(var[:], np.nan)
            ok = np.isfinite(values)
            out = np.full(values.shape, None, dtype=object)
            out[ok] = netCDF4.num2date(values[ok], var.units, calendar=var.calendar,
                                       only_use_cftime_datetimes=False,
                                       only_use_python_datetimes=True)
            return out

        n_obs = np.asarray(ds.variables["n_obs"][:])
        obs_time = times(ds.variables["obs_time"])
        obs_aod = np.ma.filled(ds.variables["obs_aod440"][:], np.nan)
        return {
            "start": dt.datetime.fromisoformat(ds.time_axis_start),
            "end": dt.datetime.fromisoformat(ds.time_axis_end),
            "experiments": list(ds.variables["experiment"][:]),
            "sites": list(ds.variables["site"][:]),
            "countries": list(ds.variables["country"][:]),
            "lon": np.asarray(ds.variables["site_longitude"][:]),
            "lat": np.asarray(ds.variables["site_latitude"][:]),
            "model_time": list(times(ds.variables["model_time"])),
            "model_aod": np.ma.filled(ds.variables["model_aod440"][:], np.nan),
            "obs_time": [list(obs_time[i, :n]) for i, n in enumerate(n_obs)],
            "obs_aod": [obs_aod[i, :n] for i, n in enumerate(n_obs)],
        }


def lonlat_label(lon, lat):
    """'0.42W, 39.51N' style position (as in the original figure titles)."""
    lat_str = f"{abs(lat):.2f}" + ("S" if lat < 0 else "N")
    lon_str = f"{abs(lon):.2f}" + ("W" if lon < 0 else "E")
    return f"{lon_str}, {lat_str}"


def make_figure(data, out_png):
    colours = style.FIGURE_COLOURS["fig02"]
    fig = plt.figure(figsize=(11, 9))
    titles = []
    for i, site in enumerate(data["sites"]):
        ax = fig.add_subplot(2, 2, i + 1)
        ax.scatter(data["obs_time"][i], data["obs_aod"][i], label=OBS_LABEL,
                   color=style.OBS_COLOUR, marker="o")
        for j, name in enumerate(data["experiments"]):
            ax.plot(data["model_time"], data["model_aod"][j, i, :],
                    label=style.label(name), color=colours[name])
        if i == 0:
            ax.legend(loc=0, bbox_to_anchor=(0, 0, 1, 1))
        ax.set_xlim([data["start"], data["end"]])
        ax.set_xlabel("Date")
        ax.set_ylabel(YLABEL)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d"))
        title = (f"({chr(97 + i)}) {site.replace('_', ' ')}, {data['countries'][i]} "
                 f"({lonlat_label(data['lon'][i], data['lat'][i])})")
        ax.set_title(title)
        titles.append(title)
        # As in the original figure, the layout is adjusted after every panel.  The result
        # of tight_layout depends slightly on the previous layout (up to 1 pixel).
        fig.autofmt_xdate()
        fig.tight_layout()
    fig.savefig(out_png, dpi=400)
    plt.close(fig)
    return titles


def key_numbers(data, titles):
    numbers = {f"title_panel_{chr(97 + i)}": t for i, t in enumerate(titles)}
    numbers["ylabel"] = YLABEL
    numbers["legend_labels"] = ", ".join([OBS_LABEL] + [style.label(n) for n in data["experiments"]])
    for i, site in enumerate(data["sites"]):
        obs = data["obs_aod"][i]
        numbers[f"n_obs_{site}"] = int(obs.size)
        numbers[f"obs_max_{site}"] = float(np.max(obs))
        numbers[f"obs_mean_{site}"] = float(np.mean(obs))
        for j, name in enumerate(data["experiments"]):
            series = data["model_aod"][j, i, :]
            numbers[f"model_max_{site}_{name}"] = float(np.max(series))
            numbers[f"model_mean_{site}_{name}"] = float(np.mean(series))
    return numbers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    data = read_data(paths.data_path("fig02", DATA_FILE, cli_value=args.data_dir))
    out_png = paths.output_path("fig02_aeronet_timeseries.png")
    titles = make_figure(data, out_png)
    with open(paths.output_path("fig02_numbers.json"), "w") as f:
        json.dump(key_numbers(data, titles), f, indent=2)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
