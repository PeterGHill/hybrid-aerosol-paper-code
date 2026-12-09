#!/usr/bin/env python
"""Figure data for the dust case of 30 March 2024 (paper Figs 1-4).

Reads the local caches listed below (no MARS, no network) and writes the NetCDF
files from which ``figures/fig01_*.py`` ... ``fig04_*.py`` make the figures.

Output (in ``<data-dir>/figNN/``):

``fig01/dust_aod550_maps_20240330_1200UTC.nc``
    Total AOD at 550 nm, 12 UTC on 30 March (forecast step 12 h, 00 UTC start),
    five experiments, 0.25 degree grid, 20W-40E, 0-60N (the plotted region).
``fig01/NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png``
    NASA Worldview VIIRS true-colour image (Fig 1a), copied unchanged, plus
    ``fig01/NPP_SUOMI_snapshot_ACKNOWLEDGEMENT.txt``.
``fig02/dust_aeronet_timeseries_20240328_20240407.nc``
    AOD at 440 nm at four AERONET sites: AERONET V3 Level 2.0 observations
    (28 Mar - 6 Apr 2024) and the five forecasts started at 00 UTC on 28 March
    (3-hourly, interpolated to the site by ver0d).
``fig03/dust_aeronet_leadtime_20240330.nc``
    AOD at 440 nm at the same sites on 30 March: AERONET observations and the
    forecasts started at 00 UTC on 26-30 March (30 March 00-24 UTC only, which is
    all the figure uses).
``fig04/synop_ssrd_forecasts_20240330.nc``
    Model values of Fig 4: 3-hourly mean surface solar radiation (GHI, W m-2) of CLIM
    and HYBRID at the SYNOP station positions of the plotted region (30-60N, 15W-30E),
    forecasts started at 00 UTC on 30 March, 3-24 h. Only the *forecast* part of the
    original cache is written; the SYNOP observations of that cache are ECMWF data and
    are never copied. The open observations of Fig 4 (``fig04/open_synop_*``) come from
    ``preprocess/synop_radiation.py``.

Inputs (command-line options, defaults in brackets):
    --aod-dir          [$PERM/IFS_out/InitialAerosolCaseStudies]
        ``rd-<expver>/2024-03-30_rd-<expver>_aod550.nc`` (MARS -> grib_to_netcdf -T)
    --ver0d-model-dir  [$PERM/ver0D/data/mode_aod/model_data]
        ``<expver>/<expver>_<YYYYMMDD>_00.nc`` (ver0d ``v0d_get_model_data aod``)
    --aeronet-dir      [/ec/vol/cams/ver0d/data/mode_aod/aeronet_from_web/L2.0/V3/latest]
        ``<YYYYMM>/Aeronet_AOT_L2.0_Table_<YYYYMMDD>.nc`` (AERONET V3 Level 2.0)
    --synop-pkl-dir    [$HOME/hybrid_aer_case_study_data]
        ``20240330_rd-<expver>_0to240by3_ssrd.pkl`` (pickled (forecast, observation)
        DataFrames made by ``read_model_vs_synop_vtb``; only the forecast is used)
    --viirs-image      [~/IMAGES/MODIS_TrueColorReflectance/NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png]
    --data-dir         [$HYBAER_DATA_DIR, else <repo>/data]

``$PERM`` and ``$HOME`` are the ECMWF environment variables (personal permanent and
home file systems); they are expanded when the script runs. Give explicit paths elsewhere.

See ``retrieval/dust_case.md`` for how these inputs were made.

Usage:
    python3 preprocess/dust_case.py [--figures fig01 fig02 fig03 fig04] [--data-dir DIR] [...]
"""

import argparse
import datetime as dt
import hashlib
import os
import shutil
import sys
from pathlib import Path

import netCDF4
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from hybaer import paths, style  # noqa: E402

# ------------------------------------------------------------------ constants
#: experiment name -> expver (make_all_plots_for_paper.py:26-36, ``dust_exp_dict``)
DUST_EXPVER = {
    style.COMPO: "j1ll",
    style.COMPO_CYC: "j1tv",
    style.HYBRID: "jdbm",
    style.HYBRID_CYC: "jdct",
    style.CLIM: "j20g",
}
EXPERIMENTS = style.EXPERIMENTS          # canonical order of the files
OBS_DATE = dt.datetime(2024, 3, 30)

