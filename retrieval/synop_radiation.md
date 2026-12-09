# Open surface radiation observations for Fig. 4 (SYNOP stations, 30 March 2024)

The paper used ECMWF-internal SYNOP observations of global horizontal irradiance (GHI).
`preprocess/synop_radiation.py` rebuilds the same quantity from national open-data
services (no account, no credentials) so that it can be published under CC-BY-4.0.

Result (run of 2026-12-02): **387 of the 618 stations** (63 %) are covered, all with eight
complete 3-hourly means. Compared with the ECMWF daily means the mean difference is
+0.02 W m-2, the mean absolute difference 0.05 W m-2 and the maximum absolute difference
1.57 W m-2 (station 07586); no station differs by more than 5 %. The remaining 231 stations
(UK and Ireland 64, Romania/Bulgaria and neighbours 132, Italy 21, block 14: 12, Norway 1,
Latvia 1) have no open source in this set.

## What is produced

| File (in `<data-dir>/fig04/`) | Content |
|---|---|
| `open_synop_radiation_20240330.nc` | NetCDF4/CF-1.8: `ghi_3h_mean(station, time=8)`, `ghi_daily_mean(station)`, `wmo_id`, `lat`, `lon`, `elevation`, `source`, `source_station_id`, `match_method`, `time_bnds`; `time` = end of the 3 h interval (UTC; 24 UTC = 00 UTC of 31 March); GHI in W m-2; licence and attribution per source in the global attributes `licence_<key>`, `attribution_<key>`, `url_<key>`, `interval_convention_<key>`, `conversion_<key>` |
| `open_synop_station_mapping.csv` | WMO id, source, source station id, source name, match method, distance (km) and height difference (m) to the ECMWF station coordinates, `used`, number of valid 3 h intervals |

Station position and height in the NetCDF are those of the data provider. The ECMWF
values are *not* part of the NetCDF.
Side products in the cache folder (not for publication, they contain the ECMWF values):
`comparison_report_20240330.txt`, `comparison_stations_20240330.csv`.

## Sources

