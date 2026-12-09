#!/usr/bin/env python
"""Open-data replacement for the SYNOP global radiation of Fig. 4 (30 March 2024).

Builds 3-hourly mean global horizontal irradiance (GHI, W m-2, mean over the 3 h ending
at 03, 06, ..., 24 UTC) for the SYNOP stations of Fig. 4 from national open-data services
(no accounts, no credentials), and compares it with the ECMWF observations used in the
paper (the ``--stations`` CSV: columns stnid, lat, lon, elev, obs_3h ... obs_24h).

Sources (``preprocess/synop_sources/``): MeteoSwiss, DWD, Météo-France, DMI, KNMI;
MIDAS Open (UK) is probed and skipped because it needs a login.

Output (in ``<data-dir>/fig04/``):
    open_synop_radiation_20240330.nc      stations x time(8) GHI + metadata + licences
    open_synop_station_mapping.csv        WMO id <-> source station table
Side products in the cache folder (not for publication, they contain the ECMWF values):
    comparison_report_20240330.txt, comparison_stations_20240330.csv

Usage:
    python preprocess/synop_radiation.py --stations fig4-synop-stations.csv \
        [--cache-dir DIR] [--data-dir DIR]
"""

import argparse
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hybaer import paths  # noqa: E402
from synop_sources import dmi, dwd, knmi, meteofrance, meteoswiss, midas  # noqa: E402
from synop_sources.common import (  # noqa: E402
    DAY_START, MATCH_MAX_DZ_M, MATCH_MAX_KM, BudgetExceeded, Downloader, SourceResult,
    haversine_km)

#: priority order: sources with an official WMO mapping first
SOURCES = [meteoswiss, dmi, knmi, dwd, meteofrance, midas]
OBS_COLS = [f"obs_{h}h" for h in range(3, 25, 3)]
END_TIMES = pd.DatetimeIndex([DAY_START + timedelta(hours=h) for h in range(3, 25, 3)], name="time")
RELATIVE_LIMIT = 0.05
LIST_CAP = 30
OUTPUT_NC = "open_synop_radiation_20240330.nc"
OUTPUT_MAP = "open_synop_station_mapping.csv"


# ------------------------------------------------------------------ input
def read_stations(path):
    st = pd.read_csv(path, dtype={"stnid": str})
    st["ecmwf_daily"] = st[OBS_COLS].mean(axis=1, skipna=False)
    return st


# ---------------------------------------------------------------- means
def three_hourly(series, step, stamp="end"):
    """3-hourly means (8 x stations) from native-step values.

    ``stamp="end"``: stamp = end of the averaging step, so the 3 h ending at T use the
    stamps T-3h+step ... T.  ``stamp="start"``: stamps T-3h ... T-step.
    An interval is missing (NaN) unless every native value in it is present.
    """
    n = int(timedelta(hours=3) / step)
    out = {}
    for col in series.columns:
        s = series[col]
        vals = []
        for end in END_TIMES:
            if stamp == "end":
                idx = pd.date_range(end - timedelta(hours=3) + step, end, freq=step)
            else:
                idx = pd.date_range(end - timedelta(hours=3), end - step, freq=step)
            v = s.reindex(idx).values
            vals.append(np.nan if (len(v) != n or np.isnan(v).any()) else v.mean())
        out[col] = vals
    return pd.DataFrame(out, index=END_TIMES)


