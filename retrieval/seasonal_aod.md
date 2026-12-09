# Seasonal mean AOD and AOD scores against AERONET (Figs 11 and 12)

`preprocess/seasonal_aod.py` turns locally cached files into the two small NetCDF files read by
`figures/fig11_seasonal_mean_aod.py` and `figures/fig12_aod_scores_vs_forecast_range.py`. This note
records how the cached files were made. Everything below needs ECMWF systems (MARS, the `ver0d`
module, the ECMWF copy of AERONET) and is **not** rerun by the preprocessing script, which only
reads the caches. Original code: `$HOME/python` (the authors' original plotting code, read-only, unchanged); line
numbers refer to the files as of 7 December 2026. `$HOME` and `$PERM` are the ECMWF environment
variables of the personal home and permanent file systems.

## Experiments

| Experiment | DJF 2024/25 (2024-12-01 to 2025-02-28, 90 start dates) | JJA 2024 (2024-06-01 to 2024-08-31, 92 start dates) |
|---|---|---|
| COMPO | `j31g` | `j25m` |
| COMPO-CYC | `j31h` | `j2l4` |
| HYBRID | `jdd2` | `jdcy` |
| HYBRID-CYC | `jdd3` | `jdd1` |
| CLIM | `j3ch` | `j2l5` |

Source: `make_all_plots_for_paper.py:48-65` (`jja24_exp_dict`, `djf24_exp_dict`; the `rd-` prefix is
the MARS class `rd`). Forecasts: one 10-day forecast per day, started at 00 UTC, class `rd`,
stream `oper`, type `fc`. The calls that make the figures are in `clim_plots()`
(`make_all_plots_for_paper.py:505-559`).

---

## Fig 11: season-mean 550 nm AOD maps

Original call (`make_all_plots_for_paper.py:540-559`):

```python
eval_model_aer_rad_clim.plot_two_season_model_aod_comparison(
    ['j3ch', 'jdd2', 'j31g'], ['j2l5', 'jdcy', 'j25m'],        # CLIM, HYBRID, COMPO per season
    '2024-12-01', '2025-02-28', '2024-06-01', '2024-08-31',
    model_labels={...}, season1_label='DJF 2024/25', season2_label='JJA 2024',
    savefig='$HOME/IMAGES/eval_model_aer_rad_clim/clim_hybrid_compo')
```

`plot_two_season_model_aod_comparison` is defined at `eval_model_aer_rad_clim.py:1025`. It writes
two PNGs; the paper uses `..._aod550_two_season_relative_to_first_model.png` (written at line 1407:
top row the CLIM map, then HYBRID minus CLIM and COMPO minus CLIM; the other file, line 1255, shows
the absolute maps and is not used). The original function reads the AOD through
`read_toa_radiation_from_mars(..., lead_time=0, read_aod550=True)` (`eval_model_aer_rad_clim.py:1711`)
and takes `aod.mean(dim='time', skipna=True)` over the start dates (`_read_model_aod_mean`, lines 1090-1110).

### Cached inputs

* Location: `$PERM/IFS_out/TOA_radiation/rd-<expver>/<YYYY-MM-DD>_rd-<expver>_aod550.nc`, one
  file per start date (default `output_dir`, `eval_model_aer_rad_clim.py:1032`). Variable `aod550`
  with dimensions `(time = 10, latitude = 180, longitude = 360)` (float64): the 10 values of `time`
  are the 10 forecast days, each the mean of the 3-hourly forecast steps of that day (day 0 is steps
  0, 3, ..., 21 h). The grid is 1 degree (latitude -89.5 ... 89.5, longitude 0.5 ... 359.5). About 5 MB per
  file; 90 files per DJF experiment and 92 per JJA experiment, all present. The files of CLIM and COMPO were
  written on 15-18 May 2026, those of the HYBRID experiments (`jdd2`, `jdcy`; with the wet-deposition
  fix) on 1 December 2026.
* Made by `eval_model_aer_rad_clim.extract_aod550_from_mars` (`eval_model_aer_rad_clim.py:1571`;
  the example call is in the `__main__` block, `:2649`; the exact calls for these experiments were not
  saved, they are the same call with `model_name`, `start_date` and `end_date` of the table above and the
  defaults `output_dir='$PERM/IFS_out/TOA_radiation/'`, `clas='rd'`, `grid='0.25/0.25'`,
  `levtype='sfc'`, `expertype='fc'`, `init_time=0`, `step_hours=3`, `max_step=240`,
  `regrid_to_ceres=True`). For every start date and variable it
  1. calls `get_mars_data.main` (`eval_model_aer_rad_clim.py:166-191`), which writes a MARS request
     (`get_mars_data.py:42-55`) and runs `mars` and then `grib_to_netcdf -T`
     (`get_mars_data.py:30-36`):

     ```
     retrieve,
         stream=oper,  expver=<expver>,  class=rd,  type=fc,
         param=207.210,            # total aerosol optical depth at 550 nm (diag_ids.py:148)
         levtype=sfc,  date=<YYYY-MM-DD>,  time=00:00:00,
         step=0/3/6/9/.../240,     # 3-hourly, T+0 to T+240 h
         grid=0.25/0.25,  target="<file>.grib"
     ```

  2. interpolates the 0.25 degree field linearly to the 1 degree CERES grid
     (`_regrid_to_ceres_grid`, `eval_model_aer_rad_clim.py:194-222`), and
  3. replaces the 81 time steps by one mean per forecast day (`resample(time='D').mean`,
     `_process_downloaded_file`, `eval_model_aer_rad_clim.py:225` ff., called with
     `average_by_forecast_day=True`).

### What the preprocessing does

For each of CLIM, HYBRID and COMPO and each season it averages the **first forecast day** (`time` index 0)
over all start dates (float64, NaN ignored), exactly as the original code does for `lead_time=0`
(`_extract_aod_daily_mean`, `eval_model_aer_rad_clim.py:1877-1908`, then `aod.mean(dim='time')`). The
means of the preprocessing agree with the arrays returned by the original function
(`plot_two_season_model_aod_comparison`, rerun on 7 December 2026 with the PNG redirected to a temp folder)
to the last bit (maximum absolute difference 0.0). The original reader treats a date as missing (NaN) if one of
the radiation files `tsr`, `tisr`, `ttr` of that date is absent; all three exist for every date used, so no date
is dropped. The two difference rows and the colour ranges are computed by the figure script.

---

## Fig 12: AOD scores against AERONET as a function of forecast range

Original call (`make_all_plots_for_paper.py:514-538`):

```python
make_ver0d_fc_range_plots.plot_stats_vs_fcrange(version='440_24hrs',
    djf_filenames=..., jja_filenames=...)      # one stats file per experiment and season
```

`plot_stats_vs_fcrange` is at `make_ver0d_fc_range_plots.py:15`, the plot at `six_panel_djf_jja_plot`
(`make_ver0d_fc_range_plots.py:100-134`), the reader at `read_fcr_stats_file` (`:137`). Colours and markers:
`make_ver0d_fc_range_plots.py:103-104` (see `hybaer/style.py`).
The paper file name ends `..._jja25.png` although the data are JJA 2024 (the name is built at `:134`; manuscript
issue, not a data issue).

### Cached inputs

* Location: `$PERM/ver0D/data/mode_aod/results/exptsets/<exptset>/<period>/stat_data/`
  (`ver0d_results_dir`, `make_all_plots_for_paper.py:69`), file
  `stats_fcr_<expver>_global_<period>_440_24hrs.dat` (about 8 KB each; one per experiment and season):
  * DJF: exptset `j31g-j31h-jdd2-jdd3-j3ch`, period `20241201-20250228`;
  * JJA: exptset `j25m-j2l4-jdcy-jdd1-j2l5`, period `20240601-20240831`.

  The exptset name is the expvers in the order of the experiment dictionary (`make_all_plots_for_paper.py:514-515`);
  the file names are built at `:517-536`.
  The files were written on 1 December 2026 (ver0d 12.22.2, `module load ver0d`).
* Content: a `#key=value` header (verification settings, list of AERONET sites with data, `nsites_actual`) and one
  row per forecast range with the 20 columns of `read_fcr_stats_file`: `forecast_range, nsample, total_weight,
  mean_fc, mean_ob, mean_fc2, mean_ob2, mean_fcob, bias, rms, mnmb, fge, corr, median_ob, median_fc,
  mean_temporal_corr, mean_temporal_stdev_ratio, mean_temporal_bias, total_temporal_weight,
  total_temporal_nsample`. Fig 12 uses `bias`, `rms` and `mean_temporal_corr` against `forecast_range`. Header
  values common to all ten files: `ob_source=aeronet_2.0`, `ob_field_used=AOT-440nm`, `fc_field_used=aod440`,
  `fc_start_hrs=00`, `premeaning_period=24`, ten forecast ranges 13.5, 37.5, ..., 229.5 h (the centres of the 24 h
  pre-meaning bins `3:24, 27:48, ..., 219:240`), `area_shortname=global`, `site_weighting=voronoi`,
  `v0d_version=12.22.2`. The number of sites is 377 in DJF (the experiments share one site list) and 439 in JJA.
  The sample counts (`nsample`, about 16 800 24 h pairs per forecast range in DJF for COMPO) are stored in the
  archive file.

### How the stats files were made

The chain is wrapped by `make_ver0d` (`make_all_plots_for_paper.py:279-340`; its calls are commented out in
`clim_plots()`, lines 511-512, because the files already existed), which runs, with `module load ver0d`:

1. `v0d_get_model_data aod <expver> <dateperiod>` (`_run_ver0d_model_data`, `make_all_plots_for_paper.py:342`)
   for each expver. ver0d retrieves the forecasts from MARS (needs MARS access) and writes
   `$PERM/ver0D/data/mode_aod/model_data/<expver>/<expver>_<YYYYMMDD>_00.nc` (one file per start date; 90
   files for `jdd2`). Settings: `$HOME/ver0D/mode_aod/retrieval_settings/<expver>.txt`, identical for all ten
   expvers (copied from the template `j4il.txt`, `make_all_plots_for_paper.py:262-267`):

   ```
   start_hours=0
   steps={3/to/240/by/3}
   params={210207,210208,210209,210210,210211,210212,210213,210214,210215,210216,210220,210221,210222,210223,
           210224,210225,210226,210227,210228,210229,levtype=sfc}   # total and species AOD at 550 nm and
                                                                     # total AOD at 469 ... 1640 nm (440 nm: 210221)
   ```

2. `v0d_verify aod <exptset> <dateperiod>` (`_run_ver0d_verify`, `make_all_plots_for_paper.py:366`), settings
   `$HOME/ver0D/mode_aod/ver_settings/<exptset>_settings.txt` (copied from the template
   `oper-icki-iyb2-ive4-ive5_settings.txt`, `make_all_plots_for_paper.py:270-276`; the two files used are identical).
   The active settings are:

   ```
   fc_start_hrs=00                 # one forecast per day at 00 UTC
   fc_data_period=3                # 3-hourly forecast data
   fc_minmax_ranges=3,240          # T+3 h to T+240 h
   ob_sources=aeronet_2.0          # AERONET Version 3 Level 2.0 (the comment in the file says "level-1.5": outdated)
   wavelengths=440,500
   stat_premeaning_periods=0,24    # instantaneous and 24 h pre-meaned statistics (Fig 12: 24 h)
   stat_sites={<ALL_WITH_DATA>}    # every site with data
   site_weighting={global=voronoi} # Voronoi weighting for the global area
   sites_missing_fc_data={*}
   excluded_sites={UdeConcepcion-CEFOP, period=20141024}
   ```

   `v0d_verify` writes, besides the `stats_fcr` files used here, `pairs_site_*`, `stats_site_*`, `stats_vtime_*` and
   `sitecontrib_*` files and plots for the other areas (`europe`, `africa`, ...) and for 500 nm.

* Observations: AERONET Version 3 Level 2.0 (cloud-screened, quality-assured) AOD from the ECMWF copy
  `/ec/vol/cams/ver0d/data/mode_aod/aeronet_from_web/L2.0/V3/latest/<YYYYMM>/Aeronet_AOT_L2.0_Table_<YYYYMMDD>.nc`
  (the copy used by `AerosolAeronetComparison.py:21-22`; refreshed on 1 December 2026, shortly before the
  verification). ver0d's own configuration was not inspected. Giles et al. (2019), doi:10.5194/amt-12-169-2019. The
  archived scores are statistics of AERONET data; please acknowledge the AERONET principal investigators and their
  staff for establishing and maintaining the sites.
* The forecast field used is the 440 nm total AOD (`fc_field_used=aod440`, MARS parameter 210221 in the retrieval
  settings above); how ver0d matches it to the site positions and times is internal to ver0d and was not inspected.

## Rerunning the preprocessing

```
module load python3/3.13.13-01
python preprocess/seasonal_aod.py --data-dir <data folder> \
    [--toa-dir $PERM/IFS_out/TOA_radiation] \
    [--ver0d-dir $PERM/ver0D/data/mode_aod/results/exptsets]
```

Takes under a minute. Output: `<data folder>/fig11/fig11_seasonal_mean_aod550.nc` (2.5 MB) and
`<data folder>/fig12/fig12_aod440_scores_vs_forecast_range.nc` (0.1 MB).

## Licence note

The mean AOD maps come from the experiment forecasts; the scores are statistics against AERONET data.
Both are archived under CC-BY-4.0 with the AERONET acknowledgement above (plan T1 gate: archiving the
scores is allowed). No credentials are needed for the preprocessing; the AERONET and MARS access of the
original runs are not part of this repository.