| Key | Provider | Data used | Licence | Required attribution |
|---|---|---|---|---|
| `meteoswiss` | MeteoSwiss, SwissMetNet (127 stations with WMO id, plus 1 matched by position) | `https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/<abbr>/ogd-smn_<abbr>_h_historical_2020-2029.csv`, parameter `gre000h0`; metadata `ogd-smn_meta_stations.csv` | CC BY 4.0 (terms of use https://opendatadocs.meteoswiss.ch/general/terms-of-use) | "Source: MeteoSwiss" |
| `dmi` | Danish Meteorological Institute (24) | `https://opendataapi.dmi.dk/v2/metObs/collections/observation/items?stationId=<WMO>&parameterId=radia_glob_past1h&datetime=...`, station list `.../collections/station/items` | CC BY 4.0 | "Contains data from the Danish Meteorological Institute (DMI) Open Data" (https://opendatadocs.dmi.dk/) |
| `knmi` | KNMI Data Platform (32) | dataset `hourly-in-situ-meteorological-observations-validated` v1.0 (one file per hour), variable `Q` | CC BY 4.0 | "Source: KNMI" (https://dataplatform.knmi.nl/) |
| `dwd` | Deutscher Wetterdienst, Climate Data Center (108) | `https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/solar/historical/10minutenwerte_SOLAR_<id>_20200101_*_hist.zip`, field `GS_10`; station positions from `.../solar/meta_data/Meta_Daten_zehn_min_sd_<id>.zip` | CC BY 4.0 according to the DWD legal notice (https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise.html); GeoNutzV | "Datenbasis: Deutscher Wetterdienst, Einzelwerte gemittelt" (modified data; unmodified: "Quelle: Deutscher Wetterdienst") |
| `meteofrance` | Météo-France (95) | `https://meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE/HOR/H_<dep>_previous-2020-2024.csv.gz` for all metropolitan departments (Corsica = `20`), field `GLO`; dataset https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-horaires/ | Licence Ouverte / Open Licence 2.0 (Etalab; data.gouv.fr licence id `lov2`), compatible with CC BY 4.0 | "Source: Météo-France" (reuse requires naming the producer and the date of the last update) |
| `midas` | Met Office MIDAS Open (UK) | `https://data.ceda.ac.uk/badc/ukmo-midas-open/data/uk-radiation-obs/` | OGL v3.0 | **skipped**: every data file redirects to the CEDA login page, no account is used |

KNMI Open Data API key: the API needs a key. KNMI publishes an *anonymous* key for public
use on https://developer.dataplatform.knmi.nl/open-data-api. The script reads it from that
page at run time and keeps it in memory only (never written to disk, cache or log). The key
is shared by all anonymous users (50 requests/min, 3000/h shared); during the work it was
often rate limited (HTTP 429), the script then waits and retries, and stops after 15 minutes
of uninterrupted waiting (source skipped with a message). Therefore the hourly validated
dataset (27 API calls) is used instead of the 10-minute dataset (about 150 calls).

Not used: ECMWF-internal data; Ogimet (terms unclear); Met Éireann, SMHI, Norwegian
and Italian services (not implemented).

## Conversions

* Target: mean GHI over the 3 h ending at 03, 06, ..., 24 UTC, in W m-2. Daily mean = mean of
  the eight 3-hourly means.
* Hourly energy in J cm-2: W m-2 = J cm-2 x 10000 / 3600 (Météo-France `GLO`, KNMI `Q`).
* 10-minute energy in J cm-2: W m-2 = J cm-2 x 10000 / 600 (DWD `GS_10`; -999 = missing).
* MeteoSwiss `gre000h0` and DMI `radia_glob_past1h` are already W m-2 means.
* A 3 h mean is computed only if every hourly (3) or 10-minute (18) value in it exists; otherwise
  it is set to missing (NaN), nothing is filled. The daily mean is NaN if any 3 h mean is missing.
  (In this run no interval was missing.)

## Interval (time-stamp) conventions

The script computes the 3-hourly means for both conventions (stamp = end or start of the
averaging step) and compares them with the ECMWF values; the table shows the mean
absolute difference of the 3-hourly values in W m-2. The documented convention is used
(`--convention auto` would take the better one).

| Source | stamp = end | stamp = start | used | remark |
|---|---|---|---|---|
| MeteoSwiss | 0.00 | 31.64 | end | as documented (ReferenceTS 16:00 = 15:10-16:00) |
| DMI | 0.04 | 28.82 | end | `observed` = end of the past hour |
| KNMI | 0.23 | 16.52 | end | the file's `time` variable is the end of the hour; the HH in the file name is the start hour |
| DWD | 5.88 | 0.06 | **start** | the DWD description says "sum during the previous 10 minutes", but the 2020-2025 historical files behave as start stamps (agreement with the ECMWF values and the first/last non-zero values at sunrise/sunset). The deviation from the documentation was found with the ECMWF comparison, so this choice is partly data-driven |
| Météo-France | 0.21 | 38.02 | end | UTC hour, stamp = end of the hour |

DWD hourly solar files are not used: they are sums over true solar-time hours (stamps
like 00:12 UTC), not UTC hours.

## Station matching

* Official WMO mapping: MeteoSwiss (WIGOS id `0-20000-0-<WMO>` in the station metadata),
  DMI (`stationId` = WMO id), KNMI (WIGOS id in the files). Distances to the ECMWF coordinates are
  at most 1.5 km (KNMI) and 0.7 km (others); the maximum height difference is 49 m
  (MeteoSwiss).
* DWD and Météo-France give no WMO id: each ECMWF station is matched to the nearest source
  station with global-radiation data within 2 km horizontally and 50 m in height, one source
  station per ECMWF station (nearest first). Maximum distances 0.63 km (DWD) and 0.76 km
  (Météo-France), maximum height differences 19 m and 26 m. The ECMWF coordinates are
  given with two decimals (about 1 km).
* The one ECMWF station without a WMO id (`_75605cf`, 46.34N 8.98E) is matched by
  position to MeteoSwiss Biasca (0.46 km).
* If a station is found in several sources, the order MeteoSwiss, DMI, KNMI, DWD,
  Météo-France decides (did not occur).

## Comparison with the ECMWF values (daily mean, W m-2, open minus ECMWF)

| Source | matched | complete | mean diff | mean abs diff | max abs diff (station) |
|---|---|---|---|---|---|
| MeteoSwiss | 128 | 128 | -0.00 | 0.00 | 0.25 (06616) |
| DMI | 24 | 24 | -0.00 | 0.02 | 0.08 (06041) |
| KNMI | 32 | 32 | 0.02 | 0.11 | 0.23 (06273) |
| DWD | 108 | 108 | 0.05 | 0.05 | 0.11 (10474) |
| Météo-France | 95 | 95 | 0.01 | 0.12 | 1.57 (07586) |
| all | 387 of 618 | 387 | 0.02 | 0.05 | 1.57 (07586) |

Stations with |difference| > 5 % of the ECMWF daily mean: 0 of 387. The values agree to
rounding, i.e. the ECMWF observations of these countries are the same national
measurements. The small KNMI difference comes from the hourly (J cm-2, rounded) instead of the
10-minute data.

## How to rerun

```bash
module load python3                      # numpy, pandas, xarray, netCDF4, requests
export HYBAER_DATA_DIR=/path/to/hybaer_data   # or --data-dir
python preprocess/synop_radiation.py --stations fig4-synop-stations.csv \
    --cache-dir /path/to/cache/synop_open
```

* `--stations` is the ECMWF CSV (`stnid, lat, lon, elev, obs_3h ... obs_24h`); it is needed for
  the station list and the comparison only. Raw downloads go to the cache folder
  (default `$HYBAER_CACHE_DIR`, else `~/.cache/hybaer/synop_open`); files already there are not
  downloaded again (second run: 0 downloads, about 2.5 min for reading the files).
* Download size on the first run: about 3.0 GB (Météo-France 2.4 GB for all 95 departments,
  MeteoSwiss 0.55 GB, DWD 0.1 GB, DMI/KNMI a few MB). `--max-download-gb` (default 5) stops the run before
  the limit is exceeded. Météo-France rows of the two days are extracted once to
  `meteofrance/extract_*.csv` in the cache; delete it to re-read the raw files.
* `--sources meteoswiss,dmi,knmi,dwd,meteofrance,midas` selects sources;
  `--convention auto` takes the stamp convention that agrees best with ECMWF.
* The DWD server was slow (about 20-40 s per file during the first run, about 50 minutes for DWD).
* Reruns on a later day: the Swiss `historical_2020-2029` files and the DWD/Météo-France
  files are updated by the providers; the cache is not refreshed automatically (delete the files).
