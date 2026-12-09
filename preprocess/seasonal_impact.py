#!/usr/bin/env python
"""Figure data for Figs 13 and 14: seasonal forecast impact, HYBRID minus CLIM, 925 hPa.

Reads the cached IVER NetCDF forecast files, the operational-analysis NetCDF files and the
daily radiation caches (all local, no MARS, no network) and writes two small NetCDF files:

    <data-dir>/fig13/fig13_rmse_difference_925hPa.nc
        RMSE against the operational analysis of the CLIM and HYBRID forecasts and the
        normalised difference ``100 * (RMSE_HYBRID - RMSE_CLIM) / RMSE_CLIM`` (percent) of
        925 hPa temperature and 925 hPa vector wind at T+48 h and T+96 h, for DJF 2024/25
        and JJA 2024 (global, 2.5 degree grid).
    <data-dir>/fig14/fig14_mean_difference_925hPa.nc
        Season-mean HYBRID minus CLIM differences of the clear-sky net atmospheric radiative
        heating of forecast day 1 (1 degree grid), the 700-1000 hPa thickness, the 925 hPa
        geopotential height, meridional wind and zonal wind at T+24 h (2.5 degree grid), plus
        the season means of the two experiments for the 2.5 degree fields.

The calculations follow ``wam_plots.plot_wam_combined_two_model_two_season_maps`` of the
original code (the authors' ``$HOME/python/wam_plots.py``, see ``retrieval/seasonal_impact.md``):
the same time selection, ``nearest`` step/level selection, float32 means, and the same RMSE
definitions.  Nothing is smoothed, masked or hatched in the figures, so no mask is stored.

Usage (defaults are the ECMWF locations of the cached inputs; ``$PERM`` is the ECMWF
environment variable of the personal permanent file system, expanded when the script runs):

    python preprocess/seasonal_impact.py --data-dir $PERM/hybrid-aerosol-paper-data
"""

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from hybaer import paths  # noqa: E402

DEFAULT_IVER_DIR = "$PERM/iver/grib"
DEFAULT_TOA_DIR = "$PERM/IFS_out/TOA_radiation"
ANALYSIS_NAME = "0001_49R1_Tco399_hybrid_aerosol_impact_{season}_an.nc"

#: season key -> label, period, CLIM and HYBRID experiment ids (make_all_plots_for_paper.py:48-65, :507)
SEASONS = {
    "DJF": dict(label="DJF 2024/25", start="2024-12-01", end="2025-02-28", clim="j3ch", hybrid="jdd2",
                analysis_season="DJF24"),
    "JJA": dict(label="JJA 2024", start="2024-06-01", end="2024-08-31", clim="j2l5", hybrid="jdcy",
                analysis_season="JJA24"),
}
LEVEL_HPA = 925.0
G0 = 9.81                      # as in the original code (wam_plots.py:220)
UNIX_EPOCH_JULIAN_DAY = 2440587.5
CLASS = "rd"                   # MARS class of the experiments

SOURCE_COMMON = (
    "ECMWF IFS cycle 49R1 forecasts (TL511 experiments, 137 levels, class rd): CLIM and HYBRID aerosol "
    "experiments; verifying fields: ECMWF operational analysis (class od, stream oper, "
    "type an, expver 0001). Fields were extracted from MARS with the IVER verification tool "
    "(2.5 degree grid, 15 pressure levels) and processed by preprocess/seasonal_impact.py. "
    "Operational analysis and derived fields are released under CC-BY-4.0."
)


# ----------------------------------------------------------------- readers
def decode_julian_day(values):
    """Astronomical Julian day -> numpy datetime64[s] (make_iver_plot.py:66)."""
    seconds = np.rint((np.asarray(values, dtype=np.float64) - UNIX_EPOCH_JULIAN_DAY) * 86400.0)
    return np.datetime64("1970-01-01T00:00:00") + seconds.astype("timedelta64[s]")


def open_iver(path):
    """Open an IVER NetCDF file with decoded ``julian_day`` (wam_plots.py:714-716)."""
    ds = xr.open_dataset(path, decode_times=False)
    return ds.assign_coords(julian_day=decode_julian_day(ds["julian_day"].values))


