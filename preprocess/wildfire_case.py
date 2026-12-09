#!/usr/bin/env python
"""Model figure data for the Canadian wildfire case (EarthCARE frame 01242D, 16 August 2024).

Reads the local caches made from MARS (see ``retrieval/wildfire_case.md``; no MARS, no network
needed here) and writes the NetCDF figure data for

* Fig 5 (``<data-dir>/fig05/wildfire_aod355_map_COMPO_fc_offset0.nc``): the COMPO total aerosol
  optical depth at 355 nm on the 0.25 degree grid over the plotted region (forecast started at
  00 UTC on 16 August 2024, step 18 h, valid 18 UTC), and the positions of the model track along
  the EarthCARE frame;
* Fig 6 (``<data-dir>/fig06/wildfire_track_ext355_fc_offset0.nc``): the aerosol extinction
  coefficient at 355 nm and the full-level heights of COMPO, HYBRID and CLIM on the model levels
  along the EarthCARE track (latitude window of the plot plus a 0.2 degree margin), forecasts
  started at 00 UTC on 16 August 2024, valid at 18 UTC.

Which forecast is shown in Fig 5: offset 0 (the caption of the paper figure, remade by the author).
The earlier published map was the offset-24 forecast because the original ``make_plots`` does not
pass ``fc_offset`` to the map routine (``plot_earthcare_cams_frame.py:483``); see
``retrieval/wildfire_case.md``.  ``--map-fc-offset 24`` would build that map (other file name).

* Fig 7 (``fig07/wildfire_track_ext355_all_offsets.nc``): extinction and height of all five experiments
  for forecast offsets 0, 24, 48, 72, 96 h, latitude window of the plot plus margin;
* Fig 8 (``fig08/wildfire_track_ext355_latitude_bands.nc``): the same for offsets 0, 48, 96 h at the track
  points of the three latitude bands 36.3-38.3, 44-46 and 49-51 N;
* Fig 9 (``fig09/wildfire_species_aod550_fc_offset0.nc``): mean species AOD at 550 nm (8 species) of the five
  experiments in the three latitude bands (the plotted values);
* Fig 10 (``fig10/wildfire_toa_sw_flux_fc_offset0.nc``): TOA shortwave fluxes of the five experiments along
  the whole frame (the legend statistics use every track point).

No EarthCARE observations are read or written here; the ESA data are read at plot time
(``preprocess/earthcare_obs.py``).  The track positions are those of the EarthCARE frame (they
were taken from the ESA A-EBD file when the track files were made).

Usage:  python preprocess/wildfire_case.py [--track-dir DIR] [--map-dir DIR] [--data-dir DIR]
                                           [--map-fc-offset HOURS]
"""

import argparse
import datetime
import os
import re
import sys
from pathlib import Path

import h5py
import netCDF4
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
from hybaer import paths, style  # noqa: E402

FRAME = "01242D"
DATE = "2024/08/16"
IFS_CLASS = "rd"
#: Wildfire-case experiments (name -> expver).  Original: make_all_plots_for_paper.py:37-46.
FIRE_EXPERIMENTS = {
    style.COMPO: "j20z",
    style.COMPO_CYC: "j20y",
    style.HYBRID: "jdcw",
    style.HYBRID_CYC: "jdcx",
    style.CLIM: "j2i1",
}
#: Plotted latitude window of the cross section (hybrid_paper_wildfire_case.py:241) and the margin kept
#: so that nearest-neighbour matching at its edges is unchanged.
LAT_WINDOW = (30.0, 60.0)
LAT_MARGIN = 0.2
#: half width of the map in degrees longitude (plot_earthcare_cams_frame.py:434, ``lon_halfwidth=30``)
MAP_LON_HALFWIDTH = 30.
#: Forecast offsets (h) of Fig 7 (hybrid_paper_wildfire_case.py:253) and Fig 8 (:285 default ``fc_times``)
FIG7_OFFSETS = (0, 24, 48, 72, 96)
FIG8_OFFSETS = (0, 48, 96)
#: Latitude bands of Figs 8 and 9 (hybrid_paper_wildfire_case.py:285, :431-432) and the margin kept around them
LAT_BANDS = ((36.3, 38.3), (44.0, 46.0), (49.0, 51.0))
BAND_MARGIN = 0.05
#: TOA flux fields of Fig 10 (hybrid_paper_wildfire_case.py:100-113)
FLUX_FIELDS = ("flux_dn_sw_toa", "flux_net_sw_toa", "flux_net_sw_toa_clear")

