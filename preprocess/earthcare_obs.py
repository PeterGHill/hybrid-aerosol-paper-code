#!/usr/bin/env python
"""EarthCARE observations of frame 01242D (16 August 2024) as plotted in the figures.

Data provided by the European Space Agency (ESA).

The ESA files are not archived with the figure data.  Download them with
``tools/download_earthcare.py`` into one folder and pass it as ``--earthcare-dir``
(the figure scripts take the same option and call the functions of this module at
plot time).  Files used (baseline BA, flat folder, ESA names):

=============  ============================  ==========================================
product        read by                       what is used
=============  ============================  ==========================================
ATL_EBD_2A     :func:`read_atl_ebd`          355 nm particle extinction coefficient (low
                                             resolution), quality status, simple
                                             classification, height, tropopause height
AC__TC__2B     :func:`read_atl_ebd`          synergetic target classification (low
                                             resolution), used to mask cloud
MSI_RGR_1C     :func:`read_msi_rgb`          solar channels 1-3 (Fig 6a)
ALL_DF__2B     :func:`read_bbr`              BBR effective solar flux at the top of the
                                             atmosphere (Fig 10)
=============  ============================  ==========================================

Figs 7 and 8 use :func:`frame_observations` and :func:`match_model_to_track` (as Fig 6);
Fig 9 uses no EarthCARE data.

To add a product for another figure: add its row to ``FILES`` in
``tools/download_earthcare.py``, then add a reader here that finds the file with
:func:`find_product`.

The processing is that of the original plotting code (the authors' ``$HOME/python``:
``cams_v_earthcare.py:read_ext_atl_ebd``, ``plot_earthcare_cams_frame.py:trim_lat_earthcare,
fix_ec_simpleclass, fill_ec_ext, calc_355_aod, interp_model_ec, read_mrgr`` and
``cams_v_earthcare.py:match_earthcare_cams``), with the dead options removed.

Command line (a summary of the AOD built from the files; nothing is written unless
``--out`` is given, and never into the figure-data folder):

    python preprocess/earthcare_obs.py --earthcare-dir DIR [--data-dir DIR] [--out FILE.nc]
"""

import argparse
import datetime
import sys
from pathlib import Path

import h5py
import numpy as np
from matplotlib.colors import ColorConverter, LinearSegmentedColormap
from scipy.interpolate import NearestNDInterpolator
from scipy.spatial import cKDTree

FRAME = "01242D"
BASELINE = "BA"
ATL_PRODUCT = "ATL_EBD_2A"
TC_PRODUCT = "AC__TC__2B"
MSI_PRODUCT = "MSI_RGR_1C"
BBR_PRODUCT = "ALL_DF__2B"
ATL_EXTINCTION = "particle_extinction_coefficient_355nm_low_resolution"
ATL_MASK = "synergetic_target_classification_low_resolution"
#: classes of ``ATL_MASK`` whose extinction is set to NaN (clear sky and cloud, surface and
#: unknown; aerosol classes are kept).  Original: earthcare_classi.py:12
ATL_MASK_CLASSES = [-1, 0] + list(range(2, 26))
ACKNOWLEDGEMENT = "Data provided by the European Space Agency (ESA)."
#: frame letter -> (latitude at start, latitude at end).  Original: cams_v_earthcare.py:1003
FRAME_LIMITS = {"D": (67.5, 22.5)}
MSI_CROSS_TRACK_INDEX = 278     # lidar position across the MSI swath; plot_earthcare_cams_frame.py:721
FILL_VALUE = 9.96921e+36
MAX_FILL_HEIGHT = 7000.         # m; attenuated signal is only filled below this height (:797)


# --------------------------------------------------------------------- colour map
def _make_colormap(seq):
    """LinearSegmentedColormap from a sequence of colours and positions (colormaps.py:72)."""
    seq = [(None,) * 3, 0.0] + list(seq) + [1.0, (None,) * 3]
    cdict = {"red": [], "green": [], "blue": []}
    for i, item in enumerate(seq):
        if isinstance(item, float):
            r1, g1, b1 = seq[i - 1]
            r2, g2, b2 = seq[i + 1]
            cdict["red"].append([item, r1, r2])
            cdict["green"].append([item, g1, g2])
            cdict["blue"].append([item, b1, b2])
    return LinearSegmentedColormap("chiljet2", cdict)


