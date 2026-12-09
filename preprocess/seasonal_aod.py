#!/usr/bin/env python
"""Figure data for Figs 11 and 12: seasonal mean AOD maps and AOD scores against AERONET.

Reads locally cached files only (no MARS, no network) and writes two small NetCDF files:

    <data-dir>/fig11/fig11_seasonal_mean_aod550.nc
        Season-mean total aerosol optical depth at 550 nm of the CLIM, HYBRID and COMPO
        experiments for DJF 2024/25 and JJA 2024 on the plotted 1 degree grid (180 x 360).
        The mean is taken over the first forecast day (daily mean of T+0 ... T+21 h, 3-hourly
        steps) of the forecasts started at 00 UTC on every day of the season.
    <data-dir>/fig12/fig12_aod440_scores_vs_forecast_range.nc
        Global Voronoi-weighted scores of the 440 nm AOD (24 h pre-meaned) against AERONET
        (bias, RMSE, mean temporal correlation, plus sample counts and site numbers) as a
        function of forecast range for the five experiments COMPO, COMPO-CYC, HYBRID,
        HYBRID-CYC and CLIM in DJF 2024/25 and JJA 2024.  The score tables are read from the
        ``stats_fcr_*`` files written by the ECMWF ver0d verification tool.

The calculations follow ``eval_model_aer_rad_clim.plot_two_season_model_aod_comparison`` and
``make_ver0d_fc_range_plots.plot_stats_vs_fcrange`` of the original code
(the authors' ``$HOME/python``; see ``retrieval/seasonal_aod.md`` for how the cached inputs were made).

Usage (the defaults are the ECMWF locations of the cached inputs; ``$PERM`` is the ECMWF
environment variable of the personal permanent file system, expanded when the script runs):

    python preprocess/seasonal_aod.py --data-dir $PERM/hybrid-aerosol-paper-data
"""

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

import netCDF4
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from hybaer import paths  # noqa: E402

DEFAULT_TOA_DIR = "$PERM/IFS_out/TOA_radiation"
DEFAULT_VER0D_DIR = "$PERM/ver0D/data/mode_aod/results/exptsets"
CLASS = "rd"                       # MARS class of the experiments
STAT_VERSION = "440_24hrs"         # 440 nm, 24 h pre-meaned values

FIG11_FILE = ("fig11", "fig11_seasonal_mean_aod550.nc")
FIG12_FILE = ("fig12", "fig12_aod440_scores_vs_forecast_range.nc")

#: Experiment order of the two figures (make_all_plots_for_paper.py:48-65, :540, :557).
FIG11_MODELS = ("CLIM", "HYBRID", "COMPO")
FIG12_EXPERIMENTS = ("COMPO", "COMPO-CYC", "HYBRID", "HYBRID-CYC", "CLIM")

#: Season key -> label, period and expver of every experiment (make_all_plots_for_paper.py:48-65,
#: :514-536).  ``exptset`` is the ver0d experiment-set folder (expvers joined by "-" in dict order).
SEASONS = {
    "DJF": dict(label="DJF 2024/25", start="2024-12-01", end="2025-02-28", ver0d_period="20241201-20250228",
                expver={"COMPO": "j31g", "COMPO-CYC": "j31h", "HYBRID": "jdd2",
                        "HYBRID-CYC": "jdd3", "CLIM": "j3ch"}),
    "JJA": dict(label="JJA 2024", start="2024-06-01", end="2024-08-31", ver0d_period="20240601-20240831",
                expver={"COMPO": "j25m", "COMPO-CYC": "j2l4", "HYBRID": "jdcy",
                        "HYBRID-CYC": "jdd1", "CLIM": "j2l5"}),
}