# Fig 1: InitialIFSAerosolAnalysis.compare_modis_aerosol(..., NPP=True, step=4),
# default region lon_min=-20, lon_max=40, lat_min=0, lat_max=60 (:401).
FIG01_STEP_INDEX = 4
FIG01_STEP_HOURS = 12
FIG01_REGION = dict(lon_min=-20.0, lon_max=40.0, lat_min=0.0, lat_max=60.0)

# Figs 2 and 3: sites and countries as in AerosolAeronetComparison.py:524-535, :287.
SITES = ("Burjassot", "Rome_Tor_Vergata", "Poprad-Ganovce", "Leipzig")
SITE_COUNTRY = {"Burjassot": "Spain", "Rome_Tor_Vergata": "Italy",
                "Poprad-Ganovce": "Slovakia", "Leipzig": "Germany"}
FIG02_START = dt.datetime(2024, 3, 28)
FIG02_END = dt.datetime(2024, 4, 7)       # AERONET days start <= day < end
FIG03_LEADS = 5                           # max_lead in compare_model_obs_aod_leadtime
FIG03_STEP_H = 3

AERONET_VAR = "AOT-440nm"
MODEL_VAR = "aod440"

# Fig 4: hybrid_aer_case_study.compare_all_synop_sites(start_date="20240330",
# exp_names=["j20g", "jdbm"], lon_min=-15, lon_max=30, lat_min=30, lat_max=60,
# fcfreq=3, parameter_list=["ssrd"], maxfctime=240), make_all_plots_for_paper.py:488.
# Only forecast day 0 (steps 3-24 h, 8 values) is plotted.
FIG04_REGION = dict(lon_min=-15.0, lon_max=30.0, lat_min=30.0, lat_max=60.0)  # open interval
FIG04_STEPS = 8
FIG04_STEP_H = 3
FIG04_FILE = "synop_ssrd_forecasts_20240330.nc"

LICENCE = "CC-BY-4.0"
INSTITUTION = "ECMWF"
AERONET_CITATION = ("Giles, D. M., et al. (2019), Advancements in the Aerosol Robotic "
                    "Network (AERONET) Version 3 database - automated near-real-time "
                    "quality control algorithm with improved cloud screening for Sun "
                    "photometer aerosol optical depth (AOD) measurements, Atmos. Meas. "
                    "Tech., 12, 169-209, doi:10.5194/amt-12-169-2019")
AERONET_ACK = ("We thank the principal investigators and their staff for establishing "
               "and maintaining the AERONET sites " + ", ".join(SITES) +
               " used in this investigation.")
WORLDVIEW_ACK = ("We acknowledge the use of imagery from the NASA Worldview application "
                 "(https://worldview.earthdata.nasa.gov), part of the NASA Earth Science "
                 "Data and Information System (ESDIS).")
MODEL_DESCRIPTION = ("ECMWF IFS (cycle 49R1, TL511, 137 levels) forecasts from the "
                     "hybrid-aerosol study; MARS class=rd, stream=oper, type=fc, "
                     "levtype=sfc, 00 UTC start.")


# ------------------------------------------------------------------- helpers
def _today():
    return dt.date.today().isoformat()


def _site_ids(ds, var):
    """Site names from a character array (as in AerosolAeronetComparison.py:116)."""
    arr = ds.variables[var][:]
    return np.array(["".join(arr[i, :].astype("str").compressed())
                     for i in range(arr.shape[0])])


def _hours_since(time, ref):
    return (time - ref).total_seconds() / 3600.0


def _str_var(ds, name, dim, values, long_name):
    var = ds.createVariable(name, str, (dim,))
    var.long_name = long_name
    for i, value in enumerate(values):
        var[i] = value
    return var


def _global_attrs(ds, title, figure, source, extra=None):
    ds.Conventions = "CF-1.8"
    ds.title = title
    ds.figure = figure
    ds.institution = INSTITUTION
    ds.source = source
    ds.license = LICENCE
    ds.history = (f"{_today()}: created by preprocess/dust_case.py from the local "
                  f"caches described in retrieval/dust_case.md")
    for key, value in (extra or {}).items():
        setattr(ds, key, value)


