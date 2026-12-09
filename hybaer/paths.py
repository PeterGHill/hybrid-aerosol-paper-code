"""Data and output folders, and offline Natural Earth map data for cartopy.

Data folder
    ``--data-dir DIR`` on the command line (see :func:`add_data_dir_argument`),
    else the environment variable ``HYBAER_DATA_DIR``, else ``<repo>/data``.
Output folder
    ``<repo>/output`` (created on demand by :func:`output_dir` / :func:`output_path`).
Map data
    Importing this module points cartopy at an offline Natural Earth copy
    (the ``cartopy_offlinedata`` conda package) and makes any attempt by
    cartopy to download data raise ``RuntimeError``.
"""

import os
import sys
import warnings
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR_ENV = "HYBAER_DATA_DIR"
OUTPUT_DIR = REPO_ROOT / "output"


# ---------------------------------------------------------------- data folder
def add_data_dir_argument(parser):
    """Add ``--data-dir`` to an :class:`argparse.ArgumentParser`."""
    parser.add_argument(
        "--data-dir",
        default=None,
        help=f"Folder holding the processed figure data "
             f"(default: ${DATA_DIR_ENV}, else <repo>/data).",
    )
    return parser


def data_dir(cli_value=None):
    """Return the data folder as a :class:`~pathlib.Path` (not created).

    Priority: ``cli_value`` (the ``--data-dir`` argument), ``$HYBAER_DATA_DIR``,
    ``<repo>/data``.
    """
    value = cli_value or os.environ.get(DATA_DIR_ENV)
    path = Path(value).expanduser() if value else REPO_ROOT / "data"
    return path.resolve()


def data_path(*parts, cli_value=None):
    """Path of a file inside the data folder."""
    return data_dir(cli_value).joinpath(*parts)


# -------------------------------------------------------------- output folder
def output_dir():
    """Return ``<repo>/output``, creating it if needed."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR


def output_path(*parts):
    """Path of a file inside ``output/``; parent folders are created."""
    path = output_dir().joinpath(*parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


# ------------------------------------------------------------ offline cartopy
def _offline_candidates():
    env = os.environ.get("CARTOPY_DATA_DIR")
    if env:
        yield Path(env)
    for prefix in (os.environ.get("CONDA_PREFIX"), sys.prefix):
        if prefix:
            yield Path(prefix) / "share" / "cartopy"


def find_offline_map_dir():
    """Return the folder holding ``shapefiles/natural_earth`` or ``None``."""
    for cand in _offline_candidates():
        if (cand / "shapefiles" / "natural_earth").is_dir():
            return cand
    return None


def setup_cartopy_offline():
    """Use offline Natural Earth data and forbid downloads.

    Returns the offline data folder (or ``None`` if cartopy or the data is not
    installed).  After this call any cartopy attempt to fetch data over the
    network raises ``RuntimeError`` instead.
    """
    try:
        import cartopy
        import cartopy.io
    except ImportError:
        return None

    offline = find_offline_map_dir()
    if offline is not None:
        cartopy.config["pre_existing_data_dir"] = offline
    else:
        warnings.warn(
            "No offline Natural Earth data found (looked in $CARTOPY_DATA_DIR, "
            "$CONDA_PREFIX/share/cartopy, sys.prefix/share/cartopy). Install the "
            "conda package 'cartopy_offlinedata'. Maps will fail unless the "
            "shapefiles are already present in cartopy's data_dir.",
            RuntimeWarning,
            stacklevel=2,
        )

    def _no_download(self, url):
        raise RuntimeError(
            f"cartopy tried to download {url}; downloads are disabled. "
            "Install 'cartopy_offlinedata' (see environment.yml)."
        )

    # All cartopy downloaders (Natural Earth, GSHHS, SRTM) fetch via this method.
    cartopy.io.Downloader._urlopen = _no_download
    return offline


setup_cartopy_offline()