def chiljet2():
    """Colour map of the EarthCARE figures (grey-blue-green-yellow-red-black).

    From ``colormaps.py`` (``define_chiljet2_cm``, Apache-2.0, Copyright 2023- ECMWF;
    S. Mason, B. Puigdomenech Treserras, A. Huenerbein, N. Docter).  A new object is
    returned each call, so setting its "under" colour does not affect other plots.
    """
    c = ColorConverter().to_rgb
    return _make_colormap([c("0.9"),
                           c("blue"), 0.2, c("blue"),
                           c("green"), 0.35, c("green"),
                           c("yellow"), 0.67, c("yellow"),
                           c("red"), 0.9, c("red"),
                           c("black")])


# -------------------------------------------------------------------- file lookup
def find_product(earthcare_dir, product, frame=FRAME, baseline=BASELINE):
    """Path of the ESA ``.h5`` file of ``product`` for ``frame`` in ``earthcare_dir``."""
    folder = Path(earthcare_dir)
    found = sorted(folder.glob(f"ECA_E?{baseline}_{product}_*_{frame}.h5"))
    if len(found) != 1:
        raise FileNotFoundError(
            f"expected exactly one {product} file (baseline {baseline}, frame {frame}) in "
            f"{folder}, found {len(found)}; get the files with tools/download_earthcare.py")
    return found[0]


def to_datetime(seconds):
    """Datetime of EarthCARE time (seconds since 2000-01-01 00:00:00 UTC)."""
    return datetime.datetime(2000, 1, 1) + datetime.timedelta(seconds=float(seconds))


# ------------------------------------------------------------------- ATLID reader
def _trim_frame(frame, lat):
    """Index range of the profiles of a frame (original ``trim_frames``)."""
    lat_start, lat_stop = FRAME_LIMITS[frame[-1]]
    half = lat.size // 2
    return (np.argmin(np.abs(lat[:half] - lat_start)),
            half + np.argmin(np.abs(lat[half:] - lat_stop)))


def read_atl_ebd(earthcare_dir, frame=FRAME, qual_thresh=1,
                 varname=ATL_EXTINCTION, mask_var=ATL_MASK, mask_class=ATL_MASK_CLASSES):
    """Particle extinction (m-1) of the ATLID A-EBD product, masked as in the paper.

    Extinction is NaN where the target classification is in ``mask_class`` (cloud, clear,
    surface, unknown), where ``quality_status`` > ``qual_thresh`` or where it is negative.
    ``qual_thresh`` is 1 for Figs 5 and 6 (original: hybrid_paper_wildfire_case.py:241).

    Returns a dict: ``lat, lon`` (degrees), ``time`` (s since 2000-01-01), ``ext`` (m-1,
    profile x height), ``height`` (m), ``trop`` (tropopause height, m), ``simple_class``,
    ``class`` (target classification interpolated to the profiles), ``elevation``.
    """
    data = {}
    with h5py.File(find_product(earthcare_dir, ATL_PRODUCT, frame), "r") as f:
        sd = f["ScienceData"]
        if "latitude_active" in sd:
            lon, lat = sd["longitude_active"][:], sd["latitude_active"][:]
        else:
            lon, lat = sd["longitude"][:], sd["latitude"][:]
        i0, i1 = _trim_frame(frame, lat)
        data["lat"], data["lon"] = lat[i0:i1], lon[i0:i1]
        data["time"] = sd["time"][:][i0:i1]
        data["ext"] = np.squeeze(sd[varname][:])[i0:i1]
        data["trop"] = np.squeeze(sd["tropopause_height"][i0:i1])
        data["simple_class"] = np.squeeze(sd["simple_classification"][:])[i0:i1]
        quality = np.squeeze(sd["quality_status"][:])[i0:i1]
        data["height"] = sd["height"][:][i0:i1]
        data["elevation"] = sd["elevation"][:][i0:i1]
    with h5py.File(find_product(earthcare_dir, TC_PRODUCT, frame), "r") as f:
        sd = f["ScienceData"]
        lat_mask = np.squeeze(sd["latitude"][:])
        lon_mask = np.squeeze(sd["longitude"][:])
        classification = np.squeeze(sd[mask_var][:])
        interp = NearestNDInterpolator(list(zip(lat_mask, lon_mask)), classification)
        data["class"] = interp(data["lat"], data["lon"])
    if data["ext"].max() > 9.96920e+36:
        data["ext"][data["ext"] == FILL_VALUE] = np.nan
    for mc in mask_class:
        data["ext"][data["class"] == mc] = np.nan
    data["ext"][quality > qual_thresh] = np.nan    # 0 good, 1 likely good, 2 likely bad, 3 bad, 4 missing
    data["ext"][data["ext"] < 0.0] = np.nan
    return data