def _experiment_vars(ds, names=EXPERIMENTS):
    ds.createDimension("experiment", len(names))
    _str_var(ds, "experiment", "experiment", names,
             "experiment name used in the paper")
    _str_var(ds, "expver", "experiment", [DUST_EXPVER[e] for e in names],
             "ECMWF experiment version (MARS expver, class rd)")


def _aeronet_attrs():
    return {
        "observations": ("AERONET Version 3, Level 2.0 (cloud-screened, quality-assured) "
                         "direct-sun AOD at 440 nm (variable AOT-440nm of the daily "
                         "'Aeronet_AOT_L2.0_Table' files used by ver0d)"),
        "observations_acknowledgement": AERONET_ACK,
        "observations_citation": AERONET_CITATION,
        "observations_url": "https://aeronet.gsfc.nasa.gov",
    }


# ------------------------------------------------------------------ Fig 1
def build_fig01(args, outdir):
    """AOD maps and the VIIRS image of Fig 1."""
    aod_dir = Path(args.aod_dir)
    lon = lat = None
    fields, files, histories = [], [], []
    for name in EXPERIMENTS:
        expver = DUST_EXPVER[name]
        path = aod_dir / f"rd-{expver}" / f"{OBS_DATE:%Y-%m-%d}_rd-{expver}_aod550.nc"
        with netCDF4.Dataset(path) as ds:
            step = ds.variables["step"]
            if int(step[FIG01_STEP_INDEX]) != FIG01_STEP_HOURS:
                raise ValueError(f"{path}: step index {FIG01_STEP_INDEX} is "
                                 f"{step[FIG01_STEP_INDEX]} h, expected {FIG01_STEP_HOURS}")
            if "2024-03-30" not in step.units:
                raise ValueError(f"{path}: unexpected time reference {step.units}")
            lon_all = np.asarray(ds.variables["longitude"][:], dtype="f8")
            lat_all = np.asarray(ds.variables["latitude"][:], dtype="f8")
            lon180 = (lon_all + 180.0) % 360.0 - 180.0
            sel_lon = np.where((lon180 >= FIG01_REGION["lon_min"])
                               & (lon180 <= FIG01_REGION["lon_max"]))[0]
            sel_lon = sel_lon[np.argsort(lon180[sel_lon])]
            sel_lat = np.where((lat_all >= FIG01_REGION["lat_min"])
                               & (lat_all <= FIG01_REGION["lat_max"]))[0]
            sel_lat = sel_lat[np.argsort(lat_all[sel_lat])]
            if lon is None:
                lon, lat = lon180[sel_lon], lat_all[sel_lat]
            elif not (np.array_equal(lon, lon180[sel_lon])
                      and np.array_equal(lat, lat_all[sel_lat])):
                raise ValueError(f"{path}: grid differs from the other experiments")
            field = np.ma.filled(ds.variables["aod550"][FIG01_STEP_INDEX, :, :], np.nan)
            fields.append(field[np.ix_(sel_lat, sel_lon)].astype("f4"))
            histories.append(ds.history.split(": ", 1)[-1] if hasattr(ds, "history") else "")
        files.append(path.name)

    out = outdir / "dust_aod550_maps_20240330_1200UTC.nc"
    with netCDF4.Dataset(out, "w", format="NETCDF4") as ds:
        _global_attrs(
            ds,
            title="Total aerosol optical depth at 550 nm, 12 UTC 30 March 2024, "
                  "five IFS experiments (dust case)",
            figure="Fig 1 (panels b-f); the VIIRS image of panel a is "
                   "NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png",
            source=(MODEL_DESCRIPTION + " Total aerosol optical depth at 550 nm "
                    "(parameter 207.210), forecast step 12 h, retrieved at 0.25 x 0.25 "
                    "degrees and converted with grib_to_netcdf -T; cut to 20W-40E, "
                    "0-60N without further processing."),
            extra={
                "initial_time": "2024-03-30 00:00:00 UTC",
                "valid_time": "2024-03-30 12:00:00 UTC",
                "forecast_step_hours": FIG01_STEP_HOURS,
                "source_files": ", ".join(files),
                "viirs_image_file": "NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png",
                "viirs_image_source": ("NASA Worldview snapshot, true-colour corrected "
                                       "reflectance from VIIRS on Suomi NPP, 30 March 2024 "
                                       "(https://worldview.earthdata.nasa.gov)"),
                "viirs_image_acknowledgement": WORLDVIEW_ACK,
            })
        _experiment_vars(ds)
        ds.createDimension("latitude", lat.size)
        ds.createDimension("longitude", lon.size)
        v = ds.createVariable("latitude", "f4", ("latitude",))
        v[:] = lat
        v.units, v.standard_name, v.long_name = "degrees_north", "latitude", "latitude"
        v = ds.createVariable("longitude", "f4", ("longitude",))
        v[:] = lon
        v.units, v.standard_name, v.long_name = "degrees_east", "longitude", "longitude"
        v = ds.createVariable("aod550", "f4", ("experiment", "latitude", "longitude"),
                              zlib=True, complevel=4, fill_value=np.float32(np.nan))
        v[:] = np.stack(fields)
        v.units = "1"
        v.long_name = "Total aerosol optical depth at 550 nm"
        v.standard_name = "atmosphere_optical_thickness_due_to_ambient_aerosol_particles"
        v.coordinates = "experiment expver"

    image = Path(args.viirs_image).expanduser()
    copy = outdir / "NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png"
    shutil.copyfile(image, copy)
    if _sha256(image) != _sha256(copy):
        raise RuntimeError("VIIRS image copy differs from the original")
    (outdir / "NPP_SUOMI_snapshot_ACKNOWLEDGEMENT.txt").write_text(
        "NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png\n"
        "True-colour corrected reflectance from the Visible Infrared Imaging Radiometer "
        "Suite (VIIRS) on the Suomi NPP satellite, 30 March 2024.\n"
        "Source: NASA Worldview, https://worldview.earthdata.nasa.gov\n"
        f"{WORLDVIEW_ACK}\n"
        "The file is an unmodified copy of the Worldview snapshot used in Fig 1a.\n")
    return [out, copy, outdir / "NPP_SUOMI_snapshot_ACKNOWLEDGEMENT.txt"]


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ------------------------------------------------- AERONET and ver0d readers
def read_aeronet_site(aeronet_dir, site, start, end):
    """AERONET L2 AOD at 440 nm for one site, days ``start <= day < end``.

    Same selection as ``read_aeronet_data_ver0d`` (AerosolAeronetComparison.py:106-129):
    valid (non-NaN) values only; the position is that of the last day with data.
    Returns (lon, lat, hours since ``start``, aod, [file names]).
    """
    hours, aod, files = [], [], []
    lon = lat = np.nan
    day = start
    while day < end:
        path = (Path(aeronet_dir) / f"{day:%Y%m}" /
                f"Aeronet_AOT_L2.0_Table_{day:%Y%m%d}.nc")
        with netCDF4.Dataset(path) as ds:
            idx = np.where(_site_ids(ds, "site_id") == site)[0]
            if idx.size > 0:
                values = np.ma.filled(ds.variables[AERONET_VAR][:][idx], np.nan)
                ok = np.isfinite(values)
                if ok.any():
                    t = np.ma.filled(ds.variables["time"][:][idx], np.nan)[ok]
                    offset = _hours_since(day, start)
                    hours += list(offset + t.astype("f8"))
                    aod += list(values[ok])
                    lon = float(ds.variables["longitude"][:][idx][0])
                    lat = float(ds.variables["latitude"][:][idx][0])
                    files.append(path.name)
        day += dt.timedelta(days=1)
    return np.float32(lon), np.float32(lat), np.array(hours), np.array(aod, dtype="f4"), files


