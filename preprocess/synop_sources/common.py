"""Shared helpers for the open SYNOP radiation sources.

* :class:`Downloader`   cached, polite, size-limited HTTP downloads
* :class:`SourceResult` what every source module returns
* geometry helpers (:func:`haversine_km`, :func:`near_candidates`)

No credentials are used or stored anywhere in this package.
"""

import dataclasses
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

USER_AGENT = "hybaer-synop-radiation/0.1 (open-data rebuild of paper Fig. 4; ECMWF)"

#: The day to build (UTC) and the window of native time stamps that is loaded.
DAY_START = datetime(2024, 3, 30, 0, 0)
WINDOW_START = DAY_START - timedelta(hours=1)          # one hour before (start-stamp checks)
WINDOW_END = DAY_START + timedelta(days=1, hours=1)     # 31 Mar 01:00 (inclusive)

MATCH_MAX_KM = 2.0
MATCH_MAX_DZ_M = 50.0


class BudgetExceeded(RuntimeError):
    """Raised when a download would exceed the total download limit."""


class Downloader:
    """HTTP downloads into a cache folder; existing files are never fetched again.

    ``max_bytes`` limits the total of *new* downloads of one run (checked with
    the Content-Length of a HEAD request before every download).
    """

    def __init__(self, cache_dir, max_bytes=5 * 1024 ** 3, pause=0.0, log=print):
        self.cache_dir = Path(cache_dir)
        self.max_bytes = max_bytes
        self.pause = pause
        self.log = log
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.bytes_downloaded = 0
        self.n_downloaded = 0
        self.n_cached = 0

    # ------------------------------------------------------------------ files
    def path(self, *parts):
        return self.cache_dir.joinpath(*parts)

    def get(self, url, *parts, headers=None, params=None, retries=4, check_size=True):
        """Download ``url`` to ``cache_dir/parts`` unless it exists; return the path."""
        dest = self.path(*parts)
        if dest.exists() and dest.stat().st_size > 0:
            self.n_cached += 1
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        if check_size:
            size = self._content_length(url, headers=headers, params=params)
            if size is not None and self.bytes_downloaded + size > self.max_bytes:
                raise BudgetExceeded(
                    f"download of {url} ({size / 1e6:.0f} MB) would exceed the limit of "
                    f"{self.max_bytes / 1e9:.1f} GB (already {self.bytes_downloaded / 1e9:.2f} GB)")
        tmp = dest.with_name(dest.name + ".part")
        last = None
        for attempt in range(retries):
            try:
                with self.session.get(url, headers=headers, params=params, stream=True,
                                      timeout=(30, 120)) as r:
                    if r.status_code in (429, 500, 502, 503, 504):
                        raise requests.HTTPError(f"HTTP {r.status_code}", response=r)
                    r.raise_for_status()
                    n = 0
                    with open(tmp, "wb") as fh:
                        for chunk in r.iter_content(1 << 20):
                            fh.write(chunk)
                            n += len(chunk)
                    if n == 0:
                        raise requests.HTTPError("empty response", response=r)
                tmp.replace(dest)
                self.bytes_downloaded += n
                self.n_downloaded += 1
                if self.pause:
                    time.sleep(self.pause)
                return dest
            except (requests.RequestException, OSError) as exc:
                last = exc
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status is not None and 400 <= status < 500 and status != 429:
                    break                                   # no point in retrying 404 etc.
                time.sleep(min(60, 2 ** attempt * 3))
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"download failed: {url}: {last}")

    def _content_length(self, url, headers=None, params=None):
        try:
            r = self.session.head(url, headers=headers, params=params, timeout=60,
                                  allow_redirects=True)
            if r.ok and "Content-Length" in r.headers:
                return int(r.headers["Content-Length"])
        except requests.RequestException:
            pass
        return None

    def head_ok(self, url):
        try:
            return self.session.head(url, timeout=60, allow_redirects=True).ok
        except requests.RequestException:
            return False

    def stats(self):
        return (f"{self.n_downloaded} files downloaded ({self.bytes_downloaded / 1e6:.0f} MB), "
                f"{self.n_cached} taken from the cache")


@dataclasses.dataclass
class SourceResult:
    """Return value of every ``load()`` of a source module.

    ``candidates``   DataFrame: source_id, name, lat, lon, elev, wmo (WMO id from the
                     source's own metadata, or None); only stations with data in the window.
    ``series``       DataFrame, index = UTC stamps of the *native* time step (as stamped by
                     the provider), columns = source_id, values = mean GHI in W m-2 over the
                     native step, NaN where missing.
    ``step``         native step (``timedelta``).
    ``stamp``        documented convention: ``"end"`` (stamp = end of the averaging interval).
    ``official``     True if ``candidates.wmo`` is an official WMO mapping.
    """

    key: str
    label: str
    licence: str
    attribution: str
    url: str
    status: str = "ok"                 # ok | skipped | failed
    message: str = ""
    candidates: pd.DataFrame = None
    series: pd.DataFrame = None
    step: timedelta = timedelta(hours=1)
    stamp: str = "end"
    stamp_doc: str = ""
    official: bool = False
    conversion: str = ""

    @classmethod
    def skipped(cls, info, message):
        return cls(status="skipped", message=message, **info)

    @classmethod
    def failed(cls, info, message):
        return cls(status="failed", message=message, **info)


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0088 * np.arcsin(np.sqrt(a))


def near_candidates(cand, stations, max_km=MATCH_MAX_KM, max_dz=MATCH_MAX_DZ_M):
    """Rows of ``cand`` (lat, lon, elev) within the match tolerance of any station.

    Used to avoid downloading data of stations that cannot be matched.  The
    elevation test is left out if the candidate has no elevation.
    """
    keep = np.zeros(len(cand), dtype=bool)
    for i, c in enumerate(cand.itertuples()):
        d = haversine_km(c.lat, c.lon, stations["lat"].values, stations["lon"].values)
        ok = d <= max_km
        if not np.isnan(c.elev):
            ok &= np.abs(stations["elev"].values - c.elev) <= max_dz
        keep[i] = ok.any()
    return cand[keep].reset_index(drop=True)


def empty_series():
    return pd.DataFrame(index=pd.DatetimeIndex([], name="time"))


def window_index(step):
    """All native stamps from WINDOW_START to WINDOW_END (inclusive)."""
    return pd.date_range(WINDOW_START, WINDOW_END, freq=step)