def trim_to_model_extent(ec, lon_first, lon_last):
    """Drop EarthCARE profiles beyond the first/last model track longitude.

    ATL_EBD files of neighbouring frames overlap; the model track starts and ends at the
    frame limits (original ``trim_lat_earthcare``).
    """
    ind1 = np.argmin(np.abs(ec["lon"] - lon_first))
    if np.min(np.abs(ec["lon"] - lon_first)) < np.max(np.abs(ec["lon"][1:] - ec["lon"][:-1])) / 2.:
        for key in ec:
            ec[key] = ec[key][ind1:]
    ind2 = np.argmin(np.abs(ec["lon"] - lon_last))
    if np.min(np.abs(ec["lon"] - lon_last)) < np.max(np.abs(ec["lon"][1:] - ec["lon"][:-1])) / 2.:
        for key in ec:
            ec[key] = ec[key][:ind2 + 1]
    return ec


def fix_simple_class(simple_class):
    """Pixels classed as missing between two surface pixels are surface (original ``fix_ec_simpleclass``)."""
    ind = np.where((simple_class[:, 1:-1] == -1) & (simple_class[:, :-2] == -2)
                   & (simple_class[:, 2:] == -2))
    simple_class[:, 1:-1][ind] = -2
    return simple_class


def fill_attenuated(ec):
    """Add ``ext_fill``, ``ext_max``, ``ext_min`` and ``is_bad`` (original ``fill_ec_ext``).

    In attenuated pixels (simple classification -1) the extinction of the nearest
    unattenuated pixel above is used (``ext_fill``), twice that (``ext_max``) and zero
    (``ext_min``).  The profile is ``bad`` if there are fewer aerosol than attenuated pixels
    below 7 km or the attenuation starts above 7 km; a bad profile next to a good one
    makes the neighbour bad.
    """
    is_bad = np.zeros(ec["lat"].size)
    ec["ext_max"] = np.copy(ec["ext"])
    ec["ext_min"] = np.copy(ec["ext"])
    ec["ext_fill"] = np.copy(ec["ext"])
    for iprof in range(ec["ext"].shape[0]):
        inrange = np.where(ec["height"][iprof, :] < MAX_FILL_HEIGHT)[0]
        index = np.where(ec["simple_class"][iprof, :] == -1)[0]    # attenuated or missing
        if index.size > 0:
            if (np.sum(ec["simple_class"][iprof, inrange] == 3) < np.sum(ec["simple_class"][iprof, inrange] == -1)
                    or ec["height"][iprof, index[0] - 1] > MAX_FILL_HEIGHT):
                is_bad[iprof] = 1
            else:
                ec["ext_fill"][iprof, index] = ec["ext"][iprof, index[0] - 1]
                ec["ext_max"][iprof, index] = ec["ext"][iprof, index[0] - 1] * 2.
                ec["ext_min"][iprof, index] = 0.
    is_bad_mid = np.min((is_bad[:-2], is_bad[2:]), axis=0)
    is_bad[1:-1] = np.max((is_bad[1:-1], is_bad_mid), axis=0)
    ec["is_bad"] = is_bad.astype("bool")
    return ec


