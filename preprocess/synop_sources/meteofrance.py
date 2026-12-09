"""Météo-France "Données climatologiques de base - horaires" (Licence Ouverte 2.0, Etalab).

One gzipped CSV per département and period (``H_<dep>_previous-2020-2024.csv.gz``), all
stations of the département.  Field ``GLO``: hourly global radiation in J cm-2, UTC.
``NUM_POSTE`` is the 8-digit Météo-France station number, not the WMO id, and the files
give no WMO id: stations are matched by position (see ``synop_radiation.py``).
Because the département of a station is not known beforehand, all metropolitan
départements are downloaded (about 2.4 GB in total, cached); the rows of the two days
are extracted once into a small CSV so that re-runs do not re-read the large files.
"""

import gzip
from datetime import timedelta

import pandas as pd

from .common import (WINDOW_END, WINDOW_START, SourceResult, empty_series)

INFO = dict(
    key="meteofrance",
    label="Météo-France",
    licence="Licence Ouverte / Open Licence version 2.0 (Etalab), compatible with CC BY 4.0 "
            "(https://www.etalab.gouv.fr/licence-ouverte-open-licence/)",
    attribution="Source: Météo-France, Données climatologiques de base - horaires "
                "(field GLO), Licence Ouverte 2.0; "
                "https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-horaires/",
    url="https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/HOR/",
)
BASE = "https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/HOR"
DEPARTMENTS = [f"{i:02d}" for i in range(1, 96)]         # 20 = Corsica (2A + 2B together)
J_CM2_PER_H_TO_W_M2 = 1e4 / 3600.0
EXTRACT = "extract_20240329T23_20240331T01.csv"


def _extract_day_rows(path):
    keep = []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for chunk in pd.read_csv(fh, sep=";", usecols=["NUM_POSTE", "NOM_USUEL", "LAT", "LON", "ALTI",
                                                       "AAAAMMJJHH", "GLO"],
                                 dtype={"NUM_POSTE": str, "AAAAMMJJHH": str}, chunksize=500_000):
            t = pd.to_datetime(chunk["AAAAMMJJHH"], format="%Y%m%d%H", errors="coerce")
            sel = (t >= WINDOW_START) & (t <= WINDOW_END)
            if sel.any():
                part = chunk[sel].copy()
                part["time"] = t[sel]
                keep.append(part)
    return pd.concat(keep) if keep else None


def load(stations, dl):
    extract = dl.path("meteofrance", EXTRACT)
    if extract.exists():
        dl.log("  meteofrance: using the cached extract (delete it to re-read the raw files)")
        dl.n_cached += 1
        rows = pd.read_csv(extract, dtype={"NUM_POSTE": str}, parse_dates=["time"])
    else:
        parts, missing = [], []
        for dep in DEPARTMENTS:
            fn = f"H_{dep}_previous-2020-2024.csv.gz"
            try:
                path = dl.get(f"{BASE}/{fn}", "meteofrance", fn)
            except RuntimeError as exc:
                missing.append(dep)
                dl.log(f"  meteofrance: département {dep}: not downloaded ({exc})")
                continue
            part = _extract_day_rows(path)
            if part is not None:
                parts.append(part)
        rows = pd.concat(parts, ignore_index=True)
        rows.drop(columns=["AAAAMMJJHH"]).to_csv(extract if not missing else extract.with_suffix(".incomplete"),
                                                 index=False)
    rows = rows.rename(columns={"NUM_POSTE": "source_id"})
    rows["ghi"] = rows["GLO"] * J_CM2_PER_H_TO_W_M2
    have = rows.groupby("source_id")["ghi"].apply(lambda s: s.notna().any())
    rows = rows[rows["source_id"].isin(have[have].index)]
    meta = (rows.sort_values("time").groupby("source_id")
            .agg(name=("NOM_USUEL", "first"), lat=("LAT", "first"), lon=("LON", "first"),
                 elev=("ALTI", "first")).reset_index())
    meta["wmo"] = None
    ser = rows.pivot_table(index="time", columns="source_id", values="ghi", aggfunc="first")
    ser = ser.reindex(pd.date_range(WINDOW_START, WINDOW_END, freq="1h"))
    ser.index.name = "time"
    if ser.shape[1] == 0:
        ser = empty_series()
    return SourceResult(candidates=meta[["source_id", "name", "lat", "lon", "elev", "wmo"]],
                        series=ser, step=timedelta(hours=1), stamp="end",
                        stamp_doc="hourly value stamped at the END of the hour (UTC); "
                                  "convention verified against the ECMWF values",
                        official=False,
                        message=f"{meta.shape[0]} stations with GLO data on the day (all of France)",
                        conversion="GLO [J cm-2 per hour] x 1e4 / 3600 = W m-2", **INFO)