#: Columns of the ``stats_fcr_*.dat`` files (make_ver0d_fc_range_plots.py:138).
STATS_COLUMNS = ["forecast_range", "nsample", "total_weight", "mean_fc", "mean_ob", "mean_fc2", "mean_ob2",
                 "mean_fcob", "bias", "rms", "mnmb", "fge", "corr", "median_ob", "median_fc",
                 "mean_temporal_corr", "mean_temporal_stdev_ratio", "mean_temporal_bias",
                 "total_temporal_weight", "total_temporal_nsample"]

SOURCE_FIG11 = (
    "ECMWF IFS cycle 49R1 forecasts (TL511 experiments, 137 levels, MARS class rd, stream oper, type fc): total "
    "aerosol optical depth at 550 nm (parameter 207.210) retrieved from MARS on a 0.25 degree grid, "
    "interpolated linearly to a 1 degree grid (latitude -89.5 ... 89.5, longitude 0.5 ... 359.5), averaged "
    "over the forecast steps 0 ... 21 h (first forecast day) and then over the forecasts started at 00 UTC "
    "on every day of the season; processed by preprocess/seasonal_aod.py. Released under CC-BY-4.0."
)
SOURCE_FIG12 = (
    "Scores of the forecast 440 nm aerosol optical depth of ECMWF IFS cycle 49R1 experiments (MARS class rd) "
    "against AERONET Version 3 Level 2.0 sun-photometer AOD (ob_source aeronet_2.0; Giles et al., 2019, "
    "doi:10.5194/amt-12-169-2019), calculated with the ECMWF ver0d verification tool (v0d_verify aod, "
    "global area, Voronoi site weighting, 24 h pre-meaning, forecasts started at 00 UTC) and read from its "
    "stats_fcr files by preprocess/seasonal_aod.py. We thank the AERONET principal investigators and their "
    "staff for establishing and maintaining the sites. Released under CC-BY-4.0."
)


# ----------------------------------------------------------------- Fig 11 ---
def read_day1_aod(path):
    """Return ``(aod, lat, lon)`` of the first forecast day from one cached AOD file.

    The file ``<date>_rd-<expver>_aod550.nc`` holds one daily-mean map per forecast day
    (dimension ``time``); the first one (T+0 ... T+21 h) is used, as the original code does
    for ``lead_time=0`` (eval_model_aer_rad_clim.py:1877-1908 ``_extract_aod_daily_mean``, case 2).
    """
    with netCDF4.Dataset(path) as ds:
        var = ds["aod550"]
        if var.dimensions != ("time", "latitude", "longitude"):
            raise ValueError(f"{path}: unexpected dimensions {var.dimensions}")
        return (np.ma.filled(var[0], np.nan).astype(np.float64),
                np.asarray(ds["latitude"][:], dtype=np.float64),
                np.asarray(ds["longitude"][:], dtype=np.float64))


def season_mean_aod(toa_dir, expver, start, end):
    """Mean over the dates of a season of the first-forecast-day AOD map (float64).

    Returns the mean map, latitude, longitude and the number of dates.  A missing file stops
    the calculation: every date of the two seasons is cached, so a gap would be a data error.
    """
    folder = Path(toa_dir) / f"{CLASS}-{expver}"
    maps, lat, lon = [], None, None
    for date in pd.date_range(start, end, freq="D"):
        path = folder / f"{date:%Y-%m-%d}_{CLASS}-{expver}_aod550.nc"
        field, flat, flon = read_day1_aod(path)
        if lat is None:
            lat, lon = flat, flon
        elif not (np.array_equal(lat, flat) and np.array_equal(lon, flon)):
            raise ValueError(f"{path}: grid differs from the first file")
        maps.append(field)
    stack = np.stack(maps)
    with np.errstate(all="ignore"):
        mean = np.nanmean(stack, axis=0)       # NaN where all dates are NaN
    return mean, lat, lon, len(maps)