def optical_depth(ec, smooth_width=15, min_valid_frac=0.5, kinds=("", "_fill", "_max", "_min")):
    """355 nm optical depth by integrating the extinction over height (original ``calc_355_aod``).

    Adds ``OpticalDepth<kind>`` and ``SmoothedOpticalDepth<kind>`` (running mean over
    ``smooth_width`` profiles, NaN unless more than ``min_valid_frac`` of them are valid) for
    each of ``ext<kind>``.  Profiles flagged ``is_bad`` are NaN.
    """
    half = int(smooth_width / 2)
    thickness = ec["height"][:, :-1] - ec["height"][:, 1:]
    for kind in kinds:
        ext = ec["ext" + kind][:, :-1]
        od = np.nansum(thickness * ext, axis=1)
        od[np.all(np.isnan(ext), axis=1)] = np.nan
        if "is_bad" in ec:
            od[ec["is_bad"]] = np.nan
        smooth = []
        for i in range(od.size):
            window = od[max(i - half, 0):min(i + half + 1, od.size)]
            n_valid = np.count_nonzero(~np.isnan(window))
            smooth.append(np.nanmean(window) if n_valid / smooth_width > min_valid_frac else np.nan)
        ec["OpticalDepth" + kind] = od
        ec["SmoothedOpticalDepth" + kind] = np.array(smooth)
    return ec


def frame_observations(earthcare_dir, track_lon_first, track_lon_last, frame=FRAME, qual_thresh=1,
                       kinds=("", "_fill", "_max", "_min")):
    """EarthCARE profiles and optical depths of a frame as used in Figs 5 and 6.

    ``track_lon_first`` and ``track_lon_last`` are the longitudes of the first and last
    point of the model track (stored in the figure data).
    """
    ec = read_atl_ebd(earthcare_dir, frame, qual_thresh)
    ec = trim_to_model_extent(ec, track_lon_first, track_lon_last)
    ec["simple_class"] = fix_simple_class(ec["simple_class"])
    ec = fill_attenuated(ec)
    return optical_depth(ec, kinds=kinds)


# ------------------------------------------------------------------- MSI reader
def read_msi_rgb(earthcare_dir, ec_lat, frame=FRAME):
    """Natural-colour image along the EarthCARE track from MSI_RGR_1C (original ``read_mrgr``).

    Returns ``(rgb, isub, lat)``: ``rgb`` (3 x along-track x cross-track) is
    ``sqrt(pi I / E_sun)`` of solar channels 1.65, 0.865 and 0.67 um as red, green, blue
    (values are not clipped; NaN where there is no data), ``isub`` the cross-track index of
    the lidar track and ``lat`` the latitude of every pixel.
    """
    with h5py.File(find_product(earthcare_dir, MSI_PRODUCT, frame), "r") as f:
        sd = f["ScienceData"]
        pixel = sd["pixel_values"][:]
        irradiance = sd["solar_spectral_irradiance"][:]
        lat = sd["latitude"][:]
    isub = MSI_CROSS_TRACK_INDEX
    i1 = np.argmin(np.abs(lat[:, isub] - ec_lat[0]))
    i2 = np.argmin(np.abs(lat[:, isub] - ec_lat[-1]))
    if i1 >= i2:
        raise ValueError("MSI file does not cover the EarthCARE latitude range")
    reflectance = np.pi * pixel[:3, :, :][::-1, :, :] / irradiance[:3, None, :][::-1, :, :]
    pixel[:3, :, :] = np.sqrt(np.where(reflectance >= 0, reflectance, np.nan))
    valid_lat = np.unique(np.where(lat < 90.)[-1])
    isub = np.where(valid_lat == isub)[0][0]
    rgb = pixel[:3, i1:i2, valid_lat]
    rgb[rgb > 1.0e35] = np.nan
    return rgb, isub, lat[i1:i2, :]


# ------------------------------------------------------------------- BBR reader
def read_bbr(earthcare_dir, frame=FRAME):
    """BBR effective solar flux at the top of the atmosphere (W m-2) of ALL_DF__2B.

    Returns a dict ``lat``, ``lon`` (degrees) and ``flux`` (fill values are NaN); original
    ``hybrid_paper_wildfire_case.py:read_earthcare_bbr_flux`` (the error and thermal fields
    that the original also read are not used by Fig 10).
    """
    with h5py.File(find_product(earthcare_dir, BBR_PRODUCT, frame), "r") as f:
        sd = f["ScienceData"]
        flux = sd["BBR_effective_flux_solar"][:]
        flux[flux > 9.9e26] = np.nan
        return {"lat": sd["latitude"][:], "lon": sd["longitude"][:], "flux": flux}