# ---------------------------------------------------------------- matching
def match_source(res, stations):
    """Return a DataFrame of matches (one row per ECMWF station) for one source."""
    cand = res.candidates
    cols = ["wmo_id", "source", "source_id", "source_name", "method", "distance_km",
            "height_diff_m", "src_lat", "src_lon", "src_elev"]
    if cand is None or cand.empty:
        return pd.DataFrame(columns=cols)
    st = stations.set_index("stnid")
    rows = []
    if res.official:
        for c in cand.itertuples():
            if c.wmo in st.index:
                s = st.loc[c.wmo]
                d = float(haversine_km(c.lat, c.lon, s["lat"], s["lon"]))
                dz = float(c.elev - s["elev"]) if not np.isnan(c.elev) else np.nan
                rows.append((c.wmo, res.key, c.source_id, c.name, "official WMO id", d, dz,
                             c.lat, c.lon, c.elev))
    # nearest-station matching: for sources without a WMO mapping all stations; for sources
    # with one only the ECMWF stations whose id is not a 5-digit WMO number
    used_src = {r[2] for r in rows}
    used_wmo = {r[0] for r in rows}
    pool = st if not res.official else st[~st.index.str.fullmatch(r"\d{5}")]
    pairs = []
    for c in cand.itertuples():
        if c.source_id in used_src or len(pool) == 0:
            continue
        d = haversine_km(c.lat, c.lon, pool["lat"].values, pool["lon"].values)
        dz = c.elev - pool["elev"].values
        ok = (d <= MATCH_MAX_KM) & (np.abs(dz) <= MATCH_MAX_DZ_M)
        for j in np.flatnonzero(ok):
            pairs.append((d[j], c, pool.index[j], dz[j]))
    for d, c, wmo, dz in sorted(pairs, key=lambda p: p[0]):          # nearest first, one-to-one
        if c.source_id in used_src or wmo in used_wmo:
            continue
        used_src.add(c.source_id)
        used_wmo.add(wmo)
        rows.append((wmo, res.key, c.source_id, c.name,
                     f"nearest within {MATCH_MAX_KM:g} km and {MATCH_MAX_DZ_M:g} m",
                     float(d), float(dz), c.lat, c.lon, c.elev))
    return pd.DataFrame(rows, columns=cols)


# ------------------------------------------------------------- statistics
def diff_stats(df):
    """df: columns open, ecmwf (daily means).  Returns a dict of statistics."""
    d = (df["open"] - df["ecmwf"]).dropna()
    if d.empty:
        return dict(n=0, mean_diff=np.nan, mad=np.nan, max_abs=np.nan, max_station=None)
    return dict(n=len(d), mean_diff=d.mean(), mad=d.abs().mean(), max_abs=d.abs().max(),
                max_station=d.abs().idxmax())


def format_stats_table(rows):
    head = (f"{'source':<14}{'matched':>8}{'complete':>9}{'mean diff':>11}{'mean |diff|':>12}"
            f"{'max |diff|':>11}  at")
    lines = [head, "-" * len(head)]
    for r in rows:
        lines.append(f"{r['name']:<14}{r['matched']:>8d}{r['n']:>9d}{r['mean_diff']:>11.2f}"
                     f"{r['mad']:>12.2f}{r['max_abs']:>11.2f}  {r['max_station'] or ''}")
    return "\n".join(lines)