def select(ds, var, start, end, lead_hours, level_hpa):
    """Lazy ``[julian_day, lat, lon]`` selection of one variable, level and step."""
    sel = ds.sel(julian_day=slice(start, end))
    if sel.sizes.get("julian_day", 0) == 0:
        raise ValueError(f"no data in [{start}, {end}]")
    da = sel[var]
    if "level" in da.dims:
        da = da.sel(level=float(level_hpa), method="nearest")
    if lead_hours is not None:
        da = da.sel(step=float(lead_hours), method="nearest")
    elif "step" in da.dims:
        da = da.isel(step=0)
    return da


def mean_field(ds, var, start, end, lead_hours, level_hpa):
    """Time mean (float32, as the original) of a forecast field; returns values, lat, lon."""
    da = select(ds, var, start, end, lead_hours, level_hpa)
    mean = da.mean(dim="julian_day")
    return np.asarray(mean.values), mean["latitude"].values, mean["longitude"].values


def timeseries(ds, var, start, end, lead_hours, level_hpa):
    """Float64 time series ``[julian_day, lat, lon]`` and its dates."""
    da = select(ds, var, start, end, lead_hours, level_hpa)
    return np.asarray(da.values, dtype=np.float64), np.asarray(da["julian_day"].values)


# --------------------------------------------------------------- RMSE maths
def rmse(sim, sim_times, ana, ana_times, lead_hours, ana_v=None, sim_v=None):
    """RMSE (or vector RMSE if ``sim_v``/``ana_v`` given) against the analysis, over time.

    Forecast initial dates are shifted by the lead time and matched with the analysis dates
    (wam_plots.py:421-452).  Returns the field and the number of matched dates.
    """
    sim_t = np.asarray(sim_times).astype("datetime64[ns]")
    sim_t = sim_t + np.timedelta64(int(float(lead_hours) * 3600.0 * 1e9), "ns")
    ana_t = np.asarray(ana_times).astype("datetime64[ns]")
    common, isim, iana = np.intersect1d(sim_t, ana_t, return_indices=True)
    if common.size == 0:
        raise ValueError("no overlapping dates between forecast and analysis")
    diff2 = (sim[isim] - ana[iana]) ** 2
    if sim_v is not None:
        diff2 = diff2 + (sim_v[isim] - ana_v[iana]) ** 2
    return np.sqrt(np.nanmean(diff2, axis=0)), int(common.size)