def read_model_site(model_dir, expver, init, site):
    """ver0d model AOD at 440 nm at one site: (hours since ``init``, aod, file name).

    As ``read_model_site_date_ver0d`` (AerosolAeronetComparison.py:132-157).
    """
    path = Path(model_dir) / expver / f"{expver}_{init:%Y%m%d}_00.nc"
    with netCDF4.Dataset(path) as ds:
        if ds.data_time != f"{init:%Y%m%d}00":
            raise ValueError(f"{path}: data_time {ds.data_time}")
        idx = np.where(_site_ids(ds, "site_ids") == site)[0]
        if idx.size == 0:
            raise ValueError(f"{path}: site {site} missing")
        steps = np.asarray(ds.variables["steps"][:], dtype="f8")
        data = np.ma.filled(ds.variables[MODEL_VAR][idx[0], :], np.nan).astype("f4")
        info = {k: getattr(ds, k) for k in ("retrieval_grid_name", "retrieval_grid_type",
                                              "file_creation_time") if hasattr(ds, k)}
    return steps, data, path.name, info


def _write_obs(ds, site_obs, ref_time_units):
    """Observation variables, padded to the longest series (n_obs gives the length)."""
    n_obs = np.array([len(o[2]) for o in site_obs])
    ds.createDimension("obs", int(n_obs.max()))
    v = ds.createVariable("n_obs", "i4", ("site",))
    v[:] = n_obs
    v.long_name = "number of AERONET observations at the site (rest of 'obs' is padding)"
    nan = np.float32(np.nan)
    v = ds.createVariable("obs_time", "f8", ("site", "obs"), fill_value=np.nan)
    v.units, v.long_name, v.calendar = ref_time_units, "time of AERONET observation (UTC)", "standard"
    t = np.full((len(site_obs), n_obs.max()), np.nan)
    v2 = ds.createVariable("obs_aod440", "f4", ("site", "obs"), fill_value=nan)
    v2.units, v2.long_name = "1", "AERONET V3 Level 2.0 aerosol optical depth at 440 nm"
    a = np.full((len(site_obs), n_obs.max()), np.nan, dtype="f4")
    for i, (_, _, h, o, _) in enumerate(site_obs):
        t[i, :len(h)] = h
        a[i, :len(o)] = o
    v[:] = t
    v2[:] = a