# $PERM (ECMWF environment variable, personal permanent file system) is expanded at run time.
DEFAULT_TRACK_DIR = "$PERM/earthcare/ifs/2024/08/16"
DEFAULT_MAP_DIR = "$PERM/IFS"

FIG5_DIR, FIG6_DIR, FIG7_DIR, FIG8_DIR, FIG9_DIR, FIG10_DIR = "fig05", "fig06", "fig07", "fig08", "fig09", "fig10"
SOURCE = ("ECMWF Integrated Forecasting System, research-department experiment {expver} ({name}); "
          "fields retrieved from MARS (class rd, stream oper), {what}")
EARTHCARE_NOTE = ("Positions (track_latitude, track_longitude / latitude, longitude) are those of the "
                  "EarthCARE ATLID frame 01242D (ESA A-EBD baseline BA) at which the model was sampled; "
                  "no EarthCARE observations are included.")


def varname(experiment):
    """NetCDF-safe suffix of an experiment name (``COMPO-CYC`` -> ``COMPO_CYC``)."""
    return experiment.replace("-", "_")


# ------------------------------------------------------------------ track files
def track_file(track_dir, expver, fc_offset):
    pattern = f"earthcare_ifs_{IFS_CLASS}-{expver}_skip1_fc_offset{fc_offset}_init*_valid*_{FRAME}.h5"
    found = sorted(Path(track_dir).glob(pattern))
    if len(found) != 1:
        raise FileNotFoundError(f"expected one file {pattern} in {track_dir}, found {len(found)}")
    return found[0]


def read_track(path, expver, fields=()):
    """Track variables and metadata of one experiment.

    ``fields``: names of further 1-D variables of the track file to read into ``data["fields"]``
    (e.g. species AOD or TOA fluxes); the profile variables are always read.
    """
    with h5py.File(path, "r") as f:
        attrs = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in f.attrs.items()}
        if attrs["ifs_expver"] != expver:
            raise ValueError(f"{path}: expver {attrs['ifs_expver']} != {expver}")
        lon = f["longitude"][:]
        lon[lon > 180.] -= 360.
        data = {
            "lat": f["latitude"][:], "lon": lon,
            "ext": f["aerosol_ext_355"][:], "height_fl": f["height_fl"][:],
            "land_fraction": f["land_fraction"][:], "level": f["level"][:],
            "valid_hours": float(f["valid_time"][0]), "init_hours": float(f["initialization_time"][0]),
            "fields": {},
        }
        for name in fields:
            dataset = f[name]
            fill = [v for key in ("_FillValue", "missing_value")
                    for v in np.asarray(dataset.attrs.get(key, [])).ravel()]
            data["fields"][name] = (dataset[:], fill)
    data["attrs"] = attrs
    data["file"] = path.name
    return data


def check_same_track(tracks):
    first = next(iter(tracks.values()))
    for name, track in tracks.items():
        for key in ("lat", "lon", "land_fraction", "level"):
            if not np.array_equal(track[key], first[key]):
                raise ValueError(f"{name}: {key} differs from the first experiment")


def read_all_tracks(track_dir, offsets, fields=()):
    """``{(experiment, offset): track}`` for all wildfire experiments and forecast offsets (h)."""
    tracks = {}
    for experiment, expver in FIRE_EXPERIMENTS.items():
        for offset in offsets:
            tracks[(experiment, offset)] = read_track(track_file(track_dir, expver, offset), expver, fields)
    check_same_track(tracks)
    return tracks