# ------------------------------------------------------------------ output
def write_netcdf(path, stations_out, ghi3, daily, sources_used, results):
    import xarray as xr

    n = len(stations_out)
    bnds = np.stack([END_TIMES - timedelta(hours=3), END_TIMES], axis=1)
    ds = xr.Dataset(
        data_vars={
            "ghi_3h_mean": (("station", "time"), ghi3.astype("float32"), {
                "standard_name": "surface_downwelling_shortwave_flux_in_air",
                "long_name": "global horizontal irradiance, mean over the 3 h ending at time",
                "units": "W m-2", "cell_methods": "time: mean",
                "comment": "NaN where the 3 h interval is incomplete in the source data (not filled)"}),
            "ghi_daily_mean": (("station",), daily.astype("float32"), {
                "standard_name": "surface_downwelling_shortwave_flux_in_air",
                "long_name": "global horizontal irradiance, daily mean (mean of the eight 3-hourly means)",
                "units": "W m-2", "cell_methods": "time: mean",
                "comment": "NaN if any of the eight 3-hourly means is missing"}),
            "wmo_id": (("station",), stations_out["wmo_id"].values.astype(str), {
                "long_name": "WMO station identifier (5 digits; the id used in the ECMWF list "
                             "for stations without WMO id)", "cf_role": "timeseries_id"}),
            "lat": (("station",), stations_out["src_lat"].values.astype("float64"), {
                "standard_name": "latitude", "units": "degrees_north",
                "comment": "station position as given by the data provider"}),
            "lon": (("station",), stations_out["src_lon"].values.astype("float64"), {
                "standard_name": "longitude", "units": "degrees_east",
                "comment": "station position as given by the data provider"}),
            "elevation": (("station",), stations_out["src_elev"].values.astype("float32"), {
                "standard_name": "height_above_mean_sea_level", "long_name": "station elevation",
                "units": "m", "positive": "up",
                "comment": "station height as given by the data provider"}),
            "source": (("station",), stations_out["source"].values.astype(str), {
                "long_name": "data provider (key); see the licence_<key> and attribution_<key> "
                             "global attributes"}),
            "source_station_id": (("station",), stations_out["source_id"].values.astype(str), {
                "long_name": "station identifier used by the data provider"}),
            "match_method": (("station",), stations_out["method"].values.astype(str), {
                "long_name": "how the WMO id was assigned to the provider's station"}),
            "time_bnds": (("time", "bnds"), bnds, {}),
        },
        coords={"station": np.arange(n, dtype="int32"), "time": END_TIMES.values},
    )
    ds["station"].attrs = {"long_name": "station index"}
    ds["time"].attrs = {"standard_name": "time", "long_name": "end of the 3 h averaging interval (UTC)",
                        "bounds": "time_bnds"}
    for v in ("ghi_3h_mean", "ghi_daily_mean", "lat", "lon", "elevation"):
        ds[v].attrs["coordinates"] = "wmo_id lat lon elevation"
    ds = ds.set_coords(["wmo_id", "lat", "lon", "elevation"])
    glob = {
        "Conventions": "CF-1.8",
        "title": "Surface global horizontal irradiance at European SYNOP stations, 30 March 2024, "
                 "3-hourly means from open national data",
        "summary": "Mean global horizontal irradiance over the 3 h ending at 03, 06, ..., 24 UTC on "
                   "30 March 2024, built from national open-data services (MeteoSwiss, DWD, "
                   "Meteo-France, DMI, KNMI where available) as an openly licensed alternative to "
                   "the ECMWF observations of Fig. 4 of the paper.",
        "history": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} created by "
                   f"preprocess/synop_radiation.py (hybrid-aerosol-paper-code)",
        "source": "; ".join(results[k].label for k in sources_used),
        "licence": "CC-BY-4.0 for this compilation; the underlying data keep the licences and "
                   "attribution requirements listed in licence_<key> / attribution_<key>",
        "references": "see retrieval/synop_radiation.md in hybrid-aerosol-paper-code",
        "sources_used": ", ".join(sources_used),
        "time_convention": "time = end of the 3 h interval, UTC; 24 UTC = 00 UTC of 31 March",
        "featureType": "timeSeries",
    }
    for k in sources_used:
        r = results[k]
        glob[f"licence_{k}"] = r.licence
        glob[f"attribution_{k}"] = r.attribution
        glob[f"url_{k}"] = r.url
        glob[f"interval_convention_{k}"] = r.stamp_doc
        glob[f"conversion_{k}"] = r.conversion
    ds.attrs = glob
    enc = {"time": {"units": "hours since 2024-03-30 00:00:00", "calendar": "standard", "dtype": "int32"},
           "time_bnds": {"units": "hours since 2024-03-30 00:00:00", "calendar": "standard", "dtype": "int32"},
           "ghi_3h_mean": {"_FillValue": np.float32(np.nan), "zlib": True},
           "ghi_daily_mean": {"_FillValue": np.float32(np.nan)},
           "lat": {"_FillValue": None}, "lon": {"_FillValue": None},
           "elevation": {"_FillValue": np.float32(np.nan)}}
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.to_netcdf(path, encoding=enc, format="NETCDF4")