def _write_sites(ds, site_obs):
    ds.createDimension("site", len(SITES))
    _str_var(ds, "site", "site", SITES, "AERONET site name")
    _str_var(ds, "country", "site", [SITE_COUNTRY[s] for s in SITES], "country of the site")
    lon = ds.createVariable("site_longitude", "f4", ("site",))
    lon[:] = [o[0] for o in site_obs]
    lon.units, lon.standard_name = "degrees_east", "longitude"
    lat = ds.createVariable("site_latitude", "f4", ("site",))
    lat[:] = [o[1] for o in site_obs]
    lat.units, lat.standard_name = "degrees_north", "latitude"


# ------------------------------------------------------------------ Fig 2
def build_fig02(args, outdir):
    """AERONET and forecast AOD(440 nm) time series of Fig 2."""
    ref_units = f"hours since {FIG02_START:%Y-%m-%d %H:%M:%S}"
    site_obs = [read_aeronet_site(args.aeronet_dir, s, FIG02_START, FIG02_END)
                for s in SITES]
    model = np.full((len(EXPERIMENTS), len(SITES), 80), np.nan, dtype="f4")
    steps_ref = None
    files, info = [], {}
    for i, name in enumerate(EXPERIMENTS):
        for j, site in enumerate(SITES):
            steps, data, fname, finfo = read_model_site(
                args.ver0d_model_dir, DUST_EXPVER[name], FIG02_START, site)
            if steps_ref is None:
                steps_ref = steps
            elif not np.array_equal(steps, steps_ref):
                raise ValueError(f"{fname}: steps differ")
            model[i, j, :] = data
        files.append(fname)
        info[name] = finfo

    out = outdir / "dust_aeronet_timeseries_20240328_20240407.nc"
    with netCDF4.Dataset(out, "w", format="NETCDF4") as ds:
        _global_attrs(
            ds,
            title="AOD at 440 nm at four AERONET sites, 28 March - 7 April 2024: "
                  "observations and forecasts started 28 March 2024 00 UTC",
            figure="Fig 2",
            source=(MODEL_DESCRIPTION + " Forecasts started at 2024-03-28 00 UTC, "
                    "total AOD at 440 nm (parameter 210.221), 3-hourly steps 3-240 h, "
                    "interpolated to the AERONET site positions by ver0d "
                    "(fieldman_interp2sites). Observations: AERONET V3 Level 2.0."),
            extra={**_aeronet_attrs(),
                   "model_files": ", ".join(files) + " (one per experiment; "
                                  "<expver>_20240328_00.nc)",
                   "ver0d_retrieval_grid": info[EXPERIMENTS[0]].get("retrieval_grid_name", ""),
                   "aeronet_days": "2024-03-28 to 2024-04-06 (one daily file each)",
                   "time_axis_start": f"{FIG02_START:%Y-%m-%d %H:%M:%S}",
                   "time_axis_end": f"{FIG02_END:%Y-%m-%d %H:%M:%S}"})
        _experiment_vars(ds)
        _write_sites(ds, site_obs)
        ds.createDimension("model_time", steps_ref.size)
        v = ds.createVariable("model_time", "f8", ("model_time",))
        v[:] = steps_ref
        v.units, v.calendar = ref_units, "standard"
        v.long_name = "valid time of the forecasts (UTC)"
        v = ds.createVariable("model_aod440", "f4", ("experiment", "site", "model_time"),
                              zlib=True, fill_value=np.float32(np.nan))
        v[:] = model
        v.units = "1"
        v.long_name = "forecast aerosol optical depth at 440 nm at the site"
        _write_obs(ds, site_obs, ref_units)
    return [out]