def bbr_clear_mask(flux):
    """1 where the BBR sees clear sky, 0 elsewhere (paper text, Sect. wildfire case).

    A sample is cloudy if the flux exceeds 400 W m-2 or is more than 10 % above the minimum of
    the next 100 samples (not applied to the first and last 50 samples).  Original:
    ``hybrid_paper_wildfire_case.py:673-680``.
    """
    n = flux.size
    window_min = []
    for ii in range(n - 100):
        window = flux[ii:ii + 100]
        window_min.append(np.nan if np.all(np.isnan(window)) else np.nanmin(window))
    window_min = np.array(window_min)
    clear = np.ones(n)
    clear[50:-50][flux[50:-50] > 1.1 * window_min] = 0
    clear[flux > 400.] = 0
    return clear


def nearest_indices(ref_lat, ref_lon, lat, lon):
    """Index of the nearest (latitude, longitude) point of ``ref`` for each point of ``lat``, ``lon``."""
    tree = cKDTree(np.column_stack((ref_lat, ref_lon)))
    return tree.query(np.column_stack((lat, lon)))[1]


# ------------------------------------------------- statistics without empty-slice warnings
def nan_mean(a, axis=None):
    """``numpy.nanmean`` (same arithmetic and dtype) that returns NaN for all-NaN slices without a warning."""
    a = np.asarray(a)
    mask = np.isnan(a)
    count = np.sum(~mask, axis=axis, dtype=np.intp)
    total = np.sum(np.where(mask, 0, a), axis=axis)
    mean = np.true_divide(total, np.where(count > 0, count, 1)).astype(a.dtype)
    return np.where(count > 0, mean, np.nan)[()]


def nan_std(a, axis=0):
    """``numpy.nanstd`` (same arithmetic and dtype) that returns NaN for all-NaN slices without a warning."""
    a = np.asarray(a)
    mask = np.isnan(a)
    arr = np.where(mask, 0, a)
    count = np.sum(~mask, axis=axis, dtype=np.intp, keepdims=True)
    mean = np.sum(arr, axis=axis, keepdims=True)
    np.true_divide(mean, np.where(count > 0, count, 1), out=mean, casting="unsafe")
    arr = np.subtract(arr, mean)
    arr[mask] = 0
    var = np.sum(arr * arr, axis=axis)
    n = np.sum(~mask, axis=axis, dtype=np.intp)
    np.true_divide(var, np.where(n > 0, n, 1), out=var, casting="unsafe")
    var[n <= 0] = np.nan
    return np.sqrt(var)


def running_nanmean(arr, window_size):
    """Running mean over ``window_size`` samples ignoring NaN (original ``nanmean_running``)."""
    result = np.full_like(arr, np.nan)
    half = window_size // 2
    for i in range(len(arr)):
        result[i] = nan_mean(arr[max(0, i - half):min(len(arr), i + half + 1)])
    return result


