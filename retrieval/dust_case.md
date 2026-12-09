# Dust case of 30 March 2024 (Figs 1-4): how the cached inputs were made

`preprocess/dust_case.py` reads five kinds of local input (Fig 4: see its own section below) and
writes the figure data. They cannot
be rebuilt without ECMWF systems (MARS, the ver0d module, the CAMS ver0d data area); this note
records how they were made. References are to the original, unpublished scripts in
`$HOME/python` (the authors' original plotting code) as of 7 December 2026: `D` = `make_all_plots_for_paper.py`,
`I` = `InitialIFSAerosolAnalysis.py`, `A` = `AerosolAeronetComparison.py`, and `diag_ids.py`.
`$HOME` and `$PERM` are the ECMWF environment variables of the personal home and permanent file
systems.

## Experiments

Five IFS experiments (class `rd`, stream `oper`, forecasts started at 00 UTC, 10 days),
`dust_exp_dict`, `D:26-36`:

| Name in paper | expver | Note |
|---|---|---|
| COMPO | j1ll | prognostic aerosol, AOD assimilation |
| COMPO-CYC | j1tv | as COMPO, AOD not assimilated (cycling) |
| HYBRID | jdbm | hybrid aerosol, with the wet-deposition fix (the old `j32g` is commented out, `D:30`) |
| HYBRID-CYC | jdct | as HYBRID, AOD not assimilated |
| CLIM | j20g | climatological aerosol |

jdbm and jdct exist only for initial dates 26-30 March (all that Figs 1-3 need); j1ll, j1tv and
j20g for 25 March - 4 April.

## Fig 1: AOD maps (`I:401`, called from `D:484`)

* Call: `InitialIFSAerosolAnalysis.compare_modis_aerosol(exp_dict={CLIM, HYBRID, HYBRID-CYC,
  COMPO, COMPO-CYC}, NPP=True, step=4)`; default `initial_date='30 Mar 2024'` and region
  20W-40E, 0-60N (`I:401`). `step=4` is index 4 of the 3-hourly steps 0, 3, ... = 12 h = 12 UTC.
* Input files: `$PERM/IFS_out/InitialAerosolCaseStudies/rd-<expver>/2024-03-30_rd-<expver>_aod550.nc`
  (`I:14`, `I:440`; 168 MB each, 81 steps, 0.25 degree global grid, 16-bit packed values).
  Made by `get_dust_data` (`D:76`, `D:86-87`) which calls `_download_mars_file` (`D:390`).
  The MARS request is written by `_write_mars_request` (`D:458-477`):

  ```
  retrieve, stream=oper, expver=<expver>, class=rd, type=fc, param=207.210, levtype=sfc,
      date=20240330, time=00:00:00, step=0/3/6/.../240, grid=0.25/0.25, target="<file>.grib"
  ```

  (`param=207.210` is total AOD at 550 nm, `diag_ids.py:148`). It is run with
  `MARS_READANY_BUFFER_SIZE=83886080 mars <request>` (`D:420`) and converted with
  `grib_to_netcdf -T -o <file>.nc <file>.grib` (`D:431`). Variable name `aod550`
  (`diag_ids.py:375`).
* VIIRS image: `~/IMAGES/MODIS_TrueColorReflectance/NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png`
  (`I:420`), 682 x 682 pixels, RGBA. Downloaded by hand as a snapshot from NASA Worldview
  (https://worldview.earthdata.nasa.gov): true-colour corrected reflectance from VIIRS on Suomi NPP.
  There is no download script and the exact Worldview layer settings were not recorded. The paper
  caption says it is a composite of images taken around 11.01 and 12.43 UTC.
  `preprocess/dust_case.py` copies the file unchanged.
* Preprocess: cut to 20W-40E, 0-60N, step 12 h, stored as float32 (the decoded 16-bit values, so
  nothing is lost).

## Figs 2 and 3: AOD at AERONET sites (`A:524`, `A:278`, called from `D:485`, `D:486`)

Calls (`D:485-486`), sites Burjassot, Rome_Tor_Vergata, Poprad-Ganovce, Leipzig:

* Fig 2: `dust_plot_for_paper(model_varname=['aod440'], start_times=[2024-03-28], end_times=[2024-04-07])`
  (`A:524`); forecasts started 28 March 00 UTC, AERONET 28 March - 6 April.
* Fig 3: `compare_model_obs_aod_leadtime(obs_date=2024-03-30, ...)` (`A:278`); AERONET of 30 March,
  forecasts started on 30, 29, 28, 27 and 26 March.

Both use `compare_model_obs_aod` (`A:28`) with `obs_level=2` and the readers
`read_aeronet_data_ver0d` (`A:105`) and `read_model_site_date_ver0d` (`A:132`).

### Model values at the sites (ver0d)

* Files: `$PERM/ver0D/data/mode_aod/model_data/<expver>/<expver>_<YYYYMMDD>_00.nc`
  (`A:20`, `D:68`): one file per experiment and initial date, 1426 AERONET sites x 80 steps
  (3-240 h), variable `aod440` (MARS 221.210 = total AOD at 440 nm, `diag_ids.py:144`),
  about 9 MB each.
* Made by `get_dust_aeronet_data` (`D:146`), which runs `_run_ver0d_model_data` (`D:342`):

  ```
  module load ver0d
  v0d_get_model_data aod <expver> <YYYYMMDD>[-<YYYYMMDD>]
  ```

  for the initial dates 26-30 March (all five experiments). `v0d_get_model_data` reads
  `$HOME/ver0D/mode_aod/retrieval_settings/<expver>.txt`, copied from the template `j4il.txt`
  (`D:262-268`, `D:71`). The settings files of j1ll, j1tv, jdbm, jdct and j20g are identical
  (md5 checked):

  ```
  start_hours=0
  steps={3/to/240/by/3}
  params={210207,210208,210209,210210,210211,210212,210213,210214,210215,210216,
          210220,210221,210222,210223,210224,210225,210226,210227,210228,210229,levtype=sfc}
  ```

  That is a MARS retrieval (class `rd`, stream `oper`, type `fc`, 00 UTC; attributes `mars_class`,
  `mars_stream` of the files) interpolated by ver0d (`file_creation_exec` = `fieldman_interp2sites`)
  from the reduced Gaussian N256 retrieval grid (attribute `retrieval_grid_name`) to the AERONET
  site positions.

### AERONET

* Files: `/ec/vol/cams/ver0d/data/mode_aod/aeronet_from_web/L2.0/V3/latest/<YYYYMM>/Aeronet_AOT_L2.0_Table_<YYYYMMDD>.nc`
  (`A:21-22`, `A:113`), one per day: AERONET Version 3, Level 2.0 direct-sun AOD, variable
  `AOT-440nm` (`A:23`), `time` in hours since 00 UTC of the day, `site_id`, `latitude`, `longitude`.
  These are in the shared CAMS ver0d data area. The files for 28 March - 6 April 2024 have
  `file_creation_time` 2026-12-01 00:57; they were made from AERONET web downloads with the ver0d tooling. From the ver0d installation (`/usr/local/apps/ver0d/12.20.0/mode_aod/`):
  `obsource_info/aeronet_2.0.txt` names this file template, and the IDL utility
  `utils_idl/process_web_aeronet_files.pro` converts the "all sites and times" tar files
  downloaded by hand from the AERONET website into these daily tables. The download dates are
  recorded in the `downloaded_<date>` folders under `.../aeronet_from_web/L2.0/V3/`; which
  download `latest` pointed to was not checked. This tooling is not part of the paper scripts.
* The original code takes, for each day with `start <= day < end`, the non-NaN values of the site
  (`A:109-129`); the site position is that of the last day with data. `preprocess/dust_case.py`
  repeats this selection (Fig 2: 28 March - 6 April; Fig 3: 30 March).
* Acknowledgement and citation (also stored in the NetCDF attributes): thank the AERONET
  principal investigators and their staff for establishing and maintaining the sites; cite
  Giles et al. (2019), doi:10.5194/amt-12-169-2019.

## Fig 4: GHI error map at SYNOP stations (`hybrid_aer_case_study.py:368`, called from `D:488`)

Call (`D:488`): `hybrid_aer_case_study.compare_all_synop_sites(start_date="20240330",
exp_names=["j20g","jdbm"], exp_class=["rd","rd"], exp_labels=['CLIM','HYBRID'], lon_min=-15,
lon_max=30, lat_min=30, lat_max=60, fcfreq=3, parameter_list=['ssrd'], maxfctime=240)`.
CLIM = j20g, HYBRID = jdbm (the old `j32g` is not used). The function writes 100+ PNGs;
the paper uses `ssrd_day000_error_map.png` only (`hybrid_aer_case_study.py:408-412`).

### Model and observation cache (pickles)

* Files: `$HOME/hybrid_aer_case_study_data/20240330_rd-<expver>_0to240by3_ssrd.pkl`
  (`hybrid_aer_case_study.py:33`), one per experiment, a pickled pair of pandas DataFrames
  `(forecast, observations)`, 786 SYNOP stations x (stnid, latitude, longitude, elevation,
  `value_1` ... `value_80`). `value_k` is the mean over the 3 h ending at step 3k h. Unpickling
  needs the ECMWF `vtb` package to be importable (it is with `module load python3` on the ECMWF
  systems).
* Made by `read_model_vs_synop_vtb` (`:29-98`) the first time it is called: Metview
  `mv.retrieve(class=rd, stream=oper, expver=<expver>, type=fc, levtype=sfc, param=ssrd,
  date=20240330, step=3/6/.../240, time=0)` (`:49`), sampled at the SYNOP positions by subtracting
  a zero-valued geopoints set from the vtb STVL observation positions (`:50-55`; Metview fieldset
  minus geopoints, interpolation method not recorded), then de-accumulated and divided by 3 x 3600 s
  (`:58`, J m-2 to W m-2). The observations are the STVL `ssrd` hourly values summed to 3-hourly
  means (`:63`, missing values set to 0 where the forecast is below 1 W m-2, `:64`); a day with any
  missing 3-hourly mean is set to NaN as a whole (`:66-72`).
  Stations with observations that are zero all period are removed (`:81`).
* **The observation half of the pickle is ECMWF SYNOP data and is not published.**
  `preprocess/dust_case.py` writes only the forecast half.

### What the figure does (`synop_map_comparison_plots`, `map_plot_obs_model_err`)

1. `compare_all_synop_sites` (`:380-392`) drops stations with no observation at all and stations
   whose mean observation is below 0.2 times the mean forecast of both experiments (over the whole
   10-day series; in the paper this removes the 22 Italian stations and Norwegian 01419).
2. Daily mean = mean of the eight 3-hourly means of forecast day 0 (steps 3-24 h) (`:408-410`).
3. `map_plot_obs_model_err` (`:501-521`) keeps stations with a CLIM value inside the open box
   30-60N, 15W-30E and draws four 7 x 7.5 in panels: (a) observations (viridis, automatic limits);
   (b) CLIM minus observations and (c) HYBRID minus observations (coolwarm, limits plus/minus
   the larger of the two 95th percentiles of the absolute errors); (d) |HYBRID error| minus
   |CLIM error| (coolwarm, symmetric limits from the largest absolute value; negative = blue =
   HYBRID error smaller). There is no separate marker for "HYBRID better": it is panel (d).
4. The text size of the paper PNG is matplotlib `font.size` 11 (not set in these modules, probably
   by the session that made it); `figures/fig04_synop_ghi_error_map.py` sets it explicitly.
   `fig.suptitle('')` (the original passes an empty title) is kept because it changes the
   `tight_layout` spacing.

Check made on 7 December 2026: drawing the original data (pickle forecasts and ECMWF observations,
602 stations) with the functions of `figures/fig04_synop_ghi_error_map.py` gives text, markers
and colour bars identical to `ssrd_day000_error_map.png`; only the coast and border lines are
shifted by up to one pixel (normalised pixel difference 0.052, all in the line work). So the
paper PNG is the current driver call with jdbm, and the open-data figure uses the original
code path.

### Open observations

The paper observations (ECMWF SYNOP) are not published (ECMWF has not yet allowed it). The
archived Fig 4 uses the open observations of `preprocess/synop_radiation.py` instead (387 stations;
`retrieval/synop_radiation.md`), joined to the model values on the station id. Differences from
the paper figure:

* Stations: 387 of the 596 stations drawn in the paper figure (602 selected, 6 of them without a
  complete observation day and therefore not visible). Missing: UK (block 03) 64, Romania (block
  15) 132, Slovenia and Croatia (block 14) 12, Latvia (26) 1. The "618 stations" of the plan are the
  596 drawn stations plus the 22 stations removed by the low-observation filter.
* The colour limits follow from the stations that remain.
* The open daily means differ from the ECMWF ones by at most 1.57 W m-2.

### Reference numbers (`tests/expected/fig04.json`)

Computed with the original formulas on the pickle forecasts (script not kept in the repository; the
formulas are in the list above) for three station sets, in W m-2:

| Set | stations drawn | mean error CLIM / HYBRID | mean abs error CLIM / HYBRID | HYBRID error smaller / larger |
|---|---|---|---|---|
| Paper figure: 596 stations, ECMWF observations | 596 | 20.84 / 13.90 | 33.89 / 30.40 | 336 / 260 |
| Same 387 stations, ECMWF observations | 387 | 29.08 / 24.83 | 43.61 / 37.61 | 247 / 140 |
| **Open version**: 387 stations, open observations | 387 | 29.06 / 24.82 | 43.59 / 37.59 | 246 / 141 |

The expected file holds the last row (tolerances 0.1-1 %, derived from the observation differences,
counts +-1-2 stations). The open observations change the 387-station result by less than 0.03 W m-2
in the means and move one station between "smaller" and "larger"; leaving out the 209 stations
(UK, Romania, Slovenia/Croatia) changes the means by about 8 W m-2, because the missing
stations have a smaller error than the ones that remain.

## Reproducing the data

```
module load python3/3.13.13-01
python3 preprocess/dust_case.py --data-dir $PERM/hybrid-aerosol-paper-data
python3 preprocess/dust_case.py --figures fig04 --data-dir DIR     # Fig 4 model values only
```

`--aod-dir`, `--ver0d-model-dir`, `--aeronet-dir`, `--synop-pkl-dir` and `--viirs-image` change the
input locations (defaults as above; see `python3 preprocess/dust_case.py --help`). The Fig 4
observations come from `preprocess/synop_radiation.py`.

## Checks made when the data were built (7 December 2026)

* The original functions, run on these inputs with their output redirected to a temporary folder,
  give Fig 2 and Fig 3 PNGs that are pixel-identical to the paper PNGs (`dust_plot_for_paper1.png`,
  `dust_plot_for_paper3.png`). So the AERONET tables created on 1 December 2026 hold the same
  values as those behind the paper figures.
* Running the original `compare_modis_aerosol` for Fig 1 with all five experiments is killed by the
  memory watcher of the login node, so the Fig 1 reference numbers in `tests/expected/fig01.json`
  were taken with the original reader function (`read_ifs_data_xarray`) on one file at a time.