# ------------------------------------------------------------------ Fig 3
def build_fig03(args, outdir):
    """AERONET and forecast AOD(440 nm) on 30 March for the lead-time figure (Fig 3)."""
    ref_units = f"hours since {OBS_DATE:%Y-%m-%d %H:%M:%S}"
    obs_end = OBS_DATE + dt.timedelta(days=1)
    inits = [OBS_DATE - dt.timedelta(days=d) for d in range(FIG03_LEADS)]  # 30, 29, ... 26
    site_obs = [read_aeronet_site(args.aeronet_dir, s, OBS_DATE, obs_end) for s in SITES]
    times = np.arange(0.0, 24.0 + FIG03_STEP_H, FIG03_STEP_H)           # 0, 3, ..., 24 h
    model = np.full((len(EXPERIMENTS), len(inits), len(SITES), times.size), np.nan, dtype="f4")
    files = []
    for i, name in enumerate(EXPERIMENTS):
        for k, init in enumerate(inits):
            for j, site in enumerate(SITES):
                steps, data, fname, _ = read_model_site(
                    args.ver0d_model_dir, DUST_EXPVER[name], init, site)
                valid = steps + _hours_since(init, OBS_DATE)             # h since 30 Mar 00 UTC
                for m, t in enumerate(times):
                    hit = np.where(np.isclose(valid, t))[0]
                    if hit.size:
                        model[i, k, j, m] = data[hit[0]]
            files.append(fname)

    out = outdir / "dust_aeronet_leadtime_20240330.nc"
    with netCDF4.Dataset(out, "w", format="NETCDF4") as ds:
        _global_attrs(
            ds,
            title="AOD at 440 nm at four AERONET sites on 30 March 2024: observations "
                  "and forecasts started 26-30 March 2024 00 UTC",
            figure="Fig 3",
            source=(MODEL_DESCRIPTION + " Forecasts started at 00 UTC on 26, 27, 28, 29 "
                    "and 30 March 2024, total AOD at 440 nm (parameter 210.221), "
                    "3-hourly, interpolated to the AERONET site positions by ver0d; "
                    "only valid times 30 March 00 UTC to 31 March 00 UTC are kept "
                    "(NaN where a forecast has no value, i.e. 00 UTC for the forecast "
                    "started on 30 March). Observations: AERONET V3 Level 2.0."),
            extra={**_aeronet_attrs(),
                   "model_files": ", ".join(sorted(set(files))),
                   "aeronet_days": "2024-03-30 (one daily file)"})
        _experiment_vars(ds)
        _write_sites(ds, site_obs)
        ds.createDimension("init_date", len(inits))
        v = ds.createVariable("init_time", "f8", ("init_date",))
        v[:] = [_hours_since(i, OBS_DATE) for i in inits]
        v.units, v.calendar = ref_units, "standard"
        v.long_name = "forecast initial time (UTC)"
        ds.createDimension("model_time", times.size)
        v = ds.createVariable("model_time", "f8", ("model_time",))
        v[:] = times
        v.units, v.calendar = ref_units, "standard"
        v.long_name = "valid time (UTC)"
        v = ds.createVariable("model_aod440", "f4",
                              ("experiment", "init_date", "site", "model_time"),
                              zlib=True, fill_value=np.float32(np.nan))
        v[:] = model
        v.units = "1"
        v.long_name = "forecast aerosol optical depth at 440 nm at the site"
        _write_obs(ds, site_obs, ref_units)
    return [out]


