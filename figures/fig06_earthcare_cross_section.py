#!/usr/bin/env python
"""Figure 6: aerosol extinction at 355 nm along EarthCARE frame 01242D, 16 August 2024: EarthCARE and models.

(a) EarthCARE multispectral imager natural-colour image (channels 1.65, 0.865 and 0.67 um as red,
green, blue) with the lidar track dotted; (b) EarthCARE ATLID aerosol extinction coefficient (low
resolution A-EBD, quality status <= 1; light grey = cloud, dark grey = missing/attenuated, brown = land
surface, cyan = sea surface); (c)-(e) extinction of COMPO, HYBRID and CLIM at 18 UTC (forecasts
started at 00 UTC the same day), taken from the nearest model track point and interpolated linearly in
height to the EarthCARE profiles.  Latitudes 60 to 30 N, 0 to 12 km.

Reads ``<data-dir>/fig06/wildfire_track_ext355_fc_offset0.nc`` (made by ``preprocess/wildfire_case.py``)
and the ESA EarthCARE files in ``--earthcare-dir`` (get them with ``tools/download_earthcare.py``).
Writes ``output/fig06_earthcare_cross_section.png`` and ``output/fig06_numbers.json``.

Data provided by the European Space Agency (ESA).

Usage:  python figures/fig06_earthcare_cross_section.py --earthcare-dir DIR [--data-dir DIR]
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.colors as colors  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import netCDF4  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hybaer import paths, style  # noqa: E402
from preprocess import earthcare_obs  # noqa: E402

DATA_FILE = "wildfire_track_ext355_fc_offset0.nc"
LAT_RANGE = (30, 60)               # latitude window of the plot (degrees north)
HEIGHT_LIMITS = (0., 12.)          # km
EXT_LIMITS = (1.0e-5, 1.0e-3)      # m-1, logarithmic colour scale
COLOURBAR_LABEL = "355 nm Aerosol extinction ($\\mathregular{m^{-1}}$)"
FIGSIZE = (16, 12)
FONT_SIZE = 11
DPI = 400
PAD = 3                            # profiles drawn beyond the window (clipped)
#: colours of the surface/cloud mask: land, sea, missing, (unused), attenuated, cloud; values -5 ... 0
MASK_COLOURS = ["saddlebrown", "aqua", "grey", "peru", "darkgrey", "lightgrey"]
DEGREE = "\N{DEGREE SIGN}"


def read_data(path, experiments):
    """Model profiles of the track window: dict with lat, lon, land_fraction and per experiment ext, height_fl."""
    with netCDF4.Dataset(path) as ds:
        data = {
            "lat": np.ma.getdata(ds.variables["latitude"][:]),
            "lon": np.ma.getdata(ds.variables["longitude"][:]),
            "land_fraction": np.ma.getdata(ds.variables["land_fraction"][:]),
            "track_lon_first": float(ds.track_lon_first), "track_lon_last": float(ds.track_lon_last),
            "initialization_time": ds.initialization_time, "valid_time": ds.valid_time,
            "experiments": {},
        }
        for name in experiments:
            suffix = name.replace("-", "_")
            ext = ds.variables["aerosol_ext_355_" + suffix]
            data["experiments"][name] = {
                "ext": np.ma.getdata(ext[:]),
                "height_fl": np.ma.getdata(ds.variables["height_fl_" + suffix][:]),
                "expver": ext.expver,
            }
    return data


def latitude_ticks(ec):
    """Profile indices of the latitude labels (every 5 degrees; original ``add_lat_ticks``)."""
    lat = ec["lat"]
    ticks = np.arange(np.round(lat.min() / 5) * 5, np.round(lat.max() / 5) * 5, 5)
    index = np.array([np.argsort(np.abs(lat - ll))[0] for ll in ticks]).flatten()
    index.sort()
    return index


def missing_mask(ec, ext, columns, is_earthcare, land_fraction):
    """Why a pixel has no extinction (original ``add_missing_mask``, synergetic classification).

    NaN: valid data (transparent); 0 cloud; -1 attenuated; -2 surface (-4 sea, -5 land); -3 other.
    """
    mask = np.zeros(ext.shape) - 3
    mask[ext == ext] = np.nan
    cls, simple = ec["class"][columns], ec["simple_class"][columns]
    cloud = (cls >= 2) & (cls <= 25)
    if is_earthcare:
        mask[cloud] = 0
        mask[simple == -2] = -2
        mask[simple == -1] = -1
    else:
        mask[(mask == -3) & cloud] = 0
        mask[simple == -2] = -2
        mask[(~np.isnan(mask)) & (simple == -1)] = -1
    surface = mask == -2
    mask[surface & (land_fraction[:, None] < 0.25)] = -4
    mask[surface & (land_fraction[:, None] >= 0.25)] = -5
    return mask


def plot_window(ec):
    """Profile index range ``xlim`` of the plotted latitudes and the profiles ``columns`` that are drawn."""
    inside = np.where((ec["lat"] > LAT_RANGE[0]) & (ec["lat"] < LAT_RANGE[1]))[0]
    xlim = [int(inside.min()), int(inside.max())]
    columns = np.arange(max(xlim[0] - PAD, 0), min(xlim[1] + PAD, ec["lat"].size - 1) + 1)
    return xlim, columns


def make_figure(ec, models, msi, land_fraction, path):
    """Draw the figure; returns the panel titles and the visible latitude tick labels."""
    rgb, isub, msi_lat = msi
    xlim, columns = plot_window(ec)
    msi_lat_track = msi_lat[:, isub]
    msi_inside = np.where((msi_lat_track > LAT_RANGE[0]) & (msi_lat_track < LAT_RANGE[1]))[0]
    xlim_msi = [int(msi_inside.min()), int(msi_inside.max())]

    cmap = earthcare_obs.chiljet2()
    cmap.set_under(color="white")
    norm = colors.LogNorm(vmin=EXT_LIMITS[0], vmax=EXT_LIMITS[1])
    mask_cmap = colors.ListedColormap(MASK_COLOURS)
    mask_norm = colors.BoundaryNorm(np.arange(-5.5, 1.5), mask_cmap.N)
    sources = {"EarthCARE": ec["ext"][columns]}
    sources.update({name: m["ext"] for name, m in models.items()})

    plt.rcParams.update({"font.size": FONT_SIZE})
    fig, axs = plt.subplots(len(sources) + 1, 1, layout="constrained", figsize=FIGSIZE)
    axs[0].imshow(np.clip(rgb, 0, 1).T)          # RGB values outside 0-1 are clipped (as imshow does)
    axs[0].plot(np.zeros(rgb.shape[1]) + isub, ":", color="k")
    axs[0].set_title("(a) Multispectral Imager channels 1-3 RGB")
    axs[0].set_xticks([])
    axs[0].set_yticks([])
    axs[0].set_xlim(xlim_msi)

    tick_index = latitude_ticks(ec)
    tick_labels = [f"{ec['lat'][i]:.1f}/{ec['lon'][i]:.1f}" for i in tick_index]
    height = ec["height"][columns].T / 1000.
    titles = []
    for ii, (name, ext) in enumerate(sources.items()):
        ax = axs[1 + ii]
        mesh = ax.pcolormesh(columns, height, ext.T, cmap=cmap, norm=norm)
        mask = missing_mask(ec, ext, columns, name == "EarthCARE", land_fraction)
        ax.pcolormesh(columns, height, mask.T, cmap=mask_cmap, norm=mask_norm, alpha=1.0)
        titles.append(f"({chr(98 + ii)}) {name}")
        ax.set_title(titles[-1])
        ax.set_ylim(HEIGHT_LIMITS)
        ax.set_ylabel("Height (km)")
        ax.set_xticks([])
        if ii == len(sources) - 1:
            ax.set_xticks(tick_index, tick_labels)
            ax.set_xlabel(f"Latitude ({DEGREE}N) / Longitude ({DEGREE}E)")
        ax.set_xlim(xlim)
    cb = fig.colorbar(mesh, ax=axs[1:], location="right", shrink=0.6, extend="both")
    cb.set_label(COLOURBAR_LABEL)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return titles, [lab for i, lab in zip(tick_index, tick_labels) if xlim[0] <= i <= xlim[1]]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--earthcare-dir", required=True, type=Path,
                        help="folder with the ESA EarthCARE files (tools/download_earthcare.py)")
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    experiments = style.FIGURE_EXPERIMENT_ORDER["fig06"]
    data = read_data(paths.data_path("fig06", DATA_FILE, cli_value=args.data_dir), experiments)
    ec = earthcare_obs.frame_observations(args.earthcare_dir, data["track_lon_first"], data["track_lon_last"],
                                          kinds=("",))
    msi = earthcare_obs.read_msi_rgb(args.earthcare_dir, ec["lat"])
    xlim, columns = plot_window(ec)

    models, land = {}, None
    for name in experiments:
        model = {"lat": data["lat"], "lon": data["lon"], "land_fraction": data["land_fraction"],
                 "ext": data["experiments"][name]["ext"], "height_fl": data["experiments"][name]["height_fl"]}
        matched = earthcare_obs.match_model_to_track(model, ec, columns)
        models[name] = {"ext": matched["ext"], "expver": data["experiments"][name]["expver"]}
        if land is None:                      # land fraction of the first model (the same in all)
            land = matched["land_fraction"]

    png = paths.output_path("fig06_earthcare_cross_section.png")
    titles, ticks = make_figure(ec, models, msi, land, png)

    rows = slice(xlim[0] - columns[0], xlim[1] - columns[0] + 1)       # the plotted window
    sources = {"EarthCARE": ec["ext"][columns][rows]}
    sources.update({name: m["ext"][rows] for name, m in models.items()})
    valid = np.isfinite(sources["EarthCARE"])
    numbers = {
        "panel_titles": ["(a) Multispectral Imager channels 1-3 RGB"] + titles,
        "latitude_tick_labels": ticks,
        "colourbar_label": COLOURBAR_LABEL,
        "colourbar_min": EXT_LIMITS[0],
        "colourbar_max": EXT_LIMITS[1],
        "height_limit_km": HEIGHT_LIMITS[1],
        "profiles_in_window": xlim[1] - xlim[0] + 1,
        "earthcare_valid_pixels_in_window": int(np.count_nonzero(valid)),
        "model_initialization_time": data["initialization_time"],
        "model_valid_time": data["valid_time"],
        "model_expvers": ", ".join(f"{name}={models[name]['expver']}" for name in experiments),
        "acknowledgement": earthcare_obs.ACKNOWLEDGEMENT,
    }
    for name, ext in sources.items():     # mean extinction (m-1) over the pixels where EarthCARE has data
        numbers[f"mean_ext355_{name}_m-1"] = float(np.nanmean(np.where(valid, ext, np.nan)))
    with open(paths.output_path("fig06_numbers.json"), "w") as f:
        json.dump(numbers, f, indent=2)
    print(f"wrote {png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
