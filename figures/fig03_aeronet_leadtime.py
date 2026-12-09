#!/usr/bin/env python
"""Figure 3: simulated AOD at 440 nm on 30 March 2024 against AERONET, by initial date.

For four AERONET sites, bars show the mean of the forecast AOD (440 nm) on 30 March for
forecasts started at 00 UTC on 26, 27, 28, 29 and 30 March (COMPO, COMPO-CYC, HYBRID,
HYBRID-CYC, CLIM).  The forecast is interpolated linearly in time to the AERONET observation
times; error bars give the range (minimum, maximum) of these values.  The black line and grey
band are the mean and range of the AERONET V3 Level 2.0 observations of that day.

Reads ``<data-dir>/fig03/dust_aeronet_leadtime_20240330.nc`` (made by
``preprocess/dust_case.py``).  Writes ``output/fig03_aeronet_leadtime.png`` and
``output/fig03_numbers.json``.

Usage:  python3 figures/fig03_aeronet_leadtime.py [--data-dir DIR]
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
from hybaer import paths, style  # noqa: E402

DATA_FILE = "dust_aeronet_leadtime_20240330.nc"
YLABEL = "Aerosol optical depth at 440 nm"
XLABEL = "Forecast initial date"
N_INIT = 5


def read_data(path):
    with netCDF4.Dataset(path) as ds:
        n_obs = np.asarray(ds.variables["n_obs"][:])
        obs_time = np.ma.filled(ds.variables["obs_time"][:], np.nan)
        obs_aod = np.ma.filled(ds.variables["obs_aod440"][:], np.nan)
        init = netCDF4.num2date(ds.variables["init_time"][:], ds.variables["init_time"].units,
                                calendar="standard", only_use_cftime_datetimes=False,
                                only_use_python_datetimes=True)
        return {
            "experiments": list(ds.variables["experiment"][:]),
            "sites": list(ds.variables["site"][:]),
            "countries": list(ds.variables["country"][:]),
            "init_dates": list(init),                       # newest first (30, 29, ... March)
            "model_time": np.asarray(ds.variables["model_time"][:], dtype="f8"),   # h
            "model_aod": np.ma.filled(ds.variables["model_aod440"][:], np.nan),
            "obs_time": [obs_time[i, :n] for i, n in enumerate(n_obs)],             # h
            "obs_aod": [obs_aod[i, :n] for i, n in enumerate(n_obs)],
        }


def statistics(data):
    """Mean, min, max of the observations and of the forecasts interpolated to them.

    Returns ``obs[site] = (mean, min, max)`` and ``model[site][experiment]`` = three lists
    (mean, min, max) with one entry per initial date, newest first.
    """
    obs, model = {}, {}
    for i, site in enumerate(data["sites"]):
        aod = data["obs_aod"][i]
        obs[site] = (float(np.mean(aod)), float(np.min(aod)), float(np.max(aod)))
        x = data["obs_time"][i]
        model[site] = {}
        for j, name in enumerate(data["experiments"]):
            stats = ([], [], [])
            for k in range(len(data["init_dates"])):
                series = data["model_aod"][j, k, i, :]
                ok = np.isfinite(series)
                res = np.interp(x, data["model_time"][ok], series[ok])
                for lst, value in zip(stats, (res.mean(), res.min(), res.max())):
                    lst.append(float(value))
            model[site][name] = stats
    return obs, model


def make_figure(data, obs, model, out_png):
    colours = style.FIGURE_COLOURS["fig03"]
    experiments = data["experiments"]
    n_exp = len(experiments)
    fig = plt.figure(figsize=(11, 9))
    titles = []
    for i, site in enumerate(data["sites"]):
        ax = fig.add_subplot(2, 2, i + 1)
        ax.fill_between(np.arange(6), obs[site][1], obs[site][2], color=style.OBS_RANGE_COLOUR)
        for j, name in enumerate(experiments):
            mean, lo, hi = (np.array(v) for v in model[site][name])
            yerr = np.concatenate(((mean - lo)[None, :], (hi - mean)[None, :]), axis=0)
            ax.bar(np.arange(N_INIT - 1, -1, -1) + 0.1 + j * (0.8 / n_exp), mean,
                   label=style.label(name), color=colours[name], width=0.8 / n_exp, yerr=yerr)
        ax.plot(np.arange(6), np.zeros(6) + obs[site][0], color=style.OBS_COLOUR, label="Aeronet")
        ax.set_xlabel(XLABEL)
        ax.set_ylabel(YLABEL)
        title = f"({chr(97 + i)}) {site.replace('_', ' ')}, {data['countries'][i]}"
        ax.set_title(title)
        titles.append(title)
        ax.set_xticks(np.arange(N_INIT) + 0.5,
                      labels=[d.strftime("%d/%m") for d in reversed(data["init_dates"])])
        if i == 3:                       # legend in the upper left, over the observed values
            ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)
    return titles


def key_numbers(data, obs, model, titles):
    numbers = {f"title_panel_{chr(97 + i)}": t for i, t in enumerate(titles)}
    numbers["xlabel"] = XLABEL
    numbers["ylabel"] = YLABEL
    numbers["initial_dates"] = ", ".join(d.strftime("%d/%m") for d in reversed(data["init_dates"]))
    for site in data["sites"]:
        numbers[f"obs_mean_{site}"] = obs[site][0]
        numbers[f"obs_min_{site}"] = obs[site][1]
        numbers[f"obs_max_{site}"] = obs[site][2]
        for name in data["experiments"]:
            for d, value in zip(data["init_dates"], model[site][name][0]):
                numbers[f"model_mean_{site}_{name}_init{d:%d%b}"] = value
    return numbers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    data = read_data(paths.data_path("fig03", DATA_FILE, cli_value=args.data_dir))
    obs, model = statistics(data)
    out_png = paths.output_path("fig03_aeronet_leadtime.png")
    titles = make_figure(data, obs, model, out_png)
    with open(paths.output_path("fig03_numbers.json"), "w") as f:
        json.dump(key_numbers(data, obs, model, titles), f, indent=2)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