# --------------------------------------------------- model on the EarthCARE profiles
def match_model_to_track(model, ec, columns=None):
    """Model extinction on the EarthCARE heights of the EarthCARE profiles ``columns``.

    Each EarthCARE profile takes the model profile of the nearest track point (nearest
    neighbour in latitude/longitude); the model full-level heights are then interpolated
    linearly to the EarthCARE heights (NaN outside the model column and below its lowest
    level).  Original: ``plot_earthcare_cams_frame.py:interp_model_ec`` and
    ``cams_v_earthcare.py:match_earthcare_cams`` (``mask_missing_profiles=False``).

    ``model`` has ``lat, lon, ext, height_fl`` (+ optional ``land_fraction``), profile x level.
    Returns a dict ``ext`` (columns x EarthCARE height), ``land_fraction`` (or ``None``).
    """
    if columns is None:
        columns = np.arange(ec["lat"].size)
    points = list(zip(model["lat"], model["lon"]))
    lat, lon = ec["lat"][columns], ec["lon"][columns]
    model_ext = NearestNDInterpolator(points, model["ext"])(lat, lon)
    model_height = NearestNDInterpolator(points, model["height_fl"])(lat, lon)
    land = None
    if model.get("land_fraction") is not None:
        land = NearestNDInterpolator(points, model["land_fraction"])(lat, lon)

    height = ec["height"][columns]
    matched = np.zeros(height.shape) + np.nan
    for ii in range(height.shape[0]):
        x_model = np.asarray(model_height[ii, :], dtype=np.float64)
        y_model = np.asarray(model_ext[ii, :], dtype=np.float64)
        x_target = np.asarray(height[ii, :], dtype=np.float64)
        ok = np.isfinite(x_model) & np.isfinite(y_model)
        if np.count_nonzero(ok) < 2:
            continue
        x_model, y_model = x_model[ok], y_model[ok]
        order = np.argsort(x_model)
        x_model, y_model = x_model[order], y_model[order]
        x_model, unique = np.unique(x_model, return_index=True)
        y_model = y_model[unique]
        if x_model.size < 2:
            continue
        y_interp = np.interp(x_target, x_model, y_model)
        y_interp[(x_target < x_model[0]) | (x_target > x_model[-1])] = np.nan
        matched[ii, :] = y_interp
    matched[(height.T < np.min(model_height, axis=1)).T] = np.nan
    return {"ext": matched, "land_fraction": land}


# ------------------------------------------------------------------------- command line
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--earthcare-dir", required=True, type=Path,
                        help="folder with the ESA files (see tools/download_earthcare.py)")
    parser.add_argument("--data-dir", default=None,
                        help="figure-data folder, for the track longitudes of the frame "
                             "(default: $HYBAER_DATA_DIR, else <repo>/data)")
    parser.add_argument("--qual-thresh", type=int, default=1,
                        help="highest ATLID quality_status that is used (default 1, as in Figs 5-6)")
    parser.add_argument("--out", type=Path, default=None,
                        help="write the along-track optical depths to this NetCDF file "
                             "(refused inside the figure-data folder: ESA data are not archived)")
    args = parser.parse_args(argv)

    import netCDF4
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from hybaer import paths
    data_dir = paths.data_dir(args.data_dir)
    with netCDF4.Dataset(data_dir / "fig06" / "wildfire_track_ext355_fc_offset0.nc") as ds:
        lon_first, lon_last = float(ds.track_lon_first), float(ds.track_lon_last)
    if args.out is not None and data_dir in args.out.resolve().parents:
        parser.error("--out must not be inside the figure-data folder (ESA data are not archived)")

    ec = frame_observations(args.earthcare_dir, lon_first, lon_last, qual_thresh=args.qual_thresh)
    print(f"EarthCARE frame {FRAME}: {ec['lat'].size} profiles, "
          f"{to_datetime(ec['time'][0]):%d-%m-%Y %H:%M} - {to_datetime(ec['time'][-1]):%H:%M} UTC, "
          f"latitude {ec['lat'].max():.2f} to {ec['lat'].min():.2f}")
    for key in ("SmoothedOpticalDepth", "SmoothedOpticalDepth_fill"):
        print(f"  {key}: max {np.nanmax(ec[key]):.3f}, mean {np.nanmean(ec[key]):.3f}, "
              f"valid {np.count_nonzero(~np.isnan(ec[key]))}")
    print(ACKNOWLEDGEMENT)
    if args.out is not None:
        with netCDF4.Dataset(args.out, "w") as out:
            out.createDimension("profile", ec["lat"].size)
            out.source = "Derived from ESA EarthCARE ATL_EBD_2A and AC__TC__2B, baseline BA. " + ACKNOWLEDGEMENT
            for name, units in (("lat", "degrees_north"), ("lon", "degrees_east"), ("time", "s since 2000-01-01"),
                                ("OpticalDepth_fill", "1"), ("SmoothedOpticalDepth", "1"),
                                ("SmoothedOpticalDepth_fill", "1"), ("SmoothedOpticalDepth_min", "1"),
                                ("SmoothedOpticalDepth_max", "1")):
                var = out.createVariable(name, "f8", ("profile",))
                var[:] = ec[name]
                var.units = units
    return 0


if __name__ == "__main__":
    sys.exit(main())
