"""Deutscher Wetterdienst Climate Data Center, 10-minute solar observations
(GeoNutzV; CC BY 4.0-compatible, "Quelle: Deutscher Wetterdienst").

``GS_10``: global radiation, 10-minute SUM in J cm-2; -999 = missing.
``MESS_DATUM`` (UTC): the DWD description says the sum over the "previous 10 minutes"
(= end stamp), but the data in the 2020-2025 historical files behave as START stamps:
agreement with the ECMWF values (mean |diff| 0.06 W m-2 for start, 5.9 W m-2 for end) and
the first/last non-zero values around sunrise/sunset.  The start-stamp convention is used.
The hourly DWD solar data are NOT used: they are sums over true solar-time hours, i.e.
shifted against UTC hours by a longitude-dependent amount.
DWD station ids are not WMO ids and DWD gives no WMO id in the CDC metadata, so the
stations are matched by position (see ``synop_radiation.py``).
"""

import re
import zipfile
from datetime import timedelta

import pandas as pd

from .common import (DAY_START, WINDOW_END, WINDOW_START, SourceResult, empty_series,
                     near_candidates)

INFO = dict(
    key="dwd",
    label="DWD",
    licence="CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/) under the DWD legal notice "
            "(https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise.html), "
            "GeoNutzV (Geodata Utilisation Ordinance)",
    attribution="Datenbasis: Deutscher Wetterdienst, Einzelwerte gemittelt (Source: Deutscher "
                "Wetterdienst, 10-minute values averaged); Climate Data Center, "
                "observations_germany/climate/10_minutes/solar (GS_10, global radiation), "
                "https://opendata.dwd.de/climate_environment/CDC/",
    url="https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/solar/",
)
BASE = "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/solar"
J_CM2_PER_10MIN_TO_W_M2 = 1e4 / 600.0


def _geo_for_day(text):
    """Position valid on DAY_START from a Metadaten_Geographie text."""
    best = None
    day = int(DAY_START.strftime("%Y%m%d"))
    for line in text.splitlines():
        p = [x.strip() for x in line.split(";")]
        if len(p) < 7 or not p[0].isdigit():
            continue
        von = int(p[4])
        bis = int(p[5]) if p[5] else 99999999
        if von <= day <= bis:
            best = (float(p[1]), float(p[2]), float(p[3]), p[6])
    return best


def load(stations, dl):
    listing = dl.get(BASE + "/historical/", "dwd", "historical_listing.html")
    html = listing.read_text(errors="replace")
    day = int(DAY_START.strftime("%Y%m%d"))
    files = {}
    for m in re.finditer(r'href="(10minutenwerte_SOLAR_(\d{5})_(\d{8})_(\d{8})_hist\.zip)"', html):
        name, sid, a, b = m.group(1), m.group(2), int(m.group(3)), int(m.group(4))
        if a <= day <= b:
            files[sid] = name
    # station positions from the (tiny) per-station metadata zips
    rows = []
    for sid in sorted(files):
        try:
            p = dl.get(f"{BASE}/meta_data/Meta_Daten_zehn_min_sd_{sid}.zip", "dwd", "meta",
                       f"Meta_Daten_zehn_min_sd_{sid}.zip", check_size=False)
            with zipfile.ZipFile(p) as z:
                gname = next(n for n in z.namelist() if n.startswith("Metadaten_Geographie"))
                geo = _geo_for_day(z.read(gname).decode("latin1"))
        except (RuntimeError, StopIteration, zipfile.BadZipFile) as exc:
            dl.log(f"  dwd: no metadata for station {sid}: {exc}")
            continue
        if geo is None:
            continue
        elev, lat, lon, name = geo
        rows.append(dict(source_id=sid, name=name, lat=lat, lon=lon, elev=elev, wmo=None))
    allc = pd.DataFrame(rows, columns=["source_id", "name", "lat", "lon", "elev", "wmo"])
    near = near_candidates(allc, stations)
    keep, series = [], {}
    for c in near.itertuples():
        try:
            p = dl.get(f"{BASE}/historical/{files[c.source_id]}", "dwd", files[c.source_id])
        except RuntimeError as exc:
            dl.log(f"  dwd: {c.source_id}: not downloaded ({exc})")
            continue
        with zipfile.ZipFile(p) as z:
            pname = next(n for n in z.namelist() if n.startswith("produkt"))
            with z.open(pname) as fh:
                df = pd.read_csv(fh, sep=";", skipinitialspace=True,
                                 usecols=["MESS_DATUM", "GS_10"], dtype={"MESS_DATUM": str})
        t = pd.to_datetime(df["MESS_DATUM"], format="%Y%m%d%H%M")
        s = pd.Series(df["GS_10"].where(df["GS_10"] > -900).values, index=t) * J_CM2_PER_10MIN_TO_W_M2
        s = s[(s.index >= WINDOW_START) & (s.index <= WINDOW_END)]
        if s.notna().sum() == 0:
            continue                                   # station without global radiation
        s.index.name = "time"
        series[c.source_id] = s
        keep.append(c.Index)
    cand = near.loc[keep].reset_index(drop=True)
    ser = pd.DataFrame(series) if series else empty_series()
    return SourceResult(candidates=cand, series=ser, step=timedelta(minutes=10), stamp="start",
                        stamp_doc="10-minute value stamped at the START of the interval (UTC); "
                                  "the DWD description says 'previous 10 minutes' (end), but the data "
                                  "agree with the ECMWF values (0.06 vs 5.9 W m-2) and with sunrise/sunset "
                                  "only if the stamp is the interval start",
                        official=False,
                        message=(f"{len(allc)} DWD 10-min solar stations covering the day, "
                                 f"{len(near)} near an ECMWF station, {len(cand)} with GS_10 data"),
                        conversion="GS_10 [J cm-2 per 10 min] x 1e4 / 600 = W m-2", **INFO)
