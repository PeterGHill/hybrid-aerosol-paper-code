"""MeteoSwiss Open Government Data, SwissMetNet (CC BY 4.0, "Source: MeteoSwiss").

Hourly file per station, parameter ``gre000h0`` (global radiation, hourly mean, W m-2).
Time stamp = END of the hourly interval, UTC (MeteoSwiss "Download data" page).
Station metadata give the WIGOS id ``0-20000-0-<WMO id>``  -> official WMO mapping.
"""

from datetime import timedelta
import pandas as pd

from .common import (WINDOW_END, WINDOW_START, SourceResult, empty_series, near_candidates)

INFO = dict(
    key="meteoswiss",
    label="MeteoSwiss",
    licence="CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); "
            "MeteoSwiss Open Government Data terms of use",
    attribution="Source: MeteoSwiss (Federal Office of Meteorology and Climatology MeteoSwiss), "
                "SwissMetNet automatic weather stations, parameter gre000h0 (hourly mean global "
                "radiation); https://opendatadocs.meteoswiss.ch/general/terms-of-use",
    url="https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/",
)
BASE = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn"
PARAM = "gre000h0"


def load(stations, dl):
    meta_path = dl.get(f"{BASE}/ogd-smn_meta_stations.csv", "meteoswiss", "ogd-smn_meta_stations.csv")
    meta = pd.read_csv(meta_path, sep=";", encoding="cp1252")
    meta["wmo"] = meta["station_wigos_id"].str.extract(r"^0-20000-0-(\d{5})$")[0]
    wanted = set(stations["stnid"])
    # stations of the ECMWF list without a 5-digit WMO id are matched by position
    odd = stations[~stations["stnid"].str.fullmatch(r"\d{5}")]
    near = pd.Series(False, index=meta.index)
    if len(odd):
        probe = meta.rename(columns={"station_coordinates_wgs84_lat": "lat",
                                     "station_coordinates_wgs84_lon": "lon",
                                     "station_height_masl": "elev"})[["lat", "lon", "elev"]]
        near.loc[near_candidates(probe.reset_index(), odd).get("index", [])] = True
    meta = meta[meta["wmo"].isin(wanted) | near].copy()
    rows, series = [], {}
    n_nodata = 0
    for m in meta.itertuples():
        abbr = m.station_abbr.lower()
        fn = f"ogd-smn_{abbr}_h_historical_2020-2029.csv"
        try:
            path = dl.get(f"{BASE}/{abbr}/{fn}", "meteoswiss", fn)
        except RuntimeError as exc:
            dl.log(f"  meteoswiss: {m.station_abbr} ({m.wmo}): not downloaded ({exc})")
            continue
        df = pd.read_csv(path, sep=";", encoding="cp1252", usecols=["reference_timestamp", PARAM],
                         dtype={PARAM: "float64"})
        t = pd.to_datetime(df["reference_timestamp"], format="%d.%m.%Y %H:%M")
        s = pd.Series(df[PARAM].values, index=t)
        s = s[(s.index >= WINDOW_START) & (s.index <= WINDOW_END)]
        if s.notna().sum() == 0:
            n_nodata += 1
            continue
        s.index.name = "time"
        series[m.station_abbr] = s
        rows.append(dict(source_id=m.station_abbr, name=m.station_name,
                         lat=m.station_coordinates_wgs84_lat, lon=m.station_coordinates_wgs84_lon,
                         elev=m.station_height_masl, wmo=m.wmo))
    cand = pd.DataFrame(rows, columns=["source_id", "name", "lat", "lon", "elev", "wmo"])
    ser = pd.DataFrame(series) if series else empty_series()
    msg = (f"{len(cand)} stations with {PARAM} data on the day "
           f"({n_nodata} with WMO id in the station list have no radiation data)")
    return SourceResult(candidates=cand, series=ser, step=timedelta(hours=1), stamp="end",
                        stamp_doc="hourly value stamped at the END of the hour (UTC): "
                                  "ReferenceTS 16:00 = 15:10-16:00",
                        official=True, message=msg,
                        conversion="gre000h0 is already a W m-2 mean, no conversion", **INFO)
