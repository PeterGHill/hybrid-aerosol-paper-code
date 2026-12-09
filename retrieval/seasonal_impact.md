# Seasonal forecast impact, HYBRID minus CLIM at 925 hPa (Figs 13 and 14)

`preprocess/seasonal_impact.py` turns locally cached forecast and analysis files into the two
small NetCDF files that the figure scripts read. This note records how those cached files
were made. Everything below needs ECMWF systems (MARS, IVER) and is **not** rerun by the
preprocessing script, which only reads the caches. Original code: `$HOME/python`
(the authors' original plotting code, read-only, unchanged); line numbers refer to the files as of
7 December 2026. `$HOME` and `$PERM` are the ECMWF environment variables of the personal home and
permanent file systems.

## Experiments

| Season | Period | CLIM | HYBRID |
|---|---|---|---|
| DJF 2024/25 | 2024-12-01 to 2025-02-28 | `j3ch` | `jdd2` |
| JJA 2024 | 2024-06-01 to 2024-08-31 | `j2l5` | `jdcy` |

Source: `make_all_plots_for_paper.py:48-65` (experiment dictionaries) and the call at
`make_all_plots_for_paper.py:507` (`clim_plots()`):

```python
wam_plots.plot_wam_combined_two_model_two_season_maps(
    '2024-12-01', '2025-02-28', '2024-06-01', '2024-08-31',
    'j3ch', 'jdd2', 'j2l5', 'jdcy', diff_level_hpa=925.0)
```

One call writes both figures: Fig 14 (`..._lev925hPa.png`, five rows of mean differences,
`wam_plots.py:281-408`) and Fig 13 (`..._rms_4x2_lev925hPa.png`, RMSE differences,
`wam_plots.py:604-677`). All differences are HYBRID minus CLIM. (The Fig 14 caption in the
manuscript says CLIM minus HYBRID; the code and the text compute HYBRID minus CLIM.)

## Cached inputs

### 1. IVER forecast and analysis files (pressure-level fields, 2.5 degree grid)

* Location: `$PERM/iver/grib/` (`GRIB_DIR`, `make_iver_plot.py:27`).
* Forecasts: `<expver>_fc.nc` for `j3ch`, `jdd2`, `j2l5`, `jdcy` (about 1.6 GB each). Variables
  `r z t u v` on 15 pressure levels (1 ... 1000 hPa), 73 x 144 grid (2.5 degrees, latitude
  90 to -90), `julian_day` (forecast start dates, 00 UTC; one per day), `step` = 12, 24, 48, 72,
  ..., 240 h. MARS metadata in the variable attributes: `class=rd stream=oper type=fc`,
  `iver_file_version=2`. The `julian_day` coordinate is an astronomical Julian day,
  decoded by `make_iver_plot.py:66-71` (unix epoch = JD 2440587.5).
* Analyses: `0001_49R1_Tco399_hybrid_aerosol_impact_DJF24_an.nc` and `..._JJA24_an.nc`
  (about 290 MB each, hard-coded at `wam_plots.py:418-419`): the ECMWF operational analysis
  (`class=od stream=oper type=an`, expver 0001) at 00 and 12 UTC for the two seasons, same
  grid and levels, `step=0`. The files of the later IVER tags
  `..._DJF2024_hybrid_aer_with_wet_dep_fix_an.nc` and `..._JJA2024_..._an.nc` contain
  identical t, u, v at 925 hPa (checked by array comparison), so the analysis is the same.
* How they were made: the files are written by the ECMWF IVER verification tool (`module load
  iver`; IDL; documentation https://confluence.ecmwf.int/display/IVER), which retrieves
  forecasts and analyses from MARS and writes them in NetCDF on a 2.5 degree grid. The user's
  template for running it is `$HOME/iver/iver.sh` (call
  `iver, [<expvers>], '<tag>', start_time=julday(...), end_time=julday(...), exp_names=[...]`,
  optional `grib_settings` such as `basetime:[00]` and `steps`). The exact IVER call for these runs
  was not saved as a script. The matching verification and spin-up statistics files in
  `$PERM/iver/stats/` are
  `verify_{j3ch,jdd2}_0001_49R1_Tco399_DJF2024_hybrid_aer_with_wet_dep_fix.nc` and
  `verify_{j2l5,jdcy}_0001_49R1_Tco399_JJA2024_hybrid_aer_with_wet_dep_fix.nc`, i.e. the IVER
  tags `49R1_Tco399_DJF2024_hybrid_aer_with_wet_dep_fix` and
  `49R1_Tco399_JJA2024_hybrid_aer_with_wet_dep_fix` (the two analysis tags above come from earlier
  IVER runs with the CLIM experiments; the CLIM `_fc.nc` files are shared between tags).
  `make_all_plots_for_paper.py:506` reminds: "Need to run IVER before running wam_plots code!".

### 2. Daily radiation caches (first-day clear-sky heating, 1 degree grid)

* Location: `$PERM/IFS_out/TOA_radiation/rd-<expver>/<YYYY-MM-DD>_rd-<expver>_<name>.nc`
  (default `toa_output_dir`, `wam_plots.py:157`), one file per initial date and variable
  (90 days DJF, 92 days JJA).
* Made by `eval_model_aer_rad_clim.extract_toa_radiation_from_mars` (`eval_model_aer_rad_clim.py:1422`),
  which calls `get_mars_data.main` once per variable and date
  (`eval_model_aer_rad_clim.py:166-191`; MARS request written by `get_mars_data.py:42-55`):

  ```
  retrieve, stream=oper, expver=<expver>, class=rd, type=fc, param=<param>, levtype=sfc,
            date=<date>, time=00:00:00, step=0/24/48/.../240, grid=0.25/0.25, target=...
  ```

  with `param` 208.128 (`tsrc`, top net SW clear sky), 209.128 (`ttrc`, top net LW clear sky),
  210.128 (`ssrc`, surface net SW clear sky), 211.128 (`strc`, surface net LW clear sky),
  212.128 (`tisr`, TOA incident SW), and further radiation parameters not used here
  (`diag_ids.py` `snames` / parameter table). Each downloaded file is then interpolated
  linearly to the CERES grid (latitude -89.5 ... 89.5, longitude 0.5 ... 359.5; 1 degree) and
  overwritten (`_regrid_to_ceres_grid`, `eval_model_aer_rad_clim.py:194-222`,
  called with `regrid_to_ceres=True`, default of `extract_toa_radiation_from_mars`). The values are
  accumulations in J m-2 at the daily steps; the `step` coordinate holds the valid dates.
* Example call (the `__main__` block, `eval_model_aer_rad_clim.py:2634-2646`; other expvers and dates
  are filled in the same way):

  ```python
  extract_toa_radiation_from_mars(model_name='jdd2', start_date='2024-12-01', end_date='2025-02-28',
                                  last_step=240, output_dir='$PERM/IFS_out/TOA_radiation/',
                                  clas='rd', grid='0.25/0.25', levtype='sfc', expertype='fc', init_time=0)
  ```

## What the original code computes (and `seasonal_impact.py` reproduces)

* **Fig 14 row 1**: `read_toa_radiation_from_mars(..., lead_time=0)` (`eval_model_aer_rad_clim.py:1711`)
  takes, for each date, the difference of accumulations at steps 1 and 0 divided by 86400 s
  (`:2137-2156`), i.e. the mean flux over the first 24 h. Then (`:2331-2352` and
  `wam_plots.py:104-106`): `SW = -(-tsrc + tisr) - ssrc`, `LW = -(-ttrc) - strc`, net = SW + LW,
  meaned over the dates (all experiments have all files, so no NaN dates). The `tisr` term is
  identical in both experiments and cancels in HYBRID minus CLIM. 1 degree grid.
* **Fig 14 rows 2-5** (`wam_plots.py:196-218`, readers `:712-737`, `:796-814`): season mean (float32) of
  the T+24 h fields, `step=24`, nearest level; thickness = (z700 - z1000) / 9.81, z925 / 9.81,
  v925, u925. Time selection `ds.sel(julian_day=slice(start, end))`. 2.5 degree grid.
* **Fig 13** (`wam_plots.py:414-601`, readers `:740-793`): forecasts initialised on each date of the
  season at 00 UTC, T+48 h and T+96 h fields at 925 hPa, verified against the analysis of the valid date
  (`julian_day` + lead; the analysis file is sliced with the same start and end dates, so the last
  2 or 4 initial dates have no analysis and are dropped). Per grid point
  `RMSE = sqrt(mean_t (f - a)^2)`; vector wind `sqrt(mean_t ((du)^2 + (dv)^2))`;
  plotted `100 (RMSE_HYBRID - RMSE_CLIM) / RMSE_CLIM` in percent with a fixed range of +-15 %.
* The code names variables `*850*` and the docstring says 850 hPa, but all fields use
  `diff_level_hpa` = 925 hPa as passed at `make_all_plots_for_paper.py:507`.
* Not plotted (and not stored): AOD550 maps, which the original function reads but only checks
  for finite values (`wam_plots.py:83-145`).

## Rerunning the preprocessing

```
module load python3/3.13.13-01
python preprocess/seasonal_impact.py --data-dir <data folder> \
    [--iver-dir $PERM/iver/grib] [--analysis-dir <same as --iver-dir>] \
    [--toa-dir $PERM/IFS_out/TOA_radiation]
```

Takes about 11 minutes (almost all NFS reads of the 1.6 GB forecast files). Output:
`<data folder>/fig13/fig13_rmse_difference_925hPa.nc` and
`<data folder>/fig14/fig14_mean_difference_925hPa.nc` (total about 2 MB).

## Licence note

Fields derived from the ECMWF operational analysis (RMSE against the analysis) and from the
experiment forecasts are archived under CC-BY-4.0 (plan T1 gate: operational analysis and derived
fields allowed).