# ---------------------------------------------------------------------- map file
def map_file(map_dir, expver, fc_offset):
    pattern = (f"{IFS_CLASS}_{expver}/{DATE}/aer_earthcare_{FRAME}_skip1_fcoffset{fc_offset}_"
               f"{IFS_CLASS}_{expver}_*_sfc_aod_map.nc")
    found = sorted(Path(map_dir).glob(pattern))
    if len(found) != 1:
        raise FileNotFoundError(f"expected one file {pattern} in {map_dir}, found {len(found)}")
    return found[0]


def read_mars_request(path):
    """Key/value pairs of the MARS request stored next to the map file (``.mars``)."""
    text = path.with_suffix(".mars").read_text()
    return {k: v.strip() for k, v in re.findall(r"(\w+)=([^,\n]+)", text)}


def region_indices(lat, lon, track_lat, track_lon):
    """Map region: track latitude extent, longitude within 30 degrees of the middle track point.

    Original: ``plot_earthcare_cams_frame.py:1342-1347`` (``plot_aod_track_map2``).
    """
    central_lon = track_lon[track_lon.size // 2]
    lon_min = np.round(central_lon - MAP_LON_HALFWIDTH)
    lon_max = np.round(central_lon + MAP_LON_HALFWIDTH)
    ind_lat = np.where((lat >= track_lat.min()) & (lat <= track_lat.max()))[0]
    ind_lon = np.where((lon >= lon_min) & (lon <= lon_max))[0]
    return ind_lat, ind_lon


def common_attributes(ds, title, experiment, expver, track, extra=None):
    attrs = track["attrs"]
    ds.Conventions = "CF-1.8"
    ds.title = title
    ds.institution = "European Centre for Medium-Range Weather Forecasts (ECMWF)"
    ds.license = "CC-BY-4.0 (model data)"
    ds.frame_id = FRAME
    ds.ifs_class = IFS_CLASS
    ds.ifs_stream = "oper"
    ds.ifs_cycle_attribute_in_track_file = str(attrs.get("ifs_cycle", ""))
    ds.ifs_resolution = str(attrs.get("ifs_resolution", ""))
    ds.experiment = experiment
    ds.expver = expver
    ds.earthcare_note = EARTHCARE_NOTE
    for key, value in (extra or {}).items():
        setattr(ds, key, value)


# ------------------------------------------------------------------------ Fig 5
def write_fig5(path, map_path, track, map_fc_offset):
    request = read_mars_request(map_path)
    init = datetime.datetime.strptime(request["date"], "%Y-%m-%d")
    step = float(request["step"])
    valid = init + datetime.timedelta(hours=step)
    experiment, expver = style.COMPO, FIRE_EXPERIMENTS[style.COMPO]
    if request["expver"] != expver or request["param"] != "210218":
        raise ValueError(f"unexpected MARS request in {map_path.with_suffix('.mars')}")
    with netCDF4.Dataset(map_path) as src:
        lon = np.ma.filled(src.variables["longitude"][:], np.nan)
        lat = np.ma.filled(src.variables["latitude"][:], np.nan)
        aod = np.ma.filled(src.variables["aod355"][0, :, :], np.nan)
        hours = src.variables["time"][0]
        t_units = src.variables["time"].units
        long_name = src.variables["aod355"].long_name
    file_valid = netCDF4.num2date(hours, t_units, only_use_cftime_datetimes=False,
                                  only_use_python_datetimes=True)
    if file_valid != valid:
        raise ValueError(f"map valid time {file_valid} != MARS request {valid}")
    ind_lat, ind_lon = region_indices(lat, lon, track["lat"], track["lon"])
    region = aod[np.ix_(ind_lat, ind_lon)].astype("f4")
    if np.isnan(region).any():
        raise ValueError("missing values in the map region")

    path.parent.mkdir(parents=True, exist_ok=True)
    with netCDF4.Dataset(path, "w", format="NETCDF4") as ds:
        common_attributes(
            ds, "COMPO total aerosol optical depth at 355 nm for Fig 5 (wildfire case, 16 Aug 2024)",
            experiment, expver, track, {
                "source": SOURCE.format(expver=expver, name=experiment,
                                        what=f"param 210218 (total aerosol optical depth at 355 nm), "
                                             f"0.25 degree grid, from {map_path.name}"),
                "forecast_offset_hours": float(map_fc_offset),
                "initialization_time": init.strftime("%Y-%m-%dT%H:%MZ"),
                "valid_time": valid.strftime("%Y-%m-%dT%H:%MZ"),
                "forecast_step_hours": step,
                "mars_request": " ".join(f"{k}={v}" for k, v in request.items() if k != "target"),
                "region": f"latitude {lat[ind_lat].min():.2f} to {lat[ind_lat].max():.2f}, longitude "
                          f"{lon[ind_lon].min():.2f} to {lon[ind_lon].max():.2f} (track latitude extent, "
                          f"+-{MAP_LON_HALFWIDTH:.0f} degrees around the middle track point)",
                "track_lon_first": float(track["lon"][0]),
                "track_lon_last": float(track["lon"][-1]),
            })
        ds.createDimension("latitude", ind_lat.size)
        ds.createDimension("longitude", ind_lon.size)
        ds.createDimension("track", track["lat"].size)
        for name, values, units, long in (
                ("latitude", lat[ind_lat], "degrees_north", "latitude (descending, as in the source file)"),
                ("longitude", lon[ind_lon], "degrees_east", "longitude")):
            var = ds.createVariable(name, "f4", (name,))
            var[:] = values
            var.units, var.long_name = units, long
        var = ds.createVariable("aod355", "f4", ("latitude", "longitude"), zlib=True, complevel=4)
        var[:] = region
        var.units, var.long_name = "1", long_name
        var.comment = "MARS paramId 210218; forecast valid at " + valid.strftime("%Y-%m-%dT%H:%MZ")
        for name, key in (("track_latitude", "lat"), ("track_longitude", "lon")):
            var = ds.createVariable(name, "f4", ("track",), zlib=True, complevel=4)
            var[:] = track[key]
            var.units = "degrees_north" if key == "lat" else "degrees_east"
            var.long_name = f"{'latitude' if key == 'lat' else 'longitude'} of the model track along EarthCARE frame {FRAME}"
    return ind_lat.size, ind_lon.size


# ------------------------------------------------------------------------ Fig 6
def write_fig6(path, tracks, fc_offset):
    check_same_track(tracks)
    first = next(iter(tracks.values()))
    lat = first["lat"]
    window = np.where((lat >= LAT_WINDOW[0] - LAT_MARGIN) & (lat <= LAT_WINDOW[1] + LAT_MARGIN))[0]
    if window.size == 0 or not np.array_equal(window, np.arange(window[0], window[-1] + 1)):
        raise ValueError("latitude window is not contiguous along the track")
    sel = slice(window[0], window[-1] + 1)
    init = datetime.datetime(2024, 8, 16) + datetime.timedelta(hours=first["init_hours"])
    valid = datetime.datetime(2024, 8, 16) + datetime.timedelta(hours=first["valid_hours"])
    names = ", ".join(f"{n}={FIRE_EXPERIMENTS[n]}" for n in tracks)

    path.parent.mkdir(parents=True, exist_ok=True)
    with netCDF4.Dataset(path, "w", format="NETCDF4") as ds:
        common_attributes(
            ds, "Aerosol extinction at 355 nm along the EarthCARE track for Fig 6 (wildfire case, 16 Aug 2024)",
            ", ".join(tracks), names, first, {
                "source": "ECMWF Integrated Forecasting System, research-department experiments " + names +
                          "; fields retrieved from MARS (class rd, stream oper, 137 model levels), "
                          "bilinearly interpolated to the EarthCARE track (track files "
                          + ", ".join(t["file"] for t in tracks.values()) + ")",
                "forecast_offset_hours": float(fc_offset),
                "initialization_time": init.strftime("%Y-%m-%dT%H:%MZ"),
                "valid_time": valid.strftime("%Y-%m-%dT%H:%MZ"),
                "forecast_step_hours": first["valid_hours"] - first["init_hours"],
                "latitude_window": f"{LAT_WINDOW[0]} to {LAT_WINDOW[1]} degrees north plus a margin of "
                                   f"{LAT_MARGIN} degrees on each side (nearest-neighbour matching)",
                "track_lon_first": float(first["lon"][0]),
                "track_lon_last": float(first["lon"][-1]),
                "track_points_in_frame": int(lat.size),
            })
        ds.createDimension("track", window.size)
        ds.createDimension("level", first["level"].size)
        var = ds.createVariable("level", "f4", ("level",))
        var[:] = first["level"]
        var.long_name, var.units = "model level (1 = top of atmosphere)", "1"
        for name, key, units, long in (("latitude", "lat", "degrees_north", "latitude of the track point"),
                                       ("longitude", "lon", "degrees_east", "longitude of the track point"),
                                       ("land_fraction", "land_fraction", "1", "land-sea mask at the track point")):
            var = ds.createVariable(name, "f4", ("track",), zlib=True, complevel=4)
            var[:] = first[key][sel]
            var.units, var.long_name = units, long
        for experiment, track in tracks.items():
            suffix = varname(experiment)
            for name, key, units, long in (
                    ("aerosol_ext_355_", "ext", "m-1", "Aerosol extinction coefficient at 355 nm"),
                    ("height_fl_", "height_fl", "m", "Full-level height")):
                var = ds.createVariable(name + suffix, "f4", ("track", "level"), zlib=True, complevel=4,
                                        shuffle=True)
                var[:] = track[key][sel, :]
                var.units, var.long_name = units, f"{long}, {experiment}"
                var.experiment, var.expver = experiment, FIRE_EXPERIMENTS[experiment]
    return window.size


# ----------------------------------------------------------------------- Figs 7, 8
def _lead_hours(tracks, offsets):
    """Lead time (h) of each forecast offset; must be the same for all experiments."""
    lead = []
    for offset in offsets:
        values = {(tracks[(e, offset)]["valid_hours"], tracks[(e, offset)]["init_hours"]) for e in FIRE_EXPERIMENTS}
        if len(values) != 1:
            raise ValueError(f"experiments differ in valid/initialization time at offset {offset}")
        lead.append(values.pop()[0])
    return lead


def _experiment_variables(ds, experiments):
    var = ds.createVariable("experiment", str, ("experiment",))
    var[:] = np.array(experiments, dtype=object)
    var = ds.createVariable("expver", str, ("experiment",))
    var[:] = np.array([FIRE_EXPERIMENTS[e] for e in experiments], dtype=object)


def _experiment_attributes(ds, title, first, extra):
    experiments = list(FIRE_EXPERIMENTS)
    names = ", ".join(f"{n}={FIRE_EXPERIMENTS[n]}" for n in experiments)
    common_attributes(ds, title, ", ".join(experiments), names, first, {
        "source": "ECMWF Integrated Forecasting System, research-department experiments " + names
                  + "; fields retrieved from MARS (class rd, stream oper), bilinearly interpolated to the "
                    "EarthCARE track; forecasts valid 2024-08-16T18:00Z; " + extra.pop("source_detail", ""),
        "track_lon_first": float(first["lon"][0]),
        "track_lon_last": float(first["lon"][-1]),
        "track_points_in_frame": int(first["lat"].size),
        **extra,
    })


def write_profile_file(path, title, tracks, offsets, sel, extra=None, band=None):
    """Extinction and full-level height of all experiments and offsets at the track points ``sel``.

    Variables ``aerosol_ext_355`` and ``height_fl`` have dimensions (experiment, fc_offset,
    track, level).
    """
    first = tracks[(style.COMPO, offsets[0])]
    lead = _lead_hours(tracks, offsets)
    experiments = list(FIRE_EXPERIMENTS)
    sel = np.asarray(sel)
    path.parent.mkdir(parents=True, exist_ok=True)
    with netCDF4.Dataset(path, "w", format="NETCDF4") as ds:
        _experiment_attributes(ds, title, first, dict(extra or {}))
        ds.createDimension("experiment", len(experiments))
        ds.createDimension("fc_offset", len(offsets))
        ds.createDimension("track", sel.size)
        ds.createDimension("level", first["level"].size)
        _experiment_variables(ds, experiments)
        var = ds.createVariable("fc_offset", "i4", ("fc_offset",))
        var[:] = offsets
        var.units, var.long_name = "hours", "forecast offset: hours between the start of the forecast and 16 August 00 UTC"
        var = ds.createVariable("lead_hours", "f4", ("fc_offset",))
        var[:] = lead
        var.units, var.long_name = "hours", "forecast lead time of the valid time 2024-08-16T18:00Z"
        var = ds.createVariable("level", "f4", ("level",))
        var[:] = first["level"]
        var.long_name, var.units = "model level (1 = top of atmosphere)", "1"
        for name, key, units, long in (("latitude", "lat", "degrees_north", "latitude of the track point"),
                                       ("longitude", "lon", "degrees_east", "longitude of the track point"),
                                       ("land_fraction", "land_fraction", "1", "land-sea mask at the track point")):
            var = ds.createVariable(name, "f4", ("track",), zlib=True, complevel=4)
            var[:] = first[key][sel]
            var.units, var.long_name = units, long
        if band is not None:
            var = ds.createVariable("band", "i4", ("track",))
            var[:] = band
            var.long_name = "index of the latitude band (see band_lat_min, band_lat_max)"
        for name, key, units, long in (
                ("aerosol_ext_355", "ext", "m-1", "Aerosol extinction coefficient at 355 nm"),
                ("height_fl", "height_fl", "m", "Full-level height")):
            var = ds.createVariable(name, "f4", ("experiment", "fc_offset", "track", "level"), zlib=True,
                                    complevel=4, shuffle=True, chunksizes=(1, 1, sel.size, first["level"].size))
            for i, experiment in enumerate(experiments):
                for j, offset in enumerate(offsets):
                    var[i, j, :, :] = tracks[(experiment, offset)][key][sel, :]
            var.units, var.long_name = units, long
    return sel.size


def write_fig7(path, tracks):
    """Fig 7: five experiments, forecast offsets 0-96 h, latitude window of the plot."""
    lat = tracks[(style.COMPO, FIG7_OFFSETS[0])]["lat"]
    window = np.where((lat >= LAT_WINDOW[0] - LAT_MARGIN) & (lat <= LAT_WINDOW[1] + LAT_MARGIN))[0]
    if window.size == 0 or not np.array_equal(window, np.arange(window[0], window[-1] + 1)):
        raise ValueError("latitude window is not contiguous along the track")
    return write_profile_file(
        path, "Aerosol extinction at 355 nm along the EarthCARE track for Fig 7 (wildfire case, 16 Aug 2024)",
        tracks, FIG7_OFFSETS, window, {
            "latitude_window": f"{LAT_WINDOW[0]} to {LAT_WINDOW[1]} degrees north plus a margin of "
                               f"{LAT_MARGIN} degrees on each side (running mean and nearest-neighbour matching)"})


def write_fig8(path, tracks):
    """Fig 8: offsets 0, 48, 96 h; track points of the three latitude bands."""
    lat = tracks[(style.COMPO, FIG8_OFFSETS[0])]["lat"]
    sel, band = [], []
    for i, (lat1, lat2) in enumerate(LAT_BANDS):
        ind = np.where((lat > lat1 - BAND_MARGIN) & (lat < lat2 + BAND_MARGIN))[0]
        sel.append(ind)
        band.append(np.full(ind.size, i))
    return write_profile_file(
        path, "Aerosol extinction at 355 nm along the EarthCARE track for Fig 8 (wildfire case, 16 Aug 2024)",
        tracks, FIG8_OFFSETS, np.concatenate(sel), {
            "band_lat_min": np.array([b[0] for b in LAT_BANDS]), "band_lat_max": np.array([b[1] for b in LAT_BANDS]),
            "latitude_bands": f"track points with latitude within the band plus {BAND_MARGIN} degrees on each side"},
        band=np.concatenate(band))


# ------------------------------------------------------------------------ Fig 9
def species_means(track):
    """Mean species AOD (band x species) over the track profiles of each latitude band (inclusive).

    Original: ``hybrid_paper_wildfire_case.py:500-526`` (``speciation_aod_comparison``).
    """
    lat = np.asarray(track["lat"], dtype=float)
    column = []
    for field, _ in style.SPECIES_FIELDS:
        values, fill = track["fields"][field]
        values = np.asarray(values, dtype=float)
        for fill_value in fill:
            values[values == fill_value] = np.nan
        values[~np.isfinite(values) | (values < 0)] = np.nan
        column.append(values)
    column = np.asarray(column)
    means = np.full((len(LAT_BANDS), len(column)), np.nan)
    counts = []
    for i, (lat1, lat2) in enumerate(LAT_BANDS):
        ind = (lat >= lat1) & (lat <= lat2)
        if not np.any(ind):
            raise ValueError(f"no profiles in {lat1}-{lat2} N")
        means[i] = np.nanmean(column[:, ind], axis=1)
        counts.append(int(np.count_nonzero(ind)))
    return means, counts


def write_fig9(path, tracks):
    experiments = list(FIRE_EXPERIMENTS)
    first = tracks[(style.COMPO, 0)]
    values = []
    for experiment in experiments:
        means, counts = species_means(tracks[(experiment, 0)])
        values.append(means)
    path.parent.mkdir(parents=True, exist_ok=True)
    with netCDF4.Dataset(path, "w", format="NETCDF4") as ds:
        _experiment_attributes(
            ds, "Mean species aerosol optical depth at 550 nm in three latitude bands for Fig 9 "
                "(wildfire case, 16 Aug 2024)", first, {
                "source_detail": "species column AOD at 550 nm (MARS paramIds 210208-210212, 210250, 210251, "
                                 "215226) averaged over the track profiles of each band (latitude limits "
                                 "inclusive); forecasts started 2024-08-16T00Z",
                "forecast_offset_hours": 0.0,
                "forecast_step_hours": first["valid_hours"] - first["init_hours"],
            })
        ds.createDimension("experiment", len(experiments))
        ds.createDimension("region", len(LAT_BANDS))
        ds.createDimension("species", len(style.SPECIES_FIELDS))
        _experiment_variables(ds, experiments)
        var = ds.createVariable("species", str, ("species",))
        var[:] = np.array([label for _, label in style.SPECIES_FIELDS], dtype=object)
        for name, index in (("lat_min", 0), ("lat_max", 1)):
            var = ds.createVariable(name, "f8", ("region",))
            var[:] = [b[index] for b in LAT_BANDS]
            var.units = "degrees_north"
        var = ds.createVariable("n_profiles", "i4", ("region",))
        var[:] = counts
        var.long_name = "number of track profiles in the band"
        var = ds.createVariable("lead_hours", "f4", ())
        var[...] = first["valid_hours"]
        var.units = "hours"
        var = ds.createVariable("aod550", "f8", ("experiment", "region", "species"))
        var[:] = np.array(values)
        var.units = "1"
        var.long_name = "Species column aerosol optical depth at 550 nm, mean over the band"
    return len(experiments) * len(LAT_BANDS) * len(style.SPECIES_FIELDS)


# ----------------------------------------------------------------------- Fig 10
def write_fig10(path, tracks):
    experiments = list(FIRE_EXPERIMENTS)
    first = tracks[(style.COMPO, 0)]
    path.parent.mkdir(parents=True, exist_ok=True)
    with netCDF4.Dataset(path, "w", format="NETCDF4") as ds:
        _experiment_attributes(
            ds, "Top-of-atmosphere shortwave fluxes along the EarthCARE track for Fig 10 (wildfire case, "
                "16 Aug 2024)", first, {
                "source_detail": "accumulated fluxes (MARS paramIds 212, 178, 208), computed from the difference "
                                 "between the hourly accumulations bracketing the central time of the "
                                 "EarthCARE frame (comment in the track files); forecasts started "
                                 "2024-08-16T00Z; whole frame",
                "forecast_offset_hours": 0.0,
            })
        ds.createDimension("experiment", len(experiments))
        ds.createDimension("track", first["lat"].size)
        _experiment_variables(ds, experiments)
        for name, key, units, long in (("latitude", "lat", "degrees_north", "latitude of the track point"),
                                       ("longitude", "lon", "degrees_east", "longitude of the track point")):
            var = ds.createVariable(name, "f4", ("track",))
            var[:] = first[key]
            var.units, var.long_name = units, long
        for name, long in (("flux_dn_sw_toa", "TOA incident short-wave (solar) radiation"),
                           ("flux_net_sw_toa", "Top net short-wave (solar) radiation"),
                           ("flux_net_sw_toa_clear", "Top net short-wave (solar) radiation, clear sky")):
            var = ds.createVariable(name, "f4", ("experiment", "track"), zlib=True, complevel=4)
            for i, experiment in enumerate(experiments):
                var[i, :] = tracks[(experiment, 0)]["fields"][name][0]
            var.units, var.long_name = "W m-2", long
    return first["lat"].size


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--track-dir", default=DEFAULT_TRACK_DIR,
                        help=f"folder with the IFS track files earthcare_ifs_rd-<expver>_skip1_fc_offset<H>_*_{FRAME}.h5 "
                             f"(default: {DEFAULT_TRACK_DIR}; $PERM is expanded at run time)")
    parser.add_argument("--map-dir", default=DEFAULT_MAP_DIR,
                        help="folder with rd_<expver>/2024/08/16/aer_earthcare_*_sfc_aod_map.nc "
                             f"(default: {DEFAULT_MAP_DIR}; $PERM is expanded at run time)")
    parser.add_argument("--map-fc-offset", type=int, default=0,
                        help="forecast offset in hours of the Fig 5 map (default 0: started 00 UTC on 16 August)")
    parser.add_argument("--track-fc-offset", type=int, default=0,
                        help="forecast offset in hours of the Fig 6 cross section (default 0)")
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)
    args.track_dir = os.path.expandvars(os.path.expanduser(args.track_dir))
    args.map_dir = os.path.expandvars(os.path.expanduser(args.map_dir))
    data_dir = paths.data_dir(args.data_dir)

    compo = FIRE_EXPERIMENTS[style.COMPO]
    track = read_track(track_file(args.track_dir, compo, args.track_fc_offset), compo)
    m_path = map_file(args.map_dir, compo, args.map_fc_offset)
    out5 = data_dir / FIG5_DIR / f"wildfire_aod355_map_COMPO_fc_offset{args.map_fc_offset}.nc"
    n_lat, n_lon = write_fig5(out5, m_path, track, args.map_fc_offset)
    print(f"{out5}  ({n_lat} x {n_lon} grid points, {out5.stat().st_size} bytes) from {m_path.name}")

    tracks = {}
    for experiment in style.FIGURE_EXPERIMENT_ORDER["fig06"]:
        expver = FIRE_EXPERIMENTS[experiment]
        tracks[experiment] = read_track(track_file(args.track_dir, expver, args.track_fc_offset), expver)
    out6 = data_dir / FIG6_DIR / f"wildfire_track_ext355_fc_offset{args.track_fc_offset}.nc"
    n_track = write_fig6(out6, tracks, args.track_fc_offset)
    print(f"{out6}  ({n_track} track points, {out6.stat().st_size} bytes) from "
          + ", ".join(t["file"] for t in tracks.values()))

    species = tuple(field for field, _ in style.SPECIES_FIELDS)
    all_tracks = read_all_tracks(args.track_dir, FIG7_OFFSETS, FLUX_FIELDS + species)
    for directory, name, writer, what in (
            (FIG7_DIR, "wildfire_track_ext355_all_offsets.nc", write_fig7, "track points"),
            (FIG8_DIR, "wildfire_track_ext355_latitude_bands.nc", write_fig8, "track points"),
            (FIG9_DIR, "wildfire_species_aod550_fc_offset0.nc", write_fig9, "values"),
            (FIG10_DIR, "wildfire_toa_sw_flux_fc_offset0.nc", write_fig10, "track points")):
        out = data_dir / directory / name
        count = writer(out, all_tracks)
        print(f"{out}  ({count} {what}, {out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