def build_fig11(toa_dir):
    """Season-mean maps ``[season, model, lat, lon]`` plus the metadata arrays."""
    fields, counts, grid = [], [], None
    for key, s in SEASONS.items():
        row_f, row_n = [], []
        for model in FIG11_MODELS:
            print(f"[fig11] {key} {model} ({s['expver'][model]})", flush=True)
            mean, lat, lon, n = season_mean_aod(toa_dir, s["expver"][model], s["start"], s["end"])
            if grid is None:
                grid = (lat, lon)
            elif not (np.array_equal(grid[0], lat) and np.array_equal(grid[1], lon)):
                raise ValueError("experiments are on different grids")
            row_f.append(mean)
            row_n.append(n)
        fields.append(row_f)
        counts.append(row_n)
    return np.array(fields), np.array(counts, dtype=np.int32), grid


# ----------------------------------------------------------------- Fig 12 ---
def read_stats_file(path):
    """Read a ver0d ``stats_fcr`` file: returns ``(columns, header)``.

    ``columns`` maps the column names to arrays (one value per forecast range) and
    ``header`` maps the ``#key=value`` lines to strings.
    """
    header = {}
    with open(path) as f:
        for line in f:
            if not line.startswith("#"):
                break
            key, _, value = line[1:].rstrip("\n").partition("=")
            header[key] = value
    names = header["column_titles"].split(",")
    if names != STATS_COLUMNS:
        raise ValueError(f"{path}: unexpected columns {names}")
    table = np.loadtxt(path, delimiter=",", ndmin=2)
    return {name: table[:, i] for i, name in enumerate(names)}, header


def stats_path(ver0d_dir, season, experiment):
    """Path of the global 440 nm, 24 h score file (make_all_plots_for_paper.py:514-536)."""
    s = SEASONS[season]
    exptset = "-".join(s["expver"][e] for e in FIG12_EXPERIMENTS)
    expver = s["expver"][experiment]
    period = s["ver0d_period"]
    return (Path(ver0d_dir) / exptset / period / "stat_data"
            / f"stats_fcr_{expver}_global_{period}_{STAT_VERSION}.dat")


def build_fig12(ver0d_dir):
    """Score arrays ``[season, experiment, forecast_range]`` and metadata from the stats files."""
    out = {name: [] for name in ("bias", "rms", "mean_temporal_corr", "nsample", "total_weight",
                                 "total_temporal_nsample")}
    nsites, forecast_range, sites, meta = [], None, {}, {}
    for season, s in SEASONS.items():
        rows = {name: [] for name in out}
        nsites_row = []
        for experiment in FIG12_EXPERIMENTS:
            path = stats_path(ver0d_dir, season, experiment)
            print(f"[fig12] {season} {experiment}: {path.name}", flush=True)
            cols, header = read_stats_file(path)
            if header["fc_expid"] != s["expver"][experiment]:
                raise ValueError(f"{path}: fc_expid {header['fc_expid']} != {s['expver'][experiment]}")
            if forecast_range is None:
                forecast_range = cols["forecast_range"]
            elif not np.array_equal(forecast_range, cols["forecast_range"]):
                raise ValueError(f"{path}: forecast ranges differ")
            for name in rows:
                rows[name].append(cols[name])
            nsites_row.append(int(header["nsites_actual"]))
            site_list = header["sites_actual"].split(",")
            if season not in sites:
                sites[season] = site_list
            elif sites[season] != site_list:
                raise ValueError(f"{path}: site list differs between the experiments of {season}")
            for key in ("ob_source", "ob_field_used", "fc_field_used", "v0d_version", "site_weighting",
                        "fc_range_premeaning_bins", "premeaning_period", "area_title"):
                value = header[key]
                if meta.setdefault((season, key), value) != value:
                    raise ValueError(f"{path}: header '{key}' differs between experiments")
        for name in out:
            out[name].append(rows[name])
        nsites.append(nsites_row)
    return ({k: np.array(v) for k, v in out.items()}, np.array(nsites, dtype=np.int32),
            forecast_range, sites, meta)


# ----------------------------------------------------------------- output ---
def _str_var(ds, name, dims, values, **attrs):
    var = ds.createVariable(name, str, dims)
    for idx, value in np.ndenumerate(np.asarray(values, dtype=object)):
        var[idx] = str(value)
    var.setncatts(attrs)
    return var


