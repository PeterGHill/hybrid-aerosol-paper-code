#!/usr/bin/env python
"""Figure 5: COMPO aerosol optical depth at 355 nm and EarthCARE AOD along frame 01242D, 16 August 2024.

Map of the total aerosol optical depth at 355 nm of the COMPO simulation (colour map, square-root
colour scale) with the EarthCARE AOD along the track (A-EBD extinction integrated over height; the
extinction in attenuated pixels is filled with that of the nearest unattenuated pixel above; 15-profile
running mean; ATLID quality status 0 and 1) drawn as coloured boxes along the satellite track.

The model map is the COMPO forecast started at 00 UTC on 16 August 2024 (step 18 h, valid 18 UTC).

Reads ``<data-dir>/fig05/wildfire_aod355_map_COMPO_fc_offset0.nc`` (made by
``preprocess/wildfire_case.py``) and the ESA EarthCARE files in ``--earthcare-dir`` (get them with
``tools/download_earthcare.py``).  Writes ``output/fig05_earthcare_map.png`` and
``output/fig05_numbers.json``.

Data provided by the European Space Agency (ESA).

Usage:  python figures/fig05_earthcare_map.py --earthcare-dir DIR [--data-dir DIR]
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import cartopy.crs as ccrs  # noqa: E402
import cartopy.feature as cfeature  # noqa: E402
import matplotlib.colors as colors  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import netCDF4  # noqa: E402
import numpy as np  # noqa: E402
from cartopy.mpl.gridliner import LATITUDE_FORMATTER, LONGITUDE_FORMATTER  # noqa: E402
from matplotlib import patches  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hybaer import paths  # noqa: E402
from preprocess import earthcare_obs  # noqa: E402

COLOURBAR_LABEL = "Optical Depth at 355nm"
#: Highest ATLID ``quality_status`` used (1 = good or likely good).  Fig 5 is drawn by ``cross_section_plot`` of the
#: original code (``qual_thresh=1``), like Fig 6.
QUALITY_THRESHOLD = 1
#: ``cross_section_plot`` titles the map with the model name
MODEL_TITLE = "COMPO"
MAX_AOD = 5.0                      # upper limit of the colour scale
BOX_SIZE = (0.8, 0.1)              # degrees longitude, latitude of the EarthCARE boxes
FONT_SIZE = 10
FIGSIZE = (9.34, 7)


def read_data(path):
    with netCDF4.Dataset(path) as ds:
        return {
            "lon": np.ma.getdata(ds.variables["longitude"][:]),
            "lat": np.ma.getdata(ds.variables["latitude"][:]),
            "aod": np.ma.getdata(ds.variables["aod355"][:]),
            "experiment": ds.experiment, "expver": ds.expver,
            "initialization_time": ds.initialization_time, "valid_time": ds.valid_time,
            "step_hours": float(ds.forecast_step_hours),
            "offset_hours": float(ds.forecast_offset_hours),
            "track_lon_first": float(ds.track_lon_first), "track_lon_last": float(ds.track_lon_last),
        }


def make_figure(model, ec, title, path):
    cmap = earthcare_obs.chiljet2()
    vmax = np.ceil(min(MAX_AOD, max(np.nanmax(ec["SmoothedOpticalDepth"]), np.max(model["aod"]))))
    norm = colors.PowerNorm(vmin=0.0, vmax=vmax, gamma=0.5)
    plt.rcParams.update({"font.size": FONT_SIZE})
    fig = plt.figure(constrained_layout=True, figsize=FIGSIZE)
    ax = fig.add_subplot(1, 1, 1, projection=ccrs.PlateCarree())
    ax.add_feature(cfeature.COASTLINE, linewidth=1)
    ax.add_feature(cfeature.BORDERS, linewidth=1)
    mesh = ax.pcolormesh(model["lon"], model["lat"], model["aod"], cmap=cmap, norm=norm, zorder=-20,
                         transform=ccrs.PlateCarree())
    fig.colorbar(mesh, ax=ax, orientation="vertical", extend="neither", label=COLOURBAR_LABEL)
    ax.set_title(title)
    gl = ax.gridlines(crs=ccrs.PlateCarree(), draw_labels=True, linewidth=2, color="gray", alpha=0.5,
                      linestyle="--")
    gl.right_labels = False
    gl.top_labels = False
    gl.xformatter = LONGITUDE_FORMATTER
    gl.yformatter = LATITUDE_FORMATTER
    ax.set_extent([model["lon"].min(), model["lon"].max(), model["lat"].min(), model["lat"].max()],
                  crs=ccrs.PlateCarree())
    valid = ~np.isnan(ec["SmoothedOpticalDepth_fill"])
    for edgecolor in ("k", None):       # black outline first, then the fill again on top
        for lon, lat, aod in zip(ec["lon"][valid], ec["lat"][valid], ec["SmoothedOpticalDepth_fill"][valid]):
            ax.add_patch(patches.Rectangle((lon, lat), *BOX_SIZE, edgecolor=edgecolor,
                                           facecolor=cmap(norm(aod))))
    fig.savefig(path)
    plt.close(fig)
    return float(vmax)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--earthcare-dir", required=True, type=Path,
                        help="folder with the ESA EarthCARE files (tools/download_earthcare.py)")
    parser.add_argument("--map-fc-offset", type=int, default=0,
                        help="forecast offset (h) of the map file (default 0: started 00 UTC on 16 August)")
    paths.add_data_dir_argument(parser)
    args = parser.parse_args(argv)

    model = read_data(paths.data_path("fig05", f"wildfire_aod355_map_COMPO_fc_offset{args.map_fc_offset}.nc",
                                      cli_value=args.data_dir))
    ec = earthcare_obs.frame_observations(args.earthcare_dir, model["track_lon_first"], model["track_lon_last"],
                                          qual_thresh=QUALITY_THRESHOLD, kinds=("", "_fill"))
    start, end = earthcare_obs.to_datetime(ec["time"][0]), earthcare_obs.to_datetime(ec["time"][-1])
    title = (f"{MODEL_TITLE} vs EarthCARE AOD\nFrame {earthcare_obs.FRAME}; "
             f"{start:%d-%m-%Y; %H:%M} - {end:%H:%M}")
    png = paths.output_path("fig05_earthcare_map.png")
    vmax = make_figure(model, ec, title, png)

    valid = ~np.isnan(ec["SmoothedOpticalDepth_fill"])
    numbers = {
        "title": title,
        "colourbar_label": COLOURBAR_LABEL,
        "colourbar_max": vmax,
        "model_experiment": model["experiment"],
        "model_expver": model["expver"],
        "model_initialization_time": model["initialization_time"],
        "model_valid_time": model["valid_time"],
        "model_forecast_step_hours": model["step_hours"],
        "model_forecast_offset_hours": model["offset_hours"],
        "model_aod355_max": float(np.max(model["aod"])),
        "earthcare_profiles": int(ec["lat"].size),
        "earthcare_aod_max": float(np.nanmax(ec["SmoothedOpticalDepth"])),
        "earthcare_aod_fill_max": float(np.nanmax(ec["SmoothedOpticalDepth_fill"])),
        "earthcare_aod_fill_mean": float(np.nanmean(ec["SmoothedOpticalDepth_fill"])),
        "earthcare_aod_fill_points": int(np.count_nonzero(valid)),
        "acknowledgement": earthcare_obs.ACKNOWLEDGEMENT,
    }
    with open(paths.output_path("fig05_numbers.json"), "w") as f:
        json.dump(numbers, f, indent=2)
    print(f"wrote {png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
