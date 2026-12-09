#!/usr/bin/env python
"""Figure 4: daily-mean GHI at SYNOP stations on 30 March 2024, observations and CLIM/HYBRID errors.

Four map panels for forecasts started at 00 UTC on 30 March 2024 (steps 3-24 h, daily mean of the
eight 3-hourly means), 30-60N, 15W-30E: (a) measured global horizontal irradiance, (b) CLIM minus
observations, (c) HYBRID minus observations, (d) HYBRID absolute error minus CLIM absolute error
(blue: the HYBRID error is smaller).

This version uses only openly licensed observations (MeteoSwiss, DWD, Meteo-France, KNMI, DMI),
so it shows fewer stations than the paper figure, which used the ECMWF SYNOP database.

Reads (in ``<data-dir>/fig04/``): ``synop_ssrd_forecasts_20240330.nc`` (made by
``preprocess/dust_case.py``) and ``open_synop_radiation_20240330.nc`` (made by
``preprocess/synop_radiation.py``); the two are joined on the station id.
Writes ``output/fig04_synop_ghi_error_map.png`` and ``output/fig04_numbers.json``.

The error definitions, station selection and colour scales follow
``hybrid_aer_case_study.map_plot_obs_model_err`` of the original code (see ``retrieval/dust_case.md``).

Usage:  python3 figures/fig04_synop_ghi_error_map.py [--data-dir DIR]
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import cartopy.crs as ccrs  # noqa: E402
import cartopy.feature as cfeature  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import netCDF4  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hybaer import paths, style  # noqa: E402

MODEL_FILE = "synop_ssrd_forecasts_20240330.nc"
OBS_FILE = "open_synop_radiation_20240330.nc"
PLOTTED_REGION = (-15, 30, 30, 60)       # lon_min, lon_max, lat_min, lat_max (stations: open interval)
COLOURBAR_LABEL = "Surf solar\n SW rad (W m-2)"
FIGSIZE = (7, 7.5)
FONT_SIZE = 11                           # not set in the original modules; 11 reproduces the paper PNG text pixel for pixel
MARKER_SIZE = 8
ERROR_PERCENTILE = 95                    # panels (b), (c): colour limit = larger 95th percentile of |error|
LOW_OBS_FRACTION = 0.2                   # stations whose obs mean is below this fraction of both forecasts are dropped


# ------------------------------------------------------------------- reading
def read_data(folder):
    """Daily-mean forecasts and open observations for the stations present in both files."""
    with netCDF4.Dataset(folder / MODEL_FILE) as ds:
        names = list(ds.variables["experiment"][:])
        model = {
            "ids": np.array(ds.variables["wmo_id"][:], dtype=str),
            "lat": np.ma.getdata(ds.variables["lat"][:]).astype("f8"),
            "lon": np.ma.getdata(ds.variables["lon"][:]).astype("f8"),
            "values": {n: np.ma.filled(ds.variables["ssrd_3h_mean"][i], np.nan).astype("f8")
                       for i, n in enumerate(names)},
            "units": ds.variables["ssrd_3h_mean"].units,
            "expver": dict(zip(names, list(ds.variables["expver"][:]))),
        }
    with netCDF4.Dataset(folder / OBS_FILE) as ds:
        obs = {
            "ids": np.array(ds.variables["wmo_id"][:], dtype=str),
            "values": np.ma.filled(ds.variables["ghi_3h_mean"][:], np.nan).astype("f8"),
            "units": ds.variables["ghi_3h_mean"].units,
            "source": np.array(ds.variables["source"][:], dtype=str),
        }
    if model["units"] != obs["units"]:
        raise ValueError(f"units differ: model {model['units']}, observations {obs['units']}")

    index = {wmo: i for i, wmo in enumerate(model["ids"])}
    missing = [w for w in obs["ids"] if w not in index]
    if missing:
        raise ValueError(f"stations without model values: {missing}")
    rows = np.array([index[w] for w in obs["ids"]])
    return {
        "ids": obs["ids"],
        "source": obs["source"],
        "lat": model["lat"][rows],
        "lon": model["lon"][rows],
        "obs": obs["values"].mean(axis=1),            # NaN if any 3-hourly mean is missing
        "model": {n: v[rows].mean(axis=1) for n, v in model["values"].items()},
        "model3h": {n: v[rows] for n, v in model["values"].items()},
        "obs3h": obs["values"],
        "units": obs["units"],
        "expver": model["expver"],
    }


# ----------------------------------------------------------------- selection
def select_stations(lon, lat, obs, obs3h, clim, hybrid, region=PLOTTED_REGION):
    """Station mask of ``compare_all_synop_sites`` and ``map_plot_obs_model_err``.

    Dropped, in this order: stations without any observation; stations whose mean observation
    is below 0.2 times the mean of both forecasts (obs "reported as very small for the whole
    period"); then the plot keeps stations with a CLIM value inside the open lat/lon box.
    ``obs3h``, ``clim`` and ``hybrid`` are (station, 3-hourly step); the original applies the
    two filters to the whole 10-day series, here only day 0 is available.
    Returns (keep, n_no_obs, n_low_obs).
    """
    lon_min, lon_max, lat_min, lat_max = region
    has_obs = (~np.isnan(obs3h)).sum(axis=1) >= 1
    with np.errstate(all="ignore"):         # all-NaN rows give NaN, and NaN < x is False
        mean_obs = np.nanmean(obs3h, axis=1)
        low = (mean_obs < LOW_OBS_FRACTION * np.nanmean(clim, axis=1)) & \
              (mean_obs < LOW_OBS_FRACTION * np.nanmean(hybrid, axis=1))
    ok = has_obs & ~low
    box = (~np.isnan(clim.mean(axis=1)) & (lat > lat_min) & (lat < lat_max)
           & (lon > lon_min) & (lon < lon_max))
    return ok & box, int((~has_obs).sum()), int(low.sum())


# ------------------------------------------------------------------ plotting
def scatter_panel(fig, subplot, lon, lat, data, title, cmap, vmin=None, vmax=None):
    """One map with coloured station markers and a horizontal colour bar."""
    proj = ccrs.PlateCarree()
    ax = fig.add_subplot(subplot, projection=proj)
    ax.set_extent((PLOTTED_REGION[0], PLOTTED_REGION[1], PLOTTED_REGION[2], PLOTTED_REGION[3]),
                  crs=proj)
    ax.add_feature(cfeature.COASTLINE, linewidth=1)
    ax.add_feature(cfeature.BORDERS, linewidth=1)
    cs = ax.scatter(lon, lat, c=data, zorder=20, transform=proj, cmap=cmap, edgecolor=None,
                    alpha=1.0, s=MARKER_SIZE, vmin=vmin, vmax=vmax)
    cbar = fig.colorbar(cs, orientation="horizontal", extend="neither")
    cbar.ax.set_title(COLOURBAR_LABEL)
    ax.set_title(title)
    return cs


def colour_limits(clim_err, hybrid_err):
    """Symmetric limits of panels (b)+(c) and of panel (d), as in the original code."""
    vmax_err = np.nanmax((np.nanpercentile(abs(clim_err), ERROR_PERCENTILE),
                          np.nanpercentile(abs(hybrid_err), ERROR_PERCENTILE)))
    vmax_diff = np.nanmax(abs(abs(hybrid_err) - abs(clim_err)))
    return float(vmax_err), float(vmax_diff)


def make_figure(lon, lat, obs, clim, hybrid, out_png):
    """Draw the four panels; the arrays hold the selected stations only. Returns the titles."""
    label_clim, label_hybrid = (style.label(n) for n in style.FIGURE_EXPERIMENT_ORDER["fig04"])
    clim_err, hybrid_err = clim - obs, hybrid - obs
    vmax_err, vmax_diff = colour_limits(clim_err, hybrid_err)
    titles = {
        "a": "(a) Observations",
        "b": f"(b) {label_clim} - Observations",
        "c": f"(c) {label_hybrid} - Observations",
        "d": f"(d) {label_hybrid} MAE - {label_clim} MAE",
    }
    with plt.rc_context({"font.size": FONT_SIZE}):
        fig = plt.figure(figsize=FIGSIZE)
        # The original calls plt.suptitle('') after the first panel; the empty title still takes
        # space in tight_layout, which sets the panel spacing of the paper figure.
        fig.suptitle("")
        scatter_panel(fig, 221, lon, lat, obs, titles["a"], "viridis")
        scatter_panel(fig, 222, lon, lat, clim_err, titles["b"], "coolwarm", -vmax_err, vmax_err)
        scatter_panel(fig, 223, lon, lat, hybrid_err, titles["c"], "coolwarm", -vmax_err, vmax_err)
        scatter_panel(fig, 224, lon, lat, abs(hybrid_err) - abs(clim_err), titles["d"],
                      "coolwarm", -vmax_diff, vmax_diff)
        fig.tight_layout()
        fig.savefig(out_png)
        plt.close(fig)
    return titles


# ------------------------------------------------------------------- numbers
def key_numbers(data, keep, n_no_obs, n_low_obs, titles):
    """Numbers shown in the figure and quoted in the paper (errors in W m-2)."""
    clim_name, hybrid_name = style.FIGURE_EXPERIMENT_ORDER["fig04"]
    obs = data["obs"][keep]
    clim, hybrid = data["model"][clim_name][keep], data["model"][hybrid_name][keep]
    clim_err, hybrid_err = clim - obs, hybrid - obs
    diff = abs(hybrid_err) - abs(clim_err)
    vmax_err, vmax_diff = colour_limits(clim_err, hybrid_err)
    numbers = {f"title_panel_{k}": v for k, v in titles.items()}
    numbers["colourbar_label"] = COLOURBAR_LABEL
    numbers["units"] = data["units"]
    numbers["n_stations_with_open_obs"] = int(len(data["ids"]))
    numbers["n_stations_dropped_no_obs"] = n_no_obs
    numbers["n_stations_dropped_low_obs"] = n_low_obs
    numbers["n_stations_plotted"] = int(keep.sum())
    numbers["n_stations_plotted_with_valid_error"] = int(np.isfinite(diff).sum())
    for source in sorted(set(data["source"])):
        numbers[f"n_stations_{source}"] = int((data["source"][keep] == source).sum())
    numbers["mean_obs"] = float(np.nanmean(obs))
    numbers["min_obs"] = float(np.nanmin(obs))
    numbers["max_obs"] = float(np.nanmax(obs))
    for name, err in ((clim_name, clim_err), (hybrid_name, hybrid_err)):
        numbers[f"mean_error_{name}"] = float(np.nanmean(err))
        numbers[f"mean_abs_error_{name}"] = float(np.nanmean(abs(err)))
    numbers["n_stations_hybrid_error_smaller"] = int((diff < 0).sum())
    numbers["n_stations_hybrid_error_larger"] = int((diff > 0).sum())
    numbers["mean_abs_error_difference_hybrid_minus_clim"] = float(np.nanmean(diff))
    numbers["colour_limit_errors"] = vmax_err
    numbers["colour_limit_mae_difference"] = vmax_diff
    for name in (clim_name, hybrid_name):
        numbers[f"expver_{name}"] = str(data["expver"][name])
    return numbers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    folder = paths.data_path("fig04", cli_value=args.data_dir)
    data = read_data(folder)
    clim_name, hybrid_name = style.FIGURE_EXPERIMENT_ORDER["fig04"]
    keep, n_no_obs, n_low_obs = select_stations(
        data["lon"], data["lat"], data["obs"], data["obs3h"],
        data["model3h"][clim_name], data["model3h"][hybrid_name])

    out_png = paths.output_path("fig04_synop_ghi_error_map.png")
    titles = make_figure(data["lon"][keep], data["lat"][keep], data["obs"][keep],
                         data["model"][clim_name][keep], data["model"][hybrid_name][keep], out_png)
    numbers = key_numbers(data, keep, n_no_obs, n_low_obs, titles)
    with open(paths.output_path("fig04_numbers.json"), "w") as f:
        json.dump(numbers, f, indent=2)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