def _global_attrs(ds, title, source):
    ds.setncatts({
        "title": title,
        "source": source,
        "Conventions": "CF-1.8",
        "licence": "CC-BY-4.0",
        "history": f"created {dt.datetime.now(dt.timezone.utc):%Y-%m-%d} by preprocess/seasonal_aod.py",
    })


def _season_vars(ds):
    ds.createDimension("season", len(SEASONS))
    keys = list(SEASONS)
    _str_var(ds, "season", ("season",), [SEASONS[k]["label"] for k in keys], long_name="season label")
    _str_var(ds, "season_key", ("season",), keys, long_name="season key")
    _str_var(ds, "period_start", ("season",), [SEASONS[k]["start"] for k in keys],
             long_name="first initial date of the forecasts (00 UTC)")
    _str_var(ds, "period_end", ("season",), [SEASONS[k]["end"] for k in keys],
             long_name="last initial date of the forecasts (00 UTC)")


def write_fig11(fields, counts, grid, outfile):
    """Write the Fig 11 NetCDF file."""
    lat, lon = grid
    outfile.parent.mkdir(parents=True, exist_ok=True)
    with netCDF4.Dataset(outfile, "w", format="NETCDF4") as ds:
        _global_attrs(ds, "Fig 11: season-mean 550 nm AOD of the CLIM, HYBRID and COMPO experiments",
                      SOURCE_FIG11)
        ds.createDimension("model", len(FIG11_MODELS))
        ds.createDimension("latitude", lat.size)
        ds.createDimension("longitude", lon.size)
        _season_vars(ds)
        _str_var(ds, "model", ("model",), FIG11_MODELS, long_name="experiment name")
        _str_var(ds, "expver", ("season", "model"),
                 [[SEASONS[k]["expver"][m] for m in FIG11_MODELS] for k in SEASONS],
                 long_name="MARS expver (class rd) of the experiment")
        v = ds.createVariable("latitude", "f8", ("latitude",))
        v[:] = lat
        v.setncatts({"units": "degrees_north", "standard_name": "latitude"})
        v = ds.createVariable("longitude", "f8", ("longitude",))
        v[:] = lon
        v.setncatts({"units": "degrees_east", "standard_name": "longitude"})
        v = ds.createVariable("aod550", "f8", ("season", "model", "latitude", "longitude"),
                              zlib=True, complevel=4, shuffle=True, fill_value=np.nan)
        v[:] = fields
        v.setncatts({"units": "1", "long_name": "season mean total aerosol optical depth at 550 nm, "
                     "first forecast day (T+0 ... T+21 h)", "coordinates": "expver"})
        v = ds.createVariable("n_dates", "i4", ("season", "model"))
        v[:] = counts
        v.long_name = "number of forecast start dates in the mean"
    return outfile