# -------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stations", required=True, help="ECMWF station CSV (stnid, lat, lon, elev, obs_3h..obs_24h)")
    ap.add_argument("--cache-dir", default=os.environ.get("HYBAER_CACHE_DIR"),
                    help="download cache (default: $HYBAER_CACHE_DIR, else ~/.cache/hybaer/synop_open)")
    ap.add_argument("--sources", default=",".join(m.INFO["key"] for m in SOURCES),
                    help="comma-separated subset of: " + ",".join(m.INFO["key"] for m in SOURCES))
    ap.add_argument("--max-download-gb", type=float, default=5.0, help="limit for new downloads of one run")
    ap.add_argument("--convention", choices=["documented", "auto"], default="documented",
                    help="time-stamp convention: the one documented by each provider (default) or the one "
                         "that agrees best with the ECMWF values")
    paths.add_data_dir_argument(ap)
    args = ap.parse_args(argv)

    cache = Path(args.cache_dir).expanduser() if args.cache_dir else Path.home() / ".cache/hybaer/synop_open"
    out_dir = paths.data_path("fig04", cli_value=args.data_dir)
    cache.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = []

    def say(msg=""):
        print(msg, flush=True)
        report.append(msg)

    stations = read_stations(args.stations)
    say(f"ECMWF stations: {len(stations)} from {args.stations}")
    say(f"cache: {cache}\nstations/data output: {out_dir}")
    dl = Downloader(cache, max_bytes=int(args.max_download_gb * 1024 ** 3), log=say)

    # ----------------------------------------------------------- load sources
    wanted = [k.strip() for k in args.sources.split(",") if k.strip()]
    results = {}
    for mod in SOURCES:
        key = mod.INFO["key"]
        if key not in wanted:
            continue
        say(f"\n== {mod.INFO['label']} ({key})")
        try:
            res = mod.load(stations, dl)
        except BudgetExceeded as exc:
            say(f"  STOP: {exc}")
            return 2
        except Exception as exc:
            say(f"  FAILED ({type(exc).__name__}: {exc}); source skipped")
            if os.environ.get("HYBAER_DEBUG"):
                traceback.print_exc()
            res = SourceResult.failed(mod.INFO, str(exc))
        say(f"  {res.status.upper()}: {res.message}")
        results[key] = res
    say(f"\ndownloads in this run: {dl.stats()}")

    # --------------------------------------------- matching, 3-hourly means
    all_maps, conv_rows, ghi_by_source = [], [], {}
    for key, res in results.items():
        if res.status != "ok" or res.series is None or res.series.shape[1] == 0:
            continue
        mp = match_source(res, stations)
        if mp.empty:
            continue
        end3 = three_hourly(res.series[mp["source_id"].tolist()], res.step, "end")
        start3 = three_hourly(res.series[mp["source_id"].tolist()], res.step, "start")
        ecm = stations.set_index("stnid").loc[mp["wmo_id"], OBS_COLS].T
        ecm.index = END_TIMES
        ecm.columns = mp["source_id"].tolist()
        row = dict(key=key, label=res.label, stamp_doc=res.stamp_doc)
        for name, g in (("end", end3), ("start", start3)):
            dd = (g - ecm).abs().stack()
            row[f"mad_{name}"] = dd.mean()
            row[f"bias_{name}"] = (g - ecm).stack().mean()
            row[f"n_{name}"] = int(dd.notna().sum())
        use = res.stamp
        if args.convention == "auto" and row["mad_start"] < row["mad_end"]:
            use = "start"
        row["used"] = use
        conv_rows.append(row)
        g = end3 if use == "end" else start3
        ghi_by_source[key] = g
        mp["valid_intervals"] = [int(g[c].notna().sum()) for c in mp["source_id"]]
        all_maps.append(mp)
    if not all_maps:
        say("no station could be matched; nothing written")
        return 1
    allmap = pd.concat(all_maps, ignore_index=True)
    allmap["used"] = False
    order = {m.INFO["key"]: i for i, m in enumerate(SOURCES)}
    # one source per WMO id: highest priority source that has at least one valid interval
    for wmo, grp in allmap[allmap["valid_intervals"] > 0].groupby("wmo_id"):
        best = grp.assign(o=grp["source"].map(order)).sort_values("o").index[0]
        allmap.loc[best, "used"] = True
    used = allmap[allmap["used"]].copy().sort_values("wmo_id").reset_index(drop=True)

    # -------------------------------------------------------------- arrays
    ghi3 = np.full((len(used), 8), np.nan)
    for i, r in used.iterrows():
        ghi3[i] = ghi_by_source[r["source"]][r["source_id"]].values
    daily = ghi3.mean(axis=1)            # NaN if any of the 8 intervals is missing

    # -------------------------------------------------------------- outputs
    sources_used = [k for k in results if (used["source"] == k).any()]
    nc_path = out_dir / OUTPUT_NC
    write_netcdf(nc_path, used, ghi3, daily, sources_used, results)
    mapping = allmap.sort_values(["wmo_id", "source"])[
        ["wmo_id", "source", "source_id", "source_name", "method", "distance_km", "height_diff_m",
         "used", "valid_intervals"]].copy()
    mapping["distance_km"] = mapping["distance_km"].round(3)
    mapping["height_diff_m"] = mapping["height_diff_m"].round(1)
    mapping_path = out_dir / OUTPUT_MAP
    mapping.to_csv(mapping_path, index=False, encoding="utf-8")
    say(f"\nwritten: {nc_path}\nwritten: {mapping_path}")

    # ----------------------------------------------------------- comparison
    say("\n== Interval convention check (mean |open - ECMWF| of the 3-hourly means, W m-2)")
    say(f"{'source':<14}{'end-stamp':>10}{'start-stamp':>12}{'n(end)':>8}  used / documented")
    for r in conv_rows:
        say(f"{r['label']:<14}{r['mad_end']:>10.2f}{r['mad_start']:>12.2f}{r['n_end']:>8d}  "
            f"{r['used']}-stamp / {r['stamp_doc']}")
        if r["used"] == "end" and r["mad_start"] < r["mad_end"]:
            say(f"  WARNING: {r['label']}: the other (start-stamp) convention agrees better with ECMWF")

    cmp = used[["wmo_id", "source", "source_id", "source_name"]].copy()
    ecm_daily = stations.set_index("stnid")["ecmwf_daily"]
    cmp["open"] = daily
    cmp["ecmwf"] = ecm_daily.loc[cmp["wmo_id"]].values
    cmp["diff"] = cmp["open"] - cmp["ecmwf"]
    cmp["rel_diff"] = cmp["diff"] / cmp["ecmwf"]
    cmp = cmp.set_index("wmo_id")
    n_total = len(stations)
    rows = []
    for key in sources_used + ["ALL"]:
        sub = cmp if key == "ALL" else cmp[cmp["source"] == key]
        s = diff_stats(sub)
        s.update(name="all" if key == "ALL" else results[key].label, matched=len(sub))
        rows.append(s)
    say(f"\n== Daily-mean GHI, open data minus ECMWF (W m-2); matched stations: "
        f"{len(used)} of {n_total} ({100 * len(used) / n_total:.0f}%)")
    say(format_stats_table(rows))
    say("(matched = station found and at least one valid 3 h interval; "
        "complete = all 8 intervals present, used in the statistics)")
    mean_ecm = cmp.loc[cmp["open"].notna(), "ecmwf"].mean()
    say(f"mean ECMWF daily mean over the compared stations: {mean_ecm:.1f} W m-2")

    bad = cmp[cmp["rel_diff"].abs() > RELATIVE_LIMIT].sort_values("rel_diff", key=np.abs, ascending=False)
    say(f"\n== Stations with |difference| > {RELATIVE_LIMIT:.0%} of the ECMWF daily mean: {len(bad)} "
        f"of {int(cmp['open'].notna().sum())}")
    for wmo, r in bad.head(LIST_CAP).iterrows():
        say(f"  {wmo}  {r['source']:<12}{str(r['source_name'])[:24]:<25} open {r['open']:8.2f}  "
            f"ECMWF {r['ecmwf']:8.2f}  diff {r['diff']:+8.2f} ({100 * r['rel_diff']:+.1f}%)")
    if len(bad) > LIST_CAP:
        say(f"  ... and {len(bad) - LIST_CAP} more (list capped at {LIST_CAP})")
    incomplete = cmp[cmp["open"].isna()]
    if len(incomplete):
        say(f"\n{len(incomplete)} matched stations have missing 3 h intervals (daily mean missing): "
            + ", ".join(incomplete.index[:40]) + (" ..." if len(incomplete) > 40 else ""))

    far = allmap[(allmap["used"]) & ((allmap["distance_km"] > MATCH_MAX_KM)
                                      | (allmap["height_diff_m"].abs() > MATCH_MAX_DZ_M))]
    if len(far):
        say(f"\nofficial WMO matches beyond {MATCH_MAX_KM:g} km / {MATCH_MAX_DZ_M:g} m of the ECMWF "
            f"coordinates (kept, id is authoritative): {len(far)}")
        for r in far.itertuples():
            say(f"  {r.wmo_id} {r.source} {r.source_id}: {r.distance_km:.1f} km, dz {r.height_diff_m:+.0f} m")

    cmp.reset_index().to_csv(cache / "comparison_stations_20240330.csv", index=False)
    (cache / "comparison_report_20240330.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
