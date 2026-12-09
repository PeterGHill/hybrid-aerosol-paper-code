#!/usr/bin/env python
"""Fig. 12: scores of the 440 nm AOD forecasts against AERONET as a function of forecast range.

Six panels: bias (top row), RMSE (middle row) and mean temporal correlation (bottom row) for
DJF 2024/25 (left column) and JJA 2024 (right column), for COMPO, COMPO-CYC, HYBRID, HYBRID-CYC
and CLIM.  The scores are global means over all AERONET sites with data (Voronoi weighted) of
24 h pre-meaned values.  The two panels of a row share the y axis range.  Reads
``<data-dir>/fig12/fig12_aod440_scores_vs_forecast_range.nc`` (made by
``preprocess/seasonal_aod.py``).

Writes ``output/fig12_aod_scores_vs_forecast_range.png`` and ``output/fig12_numbers.json``.

Usage:  python figures/fig12_aod_scores_vs_forecast_range.py [--data-dir DIR]
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from hybaer import paths, style  # noqa: E402

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from netCDF4 import Dataset  # noqa: E402

DATA_FILE = ("fig12", "fig12_aod440_scores_vs_forecast_range.nc")
PNG_NAME = "fig12_aod_scores_vs_forecast_range.png"
JSON_NAME = "fig12_numbers.json"

#: Rows: (variable in the data file, name in the panel titles and y labels, key in the numbers file).
ROWS = [("bias", "Bias", "bias"),
        ("rms", "RMSE", "rmse"),
        ("mean_temporal_corr", "Correlation", "correlation")]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    with Dataset(paths.data_path(*DATA_FILE, cli_value=args.data_dir)) as ds:
        ds.set_auto_mask(False)
        season_keys = [str(s) for s in ds["season_key"][:]]
        experiments = [str(e) for e in ds["experiment"][:]]
        forecast_range = np.asarray(ds["forecast_range"][:])
        scores = {name: np.asarray(ds[name][:]) for name, _, _ in ROWS}   # [season, experiment, range]
        n_sites = np.asarray(ds["n_sites"][:])

    colours = {e: style.colour(e, "fig12") for e in experiments}
    markers = style.FIG12_MARKERS

    plt.rcParams.update({"font.size": 14})
    fig = plt.figure(constrained_layout=True, figsize=(12, 10))
    numbers = {}
    for row, (name, title_word, key) in enumerate(ROWS):
        row_axes = []
        for col, season in enumerate(season_keys):
            ax = fig.add_subplot(len(ROWS), len(season_keys), 1 + row * len(season_keys) + col)
            row_axes.append(ax)
            for i, experiment in enumerate(experiments):
                values = scores[name][col, i]
                ax.plot(forecast_range, values, color=colours[experiment], marker=markers[experiment],
                        label=experiment)
                numbers[f"{key}_{season}_{experiment}_first"] = float(values[0])
                numbers[f"{key}_{season}_{experiment}_last"] = float(values[-1])
            ax.set_xlabel("Forecast Range (hr)")
            ax.set_ylabel(title_word)
            ax.set_title(f"({chr(97 + row * len(season_keys) + col)}) {season} - {title_word}")
            ax.grid(True, alpha=0.3)
        ymin = min(ax.get_ylim()[0] for ax in row_axes)
        ymax = max(ax.get_ylim()[1] for ax in row_axes)
        for ax in row_axes:
            ax.set_ylim(ymin, ymax)
        numbers[f"ylim_{key}_min"], numbers[f"ylim_{key}_max"] = float(ymin), float(ymax)

    handles, labels = fig.axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=min(len(labels), 5), bbox_to_anchor=(0.5, 0.01))
    fig.tight_layout(rect=[0.0, 0.06, 1.0, 1.0])

    # Sites and sample sizes, and the values quoted in the text (main.html, "Aerosol Statistics"):
    # first-day (forecast range 13.5 h) RMSE reduction and correlation ratio of HYBRID relative to CLIM.
    for k, season in enumerate(season_keys):
        numbers[f"n_sites_{season}"] = int(n_sites[k, 0])
        numbers[f"first_forecast_range_{season}_hours"] = float(forecast_range[0])
    ref = experiments.index("CLIM")
    for k, season in enumerate(season_keys):
        for experiment in ("HYBRID", "HYBRID-CYC"):
            i = experiments.index(experiment)
            rmse = scores["rms"][k]
            corr = scores["mean_temporal_corr"][k]
            numbers[f"text_{season}_{experiment}_rmse_reduction_pct_first_range"] = float(
                100.0 * (rmse[ref, 0] - rmse[i, 0]) / rmse[ref, 0])
            numbers[f"text_{season}_{experiment}_correlation_ratio_to_CLIM_first_range"] = float(
                corr[i, 0] / corr[ref, 0])

    out_png = paths.output_path(PNG_NAME)
    fig.savefig(out_png)
    plt.close(fig)
    with open(paths.output_path(JSON_NAME), "w") as f:
        json.dump(numbers, f, indent=2, sort_keys=True)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