def diff_pct(hybrid, control):
    """``100 * (hybrid - control) / control``, NaN where control is zero (wam_plots.py:454)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(control != 0.0, (hybrid - control) / control * 100.0, np.nan)


# ----------------------------------------------------------- radiation cache
def clearsky_heating_day1(toa_dir, exp, start, end):
    """Season mean of the day-1 clear-sky net atmospheric radiative heating (W m-2).

    Per date (init = valid date, lead 0) the accumulations of steps 0 and 1 of the cached
    ``<date>_rd-<exp>_<name>.nc`` files give mean fluxes over the first 24 h
    (eval_model_aer_rad_clim.py:2137-2156); the heating is defined as in
    wam_plots.py:104-106: ``SW = -(-tsrc_d + tisr_d) - ssrc_d`` and ``LW = -(-ttrc_d) - strc_d``,
    net = SW + LW (the ``tisr`` term is the same in both experiments and cancels in the
    difference).  Returns the mean field, latitude and longitude.
    """
    folder = Path(toa_dir) / f"{CLASS}-{exp}"
    names = ["tsrc", "tisr", "ssrc", "ttrc", "strc"]
    acc = None
    n = 0
    lat = lon = None
    for date in pd.date_range(start, end, freq="D"):
        flux = {}
        for name in names:
            f = folder / f"{date:%Y-%m-%d}_{CLASS}-{exp}_{name}.nc"
            if not f.exists():
                raise FileNotFoundError(f)
            with xr.open_dataset(f) as ds:
                da = ds[list(ds.data_vars)[0]].squeeze().load()
            flux[name] = (da.isel(step=1).values - da.isel(step=0).values) / (24 * 3600)
            if lat is None:
                lat, lon = da["latitude"].values, da["longitude"].values
        sw = -(-flux["tsrc"] + flux["tisr"]) - flux["ssrc"]
        lw = -(-flux["ttrc"]) - flux["strc"]
        net = sw + lw
        acc = net if acc is None else acc + net
        n += 1
    return acc / n, lat, lon


# ------------------------------------------------------------------- output
def _encode(ds):
    return {v: dict(zlib=True, complevel=4) for v in ds.data_vars if ds[v].dtype.kind == "f"}


def _season_arrays():
    keys = list(SEASONS)
    return dict(
        season=("season", np.array([SEASONS[k]["label"] for k in keys])),
        season_key=("season", np.array(keys)),
        experiment_clim=("season", np.array(["CLIM"] * len(keys))),
        experiment_hybrid=("season", np.array(["HYBRID"] * len(keys))),
        expver_clim=("season", np.array([SEASONS[k]["clim"] for k in keys])),
        expver_hybrid=("season", np.array([SEASONS[k]["hybrid"] for k in keys])),
        period_start=("season", np.array([SEASONS[k]["start"] for k in keys])),
        period_end=("season", np.array([SEASONS[k]["end"] for k in keys])),
    )


def _common_attrs(title):
    return {
        "title": title,
        "source": SOURCE_COMMON,
        "Conventions": "CF-1.8",
        "level_hPa": LEVEL_HPA,
        "difference_convention": "HYBRID minus CLIM",
        "licence": "CC-BY-4.0",
        "history": f"created {dt.datetime.now(dt.timezone.utc):%Y-%m-%d} by preprocess/seasonal_impact.py",
    }


def _field(values, dims, units, long_name):
    return xr.DataArray(values, dims=dims, attrs={"units": units, "long_name": long_name})


def _grid(ds_lat, ds_lon, lat_name="latitude", lon_name="longitude"):
    return {
        lat_name: (lat_name, np.asarray(ds_lat, dtype=np.float32),
                   {"units": "degrees_north", "standard_name": "latitude"}),
        lon_name: (lon_name, np.asarray(ds_lon, dtype=np.float32),
                   {"units": "degrees_east", "standard_name": "longitude"}),
    }


# -------------------------------------------------------------- Fig 13 / 14
def build(iver_dir, toa_dir, analysis_dir):
    mean = {}          # Fig 14 fields
    rms = {}           # Fig 13 fields
    grid = None
    grid_rad = None
    for key, s in SEASONS.items():
        start, end = s["start"], s["end"]
        runs = {}
        for role in ("clim", "hybrid"):
            exp = s[role]
            path = Path(iver_dir) / f"{exp}_fc.nc"
            print(f"[{key}] {role} {exp}: {path.name}", flush=True)
            ds = open_iver(path)
            z1000, lat, lon = mean_field(ds, "z", start, end, 24.0, 1000.0)
            z700, _, _ = mean_field(ds, "z", start, end, 24.0, 700.0)
            zlev, _, _ = mean_field(ds, "z", start, end, 24.0, LEVEL_HPA)
            vlev, _, _ = mean_field(ds, "v", start, end, 24.0, LEVEL_HPA)
            ulev, _, _ = mean_field(ds, "u", start, end, 24.0, LEVEL_HPA)
            series = {}
            for lead in (48.0, 96.0):
                for var in ("t", "u", "v"):
                    series[(var, lead)] = timeseries(ds, var, start, end, lead, LEVEL_HPA)
            ds.close()
            runs[role] = dict(thk=z700 - z1000, z=zlev, v=vlev, u=ulev, series=series)
            if grid is None:
                grid = (lat, lon)
            heat, rlat, rlon = clearsky_heating_day1(toa_dir, exp, start, end)
            runs[role]["heat"] = heat
            grid_rad = (rlat, rlon)
        mean[key] = runs

        ana_path = Path(analysis_dir) / ANALYSIS_NAME.format(season=s["analysis_season"])
        print(f"[{key}] analysis: {ana_path.name}", flush=True)
        ana = open_iver(ana_path)
        ana_ser = {var: timeseries(ana, var, start, end, None, LEVEL_HPA) for var in ("t", "u", "v")}
        ana.close()
        out = {}
        for lead in (48.0, 96.0):
            res = {}
            for role in ("clim", "hybrid"):
                ser = runs[role]["series"]
                t_sim, t_times = ser[("t", lead)]
                u_sim, _ = ser[("u", lead)]
                v_sim, _ = ser[("v", lead)]
                t_rmse, n = rmse(t_sim, t_times, ana_ser["t"][0], ana_ser["t"][1], lead)
                w_rmse, n2 = rmse(u_sim, t_times, ana_ser["u"][0], ana_ser["u"][1], lead,
                                  ana_v=ana_ser["v"][0], sim_v=v_sim)
                assert n == n2
                res[role] = (t_rmse, w_rmse, n)
            out[lead] = res
        rms[key] = out
        for role in runs:                      # free memory
            runs[role].pop("series")
    return mean, rms, grid, grid_rad


def write_fig14(mean, grid, grid_rad, outfile):
    keys = list(SEASONS)

    def stack(fn):
        return np.stack([fn(mean[k]) for k in keys]).astype(np.float32)

    coords = dict(_season_arrays())
    coords.update(_grid(*grid))
    coords.update(_grid(*grid_rad, lat_name="latitude_1deg", lon_name="longitude_1deg"))
    dims = ("season", "latitude", "longitude")
    dims_rad = ("season", "latitude_1deg", "longitude_1deg")
    data = {
        "heating_diff": _field(
            stack(lambda r: r["hybrid"]["heat"] - r["clim"]["heat"]), dims_rad, "W m-2",
            "HYBRID minus CLIM, clear-sky net atmospheric radiative heating, mean of forecast day 1 "
            "(T+0 to T+24h), 1 degree grid"),
        "thickness_diff": _field(
            stack(lambda r: (r["hybrid"]["thk"] - r["clim"]["thk"]) / G0), dims, "m",
            "HYBRID minus CLIM, z700 - z1000 thickness at T+24h"),
        "z925_diff": _field(
            stack(lambda r: (r["hybrid"]["z"] - r["clim"]["z"]) / G0), dims, "m",
            "HYBRID minus CLIM, 925 hPa geopotential height (geopotential / 9.81) at T+24h"),
        "v925_diff": _field(
            stack(lambda r: r["hybrid"]["v"] - r["clim"]["v"]), dims, "m s-1",
            "HYBRID minus CLIM, 925 hPa meridional wind at T+24h"),
        "u925_diff": _field(
            stack(lambda r: r["hybrid"]["u"] - r["clim"]["u"]), dims, "m s-1",
            "HYBRID minus CLIM, 925 hPa zonal wind at T+24h"),
    }
    for role in ("clim", "hybrid"):
        up = role.upper()
        data[f"thickness_mean_{role}"] = _field(
            stack(lambda r: r[role]["thk"] / G0), dims, "m", f"{up} season mean z700 - z1000 thickness at T+24h")
        data[f"z925_mean_{role}"] = _field(
            stack(lambda r: r[role]["z"] / G0), dims, "m", f"{up} season mean 925 hPa geopotential height at T+24h")
        data[f"v925_mean_{role}"] = _field(
            stack(lambda r: r[role]["v"]), dims, "m s-1", f"{up} season mean 925 hPa meridional wind at T+24h")
        data[f"u925_mean_{role}"] = _field(
            stack(lambda r: r[role]["u"]), dims, "m s-1", f"{up} season mean 925 hPa zonal wind at T+24h")
    ds = xr.Dataset(data, coords=coords, attrs=_common_attrs(
        "Fig 14: season-mean HYBRID minus CLIM differences, forecast day 1"))
    ds.attrs["source"] += (" Radiative heating from the daily TOA/surface clear-sky radiation caches "
                           "retrieved from MARS (accumulations at steps 0 and 24 h).")
    outfile.parent.mkdir(parents=True, exist_ok=True)
    ds.to_netcdf(outfile, format="NETCDF4", encoding=_encode(ds))
    return outfile


def write_fig13(rms, grid, outfile):
    keys = list(SEASONS)
    leads = (48.0, 96.0)

    def stack(role, idx):
        return np.stack([[rms[k][lead][role][idx] for lead in leads] for k in keys]).astype(np.float32)

    coords = dict(_season_arrays())
    coords["lead_hours"] = ("lead_hours", np.array(leads, dtype=np.float32), {"units": "hours"})
    coords.update(_grid(*grid))
    dims = ("season", "lead_hours", "latitude", "longitude")
    t_c, t_h = stack("clim", 0), stack("hybrid", 0)
    w_c, w_h = stack("clim", 1), stack("hybrid", 1)
    data = {
        "rmse_t925_clim": _field(t_c, dims, "K", "CLIM RMSE of 925 hPa temperature against the operational analysis"),
        "rmse_t925_hybrid": _field(t_h, dims, "K", "HYBRID RMSE of 925 hPa temperature against the operational analysis"),
        "rmse_wind925_clim": _field(w_c, dims, "m s-1", "CLIM RMSE of 925 hPa vector wind against the operational analysis"),
        "rmse_wind925_hybrid": _field(w_h, dims, "m s-1", "HYBRID RMSE of 925 hPa vector wind against the operational analysis"),
        "rmse_t925_diff_pct": _field(
            diff_pct(t_h.astype(np.float64), t_c.astype(np.float64)).astype(np.float32), dims, "%",
            "100 * (RMSE_HYBRID - RMSE_CLIM) / RMSE_CLIM, 925 hPa temperature"),
        "rmse_wind925_diff_pct": _field(
            diff_pct(w_h.astype(np.float64), w_c.astype(np.float64)).astype(np.float32), dims, "%",
            "100 * (RMSE_HYBRID - RMSE_CLIM) / RMSE_CLIM, 925 hPa vector wind"),
        "n_verifying_dates": xr.DataArray(
            np.array([[rms[k][lead]["clim"][2] for lead in leads] for k in keys], dtype=np.int32),
            dims=("season", "lead_hours"),
            attrs={"long_name": "number of forecast/analysis dates in the RMSE"}),
    }
    ds = xr.Dataset(data, coords=coords, attrs=_common_attrs(
        "Fig 13: RMSE against the operational analysis, HYBRID minus CLIM (normalised)"))
    ds.attrs["rmse_definition"] = (
        "RMSE over the verifying dates of the season at each grid point; forecasts initialised at 00 UTC "
        "are verified against the 00 UTC analysis at initial time + lead; vector wind RMSE = "
        "sqrt(mean((du)^2 + (dv)^2)).")
    outfile.parent.mkdir(parents=True, exist_ok=True)
    ds.to_netcdf(outfile, format="NETCDF4", encoding=_encode(ds))
    return outfile


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    parser.add_argument("--iver-dir", default=DEFAULT_IVER_DIR,
                        help=f"folder with IVER NetCDF files <expver>_fc.nc and the analysis files "
                             f"(default: {DEFAULT_IVER_DIR}; $PERM is expanded at run time)")
    parser.add_argument("--analysis-dir", default=None,
                        help="folder with the operational analysis files "
                             f"{ANALYSIS_NAME.format(season='DJF24')} etc. (default: --iver-dir)")
    parser.add_argument("--toa-dir", default=DEFAULT_TOA_DIR,
                        help=f"folder with rd-<expver>/ radiation caches (default: {DEFAULT_TOA_DIR}; "
                             "$PERM is expanded at run time)")
    args = parser.parse_args(argv)
    iver_dir = os.path.expandvars(os.path.expanduser(args.iver_dir))
    toa_dir = os.path.expandvars(os.path.expanduser(args.toa_dir))
    analysis_dir = os.path.expandvars(os.path.expanduser(args.analysis_dir or args.iver_dir))

    data_dir = paths.data_dir(args.data_dir)
    mean, rms, grid, grid_rad = build(iver_dir, toa_dir, analysis_dir)
    for f in (write_fig13(rms, grid, data_dir / "fig13" / "fig13_rmse_difference_925hPa.nc"),
              write_fig14(mean, grid, grid_rad, data_dir / "fig14" / "fig14_mean_difference_925hPa.nc")):
        print(f"wrote {f} ({f.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
