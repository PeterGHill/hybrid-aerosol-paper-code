"""DMI Meteorological Observation Open Data (CC BY 4.0), no API key.

``radia_glob_past1h``: global radiation, mean over the past hour (W m-2).  The ``observed``
time stamp is the END of the hour (checked against the ECMWF values, see the report).
DMI ``stationId`` is the WMO id for SYNOP stations -> official WMO mapping.
"""

import json
from datetime import timedelta

import pandas as pd

from .common import (DAY_START, WINDOW_END, WINDOW_START, SourceResult, empty_series)

INFO = dict(
    key="dmi",
    label="DMI",
    licence="CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); DMI Open Data",
    attribution="Contains data from the Danish Meteorological Institute (DMI) Open Data "
                "(Meteorological Observation API, parameter radia_glob_past1h), "
                "https://opendatadocs.dmi.dk/ , licensed CC BY 4.0",
    url="https://opendataapi.dmi.dk/v2/metObs",
)
BASE = "https://opendataapi.dmi.dk/v2/metObs/collections"
PARAM = "radia_glob_past1h"


def _fmt(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc(text):
    """ISO time string with 'Z' -> naive UTC Timestamp."""
    return pd.Timestamp(text).tz_convert("UTC").tz_localize(None)


def load(stations, dl):
    sta_path = dl.get(f"{BASE}/station/items?limit=10000", "dmi", "stations.json")
    feats = json.loads(sta_path.read_text())["features"]
    wanted = set(stations["stnid"])
    sel = {}
    for f in feats:
        p = f["properties"]
        sid = p["stationId"]
        if sid not in wanted or PARAM not in (p.get("parameterId") or []):
            continue
        vf = _utc(p["validFrom"])
        vt = None if p.get("validTo") is None else _utc(p["validTo"])
        if vf <= pd.Timestamp(DAY_START) and (vt is None or vt > pd.Timestamp(DAY_START)):
            sel[sid] = f
    rows, series = [], {}
    for sid, f in sorted(sel.items()):
        p = f["properties"]
        url = (f"{BASE}/observation/items?stationId={sid}&parameterId={PARAM}"
               f"&datetime={_fmt(WINDOW_START)}/{_fmt(WINDOW_END)}&limit=1000")
        try:
            path = dl.get(url, "dmi", f"obs_{sid}_{PARAM}_20240329T23_20240331T01.json")
        except RuntimeError as exc:
            dl.log(f"  dmi: {sid}: not downloaded ({exc})")
            continue
        recs = json.loads(path.read_text())["features"]
        if not recs:
            continue
        s = pd.Series({_utc(r["properties"]["observed"]): r["properties"]["value"]
                       for r in recs}, dtype="float64").sort_index()
        s = s[(s.index >= WINDOW_START) & (s.index <= WINDOW_END)]
        if s.notna().sum() == 0:
            continue
        s.index.name = "time"
        series[sid] = s
        lon, lat = f["geometry"]["coordinates"][:2]
        h = p.get("stationHeight")
        rows.append(dict(source_id=sid, name=p.get("name"), lat=lat, lon=lon,
                         elev=float("nan") if h is None else h, wmo=sid))
    cand = pd.DataFrame(rows, columns=["source_id", "name", "lat", "lon", "elev", "wmo"])
    ser = pd.DataFrame(series) if series else empty_series()
    return SourceResult(candidates=cand, series=ser, step=timedelta(hours=1), stamp="end",
                        stamp_doc="radia_glob_past1h: mean over the past hour, 'observed' = end of hour (UTC)",
                        official=True,
                        message=f"{len(cand)} DMI stations with {PARAM} on the day",
                        conversion="already W m-2 (hourly mean), no conversion", **INFO)
