#!/usr/bin/env python
"""Figure 10: top-of-atmosphere shortwave flux along EarthCARE frame 01242D, 16 August 2024: BBR and models.

(a) all-sky and (b) clear-sky shortwave flux reflected at the top of the atmosphere, (c, d) EarthCARE minus
model, latitudes 60 to 30 N.  EarthCARE: BBR effective solar flux, taken from the BBR sample nearest to each
model track point and smoothed with a 30-point running mean; the clear-sky curve keeps only samples that are
not cloudy (flux below 400 W m-2 and not more than 10 % above the minimum within a 100-sample window), and is
smoothed again.  Models (COMPO, COMPO-CYC, HYBRID, HYBRID-CYC, CLIM): incoming minus net solar flux at the top
of the atmosphere (all-sky; clear-sky from the additional clear-sky radiation calculation) of forecasts started
at 00 UTC on 16 August.  Legend of (a): bias, RMSE and correlation (model minus EarthCARE, all track points
where both exist) in W m-2, W m-2 and 1.

Reads ``<data-dir>/fig10/wildfire_toa_sw_flux_fc_offset0.nc`` (made by ``preprocess/wildfire_case.py``) and
the ESA EarthCARE file ALL_DF__2B in ``--earthcare-dir`` (get it with ``tools/download_earthcare.py``).  Writes
``output/fig10_toa_flux.png`` and ``output/fig10_numbers.json``.

Data provided by the European Space Agency (ESA).

Usage:  python figures/fig10_toa_flux.py --earthcare-dir DIR [--data-dir DIR]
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
from preprocess import earthcare_obs  # noqa: E402

DATA_FILE = "wildfire_toa_sw_flux_fc_offset0.nc"
LAT_RANGE = [60, 30]
SMOOTH_WINDOW = 30
FIGSIZE = (11, 9)
DPI = 150
#: the original figure was drawn after other plot functions had set the font size to 11
FONT_SIZE = 11
CLEAR_YLIM = [50, 250]
CLEAR_DIFF_YLIM = [-150, 75]


def read_data(path):
    with netCDF4.Dataset(path) as ds:
        return {
            "experiments": [str(e) for e in ds.variables["experiment"][:]],
            "lat": np.ma.getdata(ds.variables["latitude"][:]),
            "lon": np.ma.getdata(ds.variables["longitude"][:]),
            "dn": np.ma.getdata(ds.variables["flux_dn_sw_toa"][:]),
            "net": np.ma.getdata(ds.variables["flux_net_sw_toa"][:]),
            "net_clear": np.ma.getdata(ds.variables["flux_net_sw_toa_clear"][:]),
        }


def metrics(ec_vals, model_vals):
    """Bias, RMSE and correlation of model minus EarthCARE where both are finite (original ``_metrics_for_legend``)."""
    mask = np.isfinite(ec_vals) & np.isfinite(model_vals)
    if np.count_nonzero(mask) < 2:
        return np.nan, np.nan, np.nan, int(np.count_nonzero(mask))
    diff = model_vals[mask] - ec_vals[mask]
    return (np.nanmean(diff), np.sqrt(np.nanmean(diff * diff)), np.corrcoef(ec_vals[mask], model_vals[mask])[0, 1],
            int(np.count_nonzero(mask)))


def legend_text(values):
    return "nan; nan; nan" if np.isnan(values[0]) else f"{values[0]:.2f}; {values[1]:.2f}; {values[2]:.2f}"


def earthcare_on_track(bbr, lat, lon):
    """BBR flux and clear-sky mask of the BBR sample nearest to each model track point, smoothed as in the paper."""
    clear = earthcare_obs.bbr_clear_mask(bbr["flux"])
    index = earthcare_obs.nearest_indices(bbr["lat"], bbr["lon"], lat, lon)
    flux, clear = bbr["flux"][index], clear[index]
    all_sky = earthcare_obs.running_nanmean(flux, SMOOTH_WINDOW)
    flux = flux.copy()
    flux[clear == 0] = np.nan
    clear_sky = earthcare_obs.running_nanmean(flux, SMOOTH_WINDOW)
    clear_sky[clear == 0] = np.nan
    clear_sky = earthcare_obs.running_nanmean(clear_sky, SMOOTH_WINDOW)
    return all_sky, clear_sky


def make_figure(data, ec_all, ec_clear, path):
    plt.rcParams.update({"font.size": FONT_SIZE})
    lat = data["lat"]
    fig, axes = plt.subplots(2, 2, figsize=FIGSIZE, constrained_layout=True)
    results = {}
    up = {name: data["dn"][i] - data["net"][i] for i, name in enumerate(data["experiments"])}
    up_clear = {name: data["dn"][i] - data["net_clear"][i] for i, name in enumerate(data["experiments"])}

    ax = axes[0, 0]
    ax.plot(lat, ec_all, "ko-", linewidth=2, markersize=3, label="EarthCARE")
    for name in data["experiments"]:
        results[name] = metrics(ec_all, up[name])
        ax.plot(lat, up[name], "-", linewidth=2, color=style.colour(name, "fig10"),
                label=f"{name} ({legend_text(results[name])})")
    ax.set_ylabel("Shortwave Flux (W m⁻²)", fontsize=12)
    ax.set_title("(a) TOA Shortwave Flux")
    ax.legend(loc="best", fontsize=12)

    ax = axes[0, 1]
    ax.plot(lat, ec_clear, "ko-", linewidth=2, markersize=3, label="EarthCARE")
    results_clear = {}
    for name in data["experiments"]:
        results_clear[name] = metrics(ec_clear, up_clear[name])
        ax.plot(lat, up_clear[name], "-", linewidth=2, color=style.colour(name, "fig10"),
                label=f"{name} ({legend_text(results_clear[name])})")
    ax.set_ylabel("Clear-sky Shortwave Flux (W m⁻²)", fontsize=12)
    ax.set_title("(b) TOA Clear-sky Shortwave Flux")
    ax.set_ylim(CLEAR_YLIM)

    ax = axes[1, 0]
    for name in data["experiments"]:
        ax.plot(lat, up[name] - ec_all, "-", linewidth=2, color=style.colour(name, "fig10"), label=name)
    ax.set_ylabel("EarthCARE - Model (W m⁻²)", fontsize=12)
    ax.set_title("(c) TOA Shortwave Flux Difference")

    ax = axes[1, 1]
    for name in data["experiments"]:
        ax.plot(lat, up_clear[name] - ec_clear, "-", linewidth=2, color=style.colour(name, "fig10"), label=name)
    ax.set_ylabel("EarthCARE - Model (W m⁻²)", fontsize=12)
    ax.set_title("(d) TOA Clear-sky Shortwave Flux Difference")
    ax.set_ylim(CLEAR_DIFF_YLIM)

    for ax in axes.ravel():
        ax.grid(True, alpha=0.3)
        ax.set_xlim(LAT_RANGE)
    for ax in axes[1]:
        ax.axhline(y=0, color="black", linestyle="--", linewidth=1)
        ax.set_xlabel("Latitude (°N)", fontsize=12)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return results, results_clear


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--earthcare-dir", required=True, type=Path,
                        help="folder with the ESA EarthCARE file ALL_DF__2B (tools/download_earthcare.py)")
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    data = read_data(paths.data_path("fig10", DATA_FILE, cli_value=args.data_dir))
    ec_all, ec_clear = earthcare_on_track(earthcare_obs.read_bbr(args.earthcare_dir), data["lat"], data["lon"])
    png = paths.output_path("fig10_toa_flux.png")
    results, results_clear = make_figure(data, ec_all, ec_clear, png)

    numbers = {
        "panel_titles": ["(a) TOA Shortwave Flux", "(b) TOA Clear-sky Shortwave Flux",
                         "(c) TOA Shortwave Flux Difference", "(d) TOA Clear-sky Shortwave Flux Difference"],
        "legend_labels": ["EarthCARE"] + [f"{n} ({legend_text(results[n])})" for n in data["experiments"]],
        "clear_sky_legend_text": {n: legend_text(results_clear[n]) for n in data["experiments"]},
        "latitude_range": LAT_RANGE,
        "smoothing_window": SMOOTH_WINDOW,
        "clear_sky_ylim": CLEAR_YLIM,
        "clear_sky_difference_ylim": CLEAR_DIFF_YLIM,
        "earthcare_clear_sky_points": int(np.count_nonzero(np.isfinite(ec_clear))),
        "acknowledgement": earthcare_obs.ACKNOWLEDGEMENT,
    }
    for sky, table in (("all_sky", results), ("clear_sky", results_clear)):
        for name, (bias, rmse, corr, count) in table.items():
            numbers[f"bias_{sky}_{name}_W_m-2"] = float(bias)
            numbers[f"rmse_{sky}_{name}_W_m-2"] = float(rmse)
            numbers[f"corr_{sky}_{name}"] = float(corr)
            numbers[f"points_{sky}_{name}"] = count
    with open(paths.output_path("fig10_numbers.json"), "w") as f:
        json.dump(numbers, f, indent=2)
    print(f"wrote {png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