# ------------------------------------------------------------------ Fig 4
def read_synop_forecasts(pkl_dir, expver):
    """Forecast part of the ``read_model_vs_synop_vtb`` cache of one experiment.

    Returns (DataFrame, file name).  The frame has one row per SYNOP station:
    stnid, latitude, longitude, elevation, value_1 ... value_80 (value_k = mean ssrd
    of the 3 h ending at step 3k, W m-2).  The observation half of the pickle is
    discarded at once; it holds ECMWF SYNOP values that are not published.
    """
    import pandas as pd

    path = Path(pkl_dir) / f"{OBS_DATE:%Y%m%d}_rd-{expver}_0to240by3_ssrd.pkl"
    forecasts, _ = pd.read_pickle(path)
    return forecasts, path.name


def build_fig04(args, outdir):
    """Forecast GHI of CLIM and HYBRID at the SYNOP stations of Fig 4."""
    names = style.FIGURE_EXPERIMENT_ORDER["fig04"]
    columns = [f"value_{k}" for k in range(1, FIG04_STEPS + 1)]
    frames, files = [], []
    for name in names:
        frame, fname = read_synop_forecasts(args.synop_pkl_dir, DUST_EXPVER[name])
        frames.append(frame)
        files.append(fname)
    for frame in frames[1:]:
        if not frames[0][["stnid", "latitude", "longitude", "elevation"]].equals(
                frame[["stnid", "latitude", "longitude", "elevation"]]):
            raise ValueError("the station lists of the experiments differ")
    ref = frames[0]
    inside = ((ref["latitude"] > FIG04_REGION["lat_min"]) & (ref["latitude"] < FIG04_REGION["lat_max"])
              & (ref["longitude"] > FIG04_REGION["lon_min"]) & (ref["longitude"] < FIG04_REGION["lon_max"]))
    ref = ref[inside]
    if ref["stnid"].duplicated().any():
        raise ValueError("duplicate station ids in the forecast cache")
    values = np.stack([f.loc[inside, columns].to_numpy(dtype="f8") for f in frames])
    n_station = len(ref)

    out = outdir / FIG04_FILE
    with netCDF4.Dataset(out, "w", format="NETCDF4") as ds:
        _global_attrs(
            ds,
            title="Forecast surface solar radiation at SYNOP stations, 30 March 2024, "
                  "CLIM and HYBRID",
            figure="Fig 4 (model values; observations: open_synop_radiation_20240330.nc)",
            source=(MODEL_DESCRIPTION + " Parameter ssrd (surface solar radiation downwards, "
                    "accumulated, J m-2), 3-hourly steps from the 00 UTC start of 30 March "
                    "2024, sampled at the SYNOP station positions with Metview/vtb "
                    "(hybrid_aer_case_study.read_model_vs_synop_vtb), de-accumulated to "
                    "3-hourly means (difference of consecutive steps divided by 10800 s). "
                    "Stations: SYNOP stations of the ECMWF observation database inside "
                    f"{FIG04_REGION['lat_min']:g}-{FIG04_REGION['lat_max']:g}N, "
                    f"{-FIG04_REGION['lon_min']:g}W-{FIG04_REGION['lon_max']:g}E (open interval) "
                    "that are in the cache of the original figure."),
            extra={"initial_time": "2024-03-30 00:00:00 UTC",
                   "valid_period": "2024-03-30 00:00 to 2024-03-31 00:00 UTC (steps 3-24 h)",
                   "time_convention": "time = end of the 3 h averaging interval, UTC; "
                                      "24 h = 00 UTC of 31 March",
                   "source_files": ", ".join(files),
                   "station_id_note": "WMO station number; ids starting with '_' are the "
                                      "identifiers of the ECMWF station list for stations "
                                      "without a WMO number",
                   "observations": "none in this file; see open_synop_radiation_20240330.nc "
                                   "(ids in wmo_id are the join key)"})
        _experiment_vars(ds, names)
        ds.createDimension("station", n_station)
        ds.createDimension("time", FIG04_STEPS)
        ds.createDimension("bnds", 2)
        _str_var(ds, "wmo_id", "station", list(ref["stnid"]),
                 "station identifier (WMO number, see station_id_note)")
        for var, col, dtype, units, std, long_name in (
                ("lat", "latitude", "f8", "degrees_north", "latitude", "station latitude"),
                ("lon", "longitude", "f8", "degrees_east", "longitude", "station longitude"),
                ("elevation", "elevation", "f4", "m", "surface_altitude", "station elevation")):
            v = ds.createVariable(var, dtype, ("station",))
            v[:] = ref[col].to_numpy(dtype="f8")
            v.units, v.standard_name, v.long_name = units, std, long_name
        v = ds.createVariable("time", "i4", ("time",))
        v[:] = [FIG04_STEP_H * (k + 1) for k in range(FIG04_STEPS)]
        v.units, v.calendar = "hours since 2024-03-30 00:00:00", "standard"
        v.long_name = "end of the 3 h averaging interval (UTC)"
        v.bounds = "time_bnds"
        v = ds.createVariable("time_bnds", "i4", ("time", "bnds"))
        v[:] = [[FIG04_STEP_H * k, FIG04_STEP_H * (k + 1)] for k in range(FIG04_STEPS)]
        v.units = "hours since 2024-03-30 00:00:00"
        v = ds.createVariable("ssrd_3h_mean", "f4", ("experiment", "station", "time"),
                              zlib=True, fill_value=np.float32(np.nan))
        v[:] = values
        v.units = "W m-2"
        v.long_name = ("forecast surface solar radiation downwards (global horizontal "
                       "irradiance), mean over the 3 h ending at time, at the station")
        v.coordinates = "experiment expver wmo_id lat lon"
    return [out]


