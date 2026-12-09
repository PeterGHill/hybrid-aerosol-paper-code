"""KNMI Data Platform, hourly validated in-situ observations (CC BY 4.0).

Dataset ``hourly-in-situ-meteorological-observations-validated`` v1.0, one NetCDF file per
hour with all stations; variable ``Q``: global radiation, hourly sum in J cm-2; the ``time`` variable
of a file is the END of the hourly interval (UTC); the HH in the file name is the START hour.  The 10-minute
dataset would be closer to the ECMWF values, but needs ~150 API calls, which is not
feasible with the shared anonymous quota (about one successful call per minute observed).

The Open Data API needs an API key.  KNMI publishes an *anonymous* key for public use
on its developer page (https://developer.dataplatform.knmi.nl/open-data-api, shared by
all unregistered users, rate-limited to 50 requests/minute).  This module reads that
published key from the page at run time, keeps it in memory only and never writes it to
disk, to the cache or to the log.  No registration or credentials of ours are involved.
If the shared key is rate-limited for too long the source is skipped with a message.
"""

import re
import time
from datetime import timedelta

import pandas as pd

from .common import (WINDOW_END, WINDOW_START, SourceResult, empty_series)

INFO = dict(
    key="knmi",
    label="KNMI",
    licence="CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); KNMI Data Platform",
    attribution="Source: KNMI (Royal Netherlands Meteorological Institute), KNMI Data Platform, "
                "dataset hourly-in-situ-meteorological-observations-validated v1.0 (variable Q), "
                "licensed CC BY 4.0; https://dataplatform.knmi.nl/",
    url="https://dataplatform.knmi.nl/dataset/hourly-in-situ-meteorological-observations-validated-1-0",
)
KEY_PAGE = "https://developer.dataplatform.knmi.nl/open-data-api"
API = ("https://api.dataplatform.knmi.nl/open-data/v1/datasets/"
       "hourly-in-situ-meteorological-observations-validated/versions/1.0")
PREFIX = "hourly-observations-validated-"
J_CM2_PER_H_TO_W_M2 = 1e4 / 3600.0
MIN_INTERVAL_S = 1.4          # stay below 50 requests/minute
MAX_WAIT_S = 900              # give up after this much uninterrupted waiting on 429 responses


class _Api:
    def __init__(self, dl):
        self.dl = dl
        self.key = None
        self.last = 0.0
        self.waited = 0.0

    def fetch_key(self):
        html = self.dl.session.get(KEY_PAGE, timeout=60).text
        m = re.search(r"eyJ[A-Za-z0-9_\-=.]{20,}", html)
        if not m:
            raise RuntimeError("no anonymous API key is published on the KNMI developer page")
        self.key = m.group(0)

    def get(self, path, **params):
        url = f"{API}{path}"
        while True:
            dt = time.monotonic() - self.last
            if dt < MIN_INTERVAL_S:
                time.sleep(MIN_INTERVAL_S - dt)
            self.last = time.monotonic()
            r = self.dl.session.get(url, headers={"Authorization": self.key}, params=params, timeout=60)
            if r.status_code == 429:
                if self.waited >= MAX_WAIT_S:
                    raise RuntimeError("KNMI anonymous key is rate limited (HTTP 429, shared quota)")
                time.sleep(20)
                self.waited += 20
                continue
            if r.status_code == 403 or r.status_code == 401:
                raise RuntimeError(f"KNMI anonymous key was refused (HTTP {r.status_code})")
            r.raise_for_status()
            self.waited = 0.0                 # the limit applies to uninterrupted waiting
            return r.json()



def _name(t):
    return f"{PREFIX}{t:%Y%m%d-%H}.nc"


def load(stations, dl):
    import xarray as xr

    expected = [_name(t) for t in pd.date_range(WINDOW_START, WINDOW_END, freq="1h")]
    todo = [n for n in expected if not dl.path("knmi", n).exists()]
    if todo:
        api = _Api(dl)
        api.fetch_key()
        out = api.get("/files", maxKeys=len(expected) + 2,
                      startAfterFilename=_name(WINDOW_START - timedelta(hours=1)))
        listed = {f["filename"] for f in out["files"]}
        for n in todo:
            if n not in listed:
                return SourceResult.failed(INFO, f"{n} is not in the KNMI file listing")
        for n in todo:
            info = api.get(f"/files/{n}/url")
            dl.get(info["temporaryDownloadUrl"], "knmi", n, check_size=False)
    series, meta = {}, {}
    for n in expected:
        with xr.open_dataset(dl.path("knmi", n)) as ds:
            if "Q" not in ds:
                continue
            # file `time` = END of the hourly interval (UTC); the file name label is the START hour
            stamp = pd.Timestamp(ds["time"].values[0])
            ids = [str(x) for x in ds["station"].values]
            q = ds["Q"].values.reshape(len(ids), -1)[:, 0].astype("float64")
            for i, sid in enumerate(ids):
                series.setdefault(sid, {})[stamp] = q[i] * J_CM2_PER_H_TO_W_M2
                if sid not in meta:
                    meta[sid] = dict(
                        source_id=sid,
                        name=str(ds["stationname"].values[i]) if "stationname" in ds else sid,
                        lat=float(ds["lat"].values[i]), lon=float(ds["lon"].values[i]),
                        elev=float(ds["height"].values[i]) if "height" in ds else float("nan"),
                        wmo=sid[-5:] if re.search(r"\d{5}$", sid) else None)
    ser = pd.DataFrame({k: pd.Series(v) for k, v in series.items()}).sort_index()
    ser = ser.reindex(pd.date_range(WINDOW_START, WINDOW_END, freq="1h"))
    ser.index.name = "time"
    ser = ser.loc[:, ser.notna().any()]
    cand = pd.DataFrame([meta[c] for c in ser.columns],
                        columns=["source_id", "name", "lat", "lon", "elev", "wmo"])
    if ser.shape[1] == 0:
        ser = empty_series()
    return SourceResult(candidates=cand, series=ser, step=timedelta(hours=1), stamp="end",
                        stamp_doc="hourly sum stamped at the END of the hour (UTC) by the file's time "
                                  "variable ('time indicating the end of the hourly measurement interval'); "
                                  "the HH in the file name is the start hour",
                        official=True,
                        message=f"{len(cand)} KNMI stations with Q on the day ({len(expected)} files)",
                        conversion="Q [J cm-2 per hour] x 1e4 / 3600 = W m-2", **INFO)