def write_fig12(scores, nsites, forecast_range, sites, meta, outfile):
    """Write the Fig 12 NetCDF file."""
    outfile.parent.mkdir(parents=True, exist_ok=True)
    nsite_max = max(len(v) for v in sites.values())
    with netCDF4.Dataset(outfile, "w", format="NETCDF4") as ds:
        _global_attrs(ds, "Fig 12: scores of the 440 nm AOD against AERONET as a function of forecast range",
                      SOURCE_FIG12)
        ds.setncatts({
            "observations": "AERONET Version 3 Level 2.0 AOD (ob_source=aeronet_2.0), 440 nm; "
                            "Giles et al. (2019) doi:10.5194/amt-12-169-2019. We thank the AERONET principal "
                            "investigators and their staff for establishing and maintaining the sites.",
            "statistics": "Global mean over all AERONET sites with data, Voronoi-weighted; bias = mean(forecast "
                          "- observation); rmse = root mean square error; mean_temporal_correlation = "
                          "Voronoi-weighted mean over sites of the temporal correlation. Values are for "
                          "forecast-observation pairs pre-meaned over 24 h (3-hourly forecast steps)",
            "verification_tool": f"ECMWF ver0d {meta[('DJF', 'v0d_version')]} (DJF) / "
                                 f"{meta[('JJA', 'v0d_version')]} (JJA), v0d_verify aod",
        })
        ds.createDimension("experiment", len(FIG12_EXPERIMENTS))
        ds.createDimension("forecast_range", forecast_range.size)
        ds.createDimension("site", nsite_max)
        _season_vars(ds)
        _str_var(ds, "experiment", ("experiment",), FIG12_EXPERIMENTS, long_name="experiment name")
        _str_var(ds, "expver", ("season", "experiment"),
                 [[SEASONS[k]["expver"][e] for e in FIG12_EXPERIMENTS] for k in SEASONS],
                 long_name="MARS expver (class rd) of the experiment")
        v = ds.createVariable("forecast_range", "f8", ("forecast_range",))
        v[:] = forecast_range
        v.setncatts({"units": "hours", "long_name": "forecast range (centre of the 24 h bin)",
                     "bins": meta[("DJF", "fc_range_premeaning_bins")]})
        dims = ("season", "experiment", "forecast_range")
        for name, long_name, units in (
                ("bias", "bias of the 440 nm AOD against AERONET (forecast minus observation)", "1"),
                ("rms", "root mean square error of the 440 nm AOD against AERONET", "1"),
                ("mean_temporal_corr", "mean temporal correlation of the 440 nm AOD with AERONET", "1"),
                ("nsample", "number of forecast-observation pairs", "1"),
                ("total_weight", "sum of the Voronoi site weights of the pairs", "1"),
                ("total_temporal_nsample", "number of pairs entering the temporal correlation", "1")):
            v = ds.createVariable(name, "f8", dims, fill_value=np.nan)
            v[:] = scores[name]
            v.setncatts({"units": units, "long_name": long_name})
        ds["rms"].setncatts({"comment": "plotted as 'RMSE' in Fig 12"})
        ds["mean_temporal_corr"].setncatts({"comment": "plotted as 'Correlation' in Fig 12"})
        v = ds.createVariable("n_sites", "i4", ("season", "experiment"))
        v[:] = nsites
        v.long_name = "number of AERONET sites with data (nsites_actual of the ver0d output)"
        names = [sites[k] + [""] * (nsite_max - len(sites[k])) for k in SEASONS]
        _str_var(ds, "site_name", ("season", "site"), names,
                 long_name="AERONET sites with data (same for all experiments of a season; empty = unused)")
    return outfile


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    parser.add_argument("--toa-dir", default=DEFAULT_TOA_DIR,
                        help="folder with the rd-<expver>/ caches of daily AOD files "
                             f"<date>_rd-<expver>_aod550.nc (default: {DEFAULT_TOA_DIR}; $PERM is "
                         "expanded at run time)")
    parser.add_argument("--ver0d-dir", default=DEFAULT_VER0D_DIR,
                        help="ver0d results folder holding <exptset>/<period>/stat_data/stats_fcr_*.dat "
                             f"(default: {DEFAULT_VER0D_DIR}; $PERM is expanded at run time)")
    args = parser.parse_args(argv)
    toa_dir = os.path.expandvars(os.path.expanduser(args.toa_dir))
    ver0d_dir = os.path.expandvars(os.path.expanduser(args.ver0d_dir))

    data_dir = paths.data_dir(args.data_dir)
    fields, counts, grid = build_fig11(toa_dir)
    scores, nsites, forecast_range, sites, meta = build_fig12(ver0d_dir)
    for f in (write_fig11(fields, counts, grid, data_dir.joinpath(*FIG11_FILE)),
              write_fig12(scores, nsites, forecast_range, sites, meta, data_dir.joinpath(*FIG12_FILE))):
        print(f"wrote {f} ({f.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