BUILDERS = {"fig01": build_fig01, "fig02": build_fig02, "fig03": build_fig03,
            "fig04": build_fig04}


# ------------------------------------------------------------------ main
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    paths.add_data_dir_argument(parser)
    parser.add_argument("--figures", nargs="+", choices=sorted(BUILDERS),
                        default=sorted(BUILDERS), help="figures to build (default: all)")
    parser.add_argument("--aod-dir",
                        default="$PERM/IFS_out/InitialAerosolCaseStudies",
                        help="folder with rd-<expver>/<date>_rd-<expver>_aod550.nc (Fig 1); "
                             "$PERM is expanded at run time (ECMWF)")
    parser.add_argument("--ver0d-model-dir",
                        default="$PERM/ver0D/data/mode_aod/model_data",
                        help="ver0d model_data folder with <expver>/<expver>_<date>_00.nc "
                             "(Figs 2, 3); $PERM is expanded at run time (ECMWF)")
    parser.add_argument("--aeronet-dir",
                        default="/ec/vol/cams/ver0d/data/mode_aod/aeronet_from_web/L2.0/V3/latest",
                        help="AERONET V3 L2.0 daily tables <YYYYMM>/Aeronet_AOT_L2.0_Table_"
                             "<YYYYMMDD>.nc (Figs 2, 3)")
    parser.add_argument("--synop-pkl-dir", default="$HOME/hybrid_aer_case_study_data",
                        help="folder with <date>_rd-<expver>_0to240by3_ssrd.pkl, the cache of "
                             "hybrid_aer_case_study.read_model_vs_synop_vtb (Fig 4; only the "
                             "forecasts are read); $HOME is expanded at run time (ECMWF)")
    parser.add_argument("--viirs-image",
                        default="~/IMAGES/MODIS_TrueColorReflectance/"
                                "NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png",
                        help="NASA Worldview VIIRS image (Fig 1a), copied unchanged")
    args = parser.parse_args(argv)
    for name in ("aod_dir", "ver0d_model_dir", "aeronet_dir", "synop_pkl_dir", "viirs_image"):
        setattr(args, name, os.path.expandvars(os.path.expanduser(getattr(args, name))))

    root = paths.data_dir(args.data_dir)
    for fig in args.figures:
        outdir = root / fig
        outdir.mkdir(parents=True, exist_ok=True)
        for path in BUILDERS[fig](args, outdir):
            print(f"{fig}: wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
