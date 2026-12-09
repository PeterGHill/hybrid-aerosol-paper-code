# hybrid-aerosol-paper-code

Code to reproduce the figures of

> *A hybrid prognostic and climatological aerosol method for representing
> aerosol radiative effects in weather forecasts*, Journal of Advances in
> Modeling Earth Systems (AGU), by Peter G. Hill, Robin J. Hogan and
> Ramiro Checa-Garcia. <!-- TODO: DOI of the paper -->

Archived release: <!-- TODO: Zenodo DOI of this code, e.g. https://doi.org/10.5281/zenodo.XXXXXXX -->  
Processed figure data: https://doi.org/10.5281/zenodo.24946564

The repository contains the code that draws the 14 figures of the paper from
*processed* data (published separately on Zenodo, see "Data") and checks the
key numbers quoted in the paper. It does not run the IFS, retrieve MARS data or
include satellite products. The scripts that made the figure data from ECMWF
systems (`preprocess/`) and notes on how their inputs were retrieved
(`retrieval/`) are included for documentation.

The five experiments compared in the paper are called `CLIM`, `HYBRID`,
`HYBRID-CYC`, `COMPO` and `COMPO-CYC` (see `hybaer/style.py` and the data
record, `experiments.csv`).

## Layout

```
README.md  LICENSE  CITATION.cff  environment.yml  .gitignore
make_all_figures.py   draw all 14 figures and check their key numbers
figures/              one script per figure: figure data -> output/figNN_*.png
                      (+ output/figNN_numbers.json with the key numbers)
hybaer/               small shared package
  paths.py              data folder, output folder, offline map data
  style.py              experiment names, labels and colours
preprocess/           local ECMWF caches -> figure data (needs ECMWF systems; not needed to draw the figures)
  dust_case.py          Figs 1-4 (model values) and the AERONET values of Figs 2-3
  synop_radiation.py    open surface radiation observations for Fig 4
  synop_sources/        one module per data provider (MeteoSwiss, DWD, Meteo-France, DMI, KNMI, MIDAS)
  wildfire_case.py      model data of Figs 5-10
  earthcare_obs.py      reads the ESA EarthCARE files at plot time (Figs 5-8, 10)
  seasonal_aod.py       Figs 11-12
  seasonal_impact.py    Figs 13-14
retrieval/            how the caches read by preprocess/ were made (MARS requests, ver0d, STVL, EarthCARE file names)
tools/
  download_earthcare.py list, check and download the ESA EarthCARE files with your own ESA account
  compare_figures.py    compare a new figure with a published figure (side-by-side image and pixel difference)
  run_traced.py         run a command under strace and fail if it reads files or contacts hosts
                        outside an allowlist (isolation check)
tests/
  check_numbers.py      compare numbers written by a figure script with the expected values
  expected/figNN.json   expected key numbers of each figure (with the source of each value)
data/                 (not in the repository) where the data record may be unpacked; default of --data-dir
output/               (not in the repository) figures, key numbers and logs written by the scripts
```

## Install

```bash
conda env create -f environment.yml
conda activate hybaer
```

The environment pins the versions used to make the figures (Python 3.13) and
includes `cartopy_offlinedata`, so no map data is downloaded at run time
(`hybaer.paths` points cartopy at it and raises an error if cartopy tries to
download anything).

## Data

The processed figure data are on Zenodo, DOI
[10.5281/zenodo.24946564](https://doi.org/10.5281/zenodo.24946564).
Download the record, unpack it (one folder `fig01` ... `fig14` per figure; the
record README describes every file) and check it:

```bash
cd /path/to/hybaer_data
sha256sum -c SHA256SUMS
```

Point the code at that folder with the option `--data-dir` of each script or with
the environment variable (default `./data`):

```bash
export HYBAER_DATA_DIR=/path/to/hybaer_data
```

### ESA EarthCARE files (Figs 5-8 and 10)

The EarthCARE observations are ESA data and are **not** part of the Zenodo record
(only the positions of the satellite track are). *Data provided by the European
Space Agency (ESA).* Figs 5, 6, 7, 8 and 10 need four ESA files (baseline BA, frame 01242D,
16 August 2024; 282 MB):

| Product | DOI |
|---|---|
| A-EBD (ATL_EBD_2A) | https://doi.org/10.57780/eca-4644a1f |
| AC-TC (AC__TC__2B) | https://doi.org/10.57780/eca-7ba3052 |
| MSI_RGR_1C | https://doi.org/10.57780/eca-98d4cf5 |
| ALL_DF__2B (ACMB-DF) | https://doi.org/10.57780/eca-a0c3492 |

```bash
python tools/download_earthcare.py --list              # the file names (no network)
python tools/download_earthcare.py --dry-run           # ask the public ESA catalogue (no account needed)
python tools/download_earthcare.py --output-dir /path/to/earthcare   # download
python tools/download_earthcare.py --check /path/to/earthcare        # compare a folder with the list
```

The download needs a free ESA account:

1. Create an ESA "EO Sign In" account (https://eoiam-idp.eo.esa.int/).
2. Request a 90-day offline token at the ESA MAAP
   (https://portal.maap.eo.esa.int/ini/services/auth/token/90dToken.php). The page shows
   `CLIENT_ID`, `CLIENT_SECRET` and `OFFLINE_TOKEN`.
3. Give the three values to the tool in a text file (`--credentials-file FILE`, one
   `NAME=value` per line, kept outside the repository), in the environment variables
   `ESA_MAAP_CLIENT_ID`, `ESA_MAAP_CLIENT_SECRET`, `ESA_MAAP_OFFLINE_TOKEN`, or at the prompt.
   They are used only for the two ESA servers and never stored.

`python tools/download_earthcare.py --help` and the header of the script give details.
Fig 9 does not need EarthCARE files.

## How to run

All 14 figures, with the key-number checks (about four minutes):

```bash
python make_all_figures.py --data-dir /path/to/hybaer_data --earthcare-dir /path/to/earthcare
```

This runs `figures/figNN_*.py` for each figure, then `tests/check_numbers.py figNN`, and prints a
14-row summary (figure made, key numbers passed). The PNG files and `figNN_numbers.json` are
written to `output/`, the logs to `output/logs/`. The exit status is 0 only if all 14 figures were
made and all key numbers pass. Without `--earthcare-dir`, Figs 5-8 and 10 are skipped with a message
and the exit status is non-zero. `--figures 1 2 9` makes only the listed figures.

A single figure:

```bash
python figures/fig01_aod_maps.py --data-dir /path/to/hybaer_data
python figures/fig05_earthcare_map.py --data-dir /path/to/hybaer_data --earthcare-dir /path/to/earthcare
python tests/check_numbers.py fig01          # compare output/fig01_numbers.json with tests/expected/fig01.json
```

Compare a figure with the published one (the published PNG is not part of this repository):

```bash
python tools/compare_figures.py paper_fig01.png output/fig01_aod_maps.png output/fig01_compare.png
```

Run a script with a check that it reads only the allowed folders and uses no network
(needs `strace`):

```bash
python tools/run_traced.py --allow /path/to/hybaer_data $PWD -- python figures/fig09_species_aod.py --data-dir /path/to/hybaer_data
```

## Figures

Folder names are those of the data record. "ESA files" are the EarthCARE files above (`--earthcare-dir`).

| Fig | Content | Script | Data file(s) | External inputs |
|-----|---------|--------|--------------|-----------------|
| 1  | VIIRS image and AOD at 550 nm of five experiments, 12 UTC 30 March 2024 | `figures/fig01_aod_maps.py` | `fig01/dust_aod550_maps_20240330_1200UTC.nc`, `fig01/NPP_SUOMI_snapshot-2024-03-30T00_00_00Z.png` | none (VIIRS image is in the data record) |
| 2  | AOD at 440 nm at four AERONET sites, 28 March - 7 April 2024 | `figures/fig02_aeronet_timeseries.py` | `fig02/dust_aeronet_timeseries_20240328_20240407.nc` | none |
| 3  | AOD at 440 nm on 30 March 2024 against AERONET, by initial date | `figures/fig03_aeronet_leadtime.py` | `fig03/dust_aeronet_leadtime_20240330.nc` | none |
| 4  | Daily-mean surface irradiance at SYNOP stations, 30 March 2024: observations and CLIM/HYBRID errors | `figures/fig04_synop_ghi_error_map.py` | `fig04/synop_ssrd_forecasts_20240330.nc`, `fig04/open_synop_radiation_20240330.nc` | none (open observations in the data record; the station mapping table `fig04/open_synop_station_mapping.csv` is for reference) |
| 5  | COMPO AOD at 355 nm and EarthCARE AOD along frame 01242D, 16 August 2024 | `figures/fig05_earthcare_map.py` | `fig05/wildfire_aod355_map_COMPO_fc_offset0.nc` | ESA files: A-EBD, AC-TC |
| 6  | Extinction at 355 nm along the EarthCARE track: image, EarthCARE, COMPO, HYBRID, CLIM | `figures/fig06_earthcare_cross_section.py` | `fig06/wildfire_track_ext355_fc_offset0.nc` | ESA files: A-EBD, AC-TC, MSI_RGR_1C |
| 7  | AOD at 355 nm along the track, five experiments, forecasts of 0-4 days before | `figures/fig07_aod_comparison.py` | `fig07/wildfire_track_ext355_all_offsets.nc` | ESA files: A-EBD, AC-TC |
| 8  | Mean extinction profiles in three latitude bands | `figures/fig08_extinction_profiles.py` | `fig08/wildfire_track_ext355_latitude_bands.nc` | ESA files: A-EBD, AC-TC |
| 9  | Species AOD at 550 nm in three latitude bands | `figures/fig09_species_aod.py` | `fig09/wildfire_species_aod550_fc_offset0.nc` | none |
| 10 | Top-of-atmosphere shortwave flux along the track, EarthCARE BBR and models | `figures/fig10_toa_flux.py` | `fig10/wildfire_toa_sw_flux_fc_offset0.nc` | ESA file: ALL_DF__2B |
| 11 | Season-mean AOD at 550 nm of CLIM, HYBRID and COMPO, DJF 2024/25 and JJA 2024 | `figures/fig11_seasonal_mean_aod.py` | `fig11/fig11_seasonal_mean_aod550.nc` | none |
| 12 | Bias, RMSE and correlation of the 440 nm AOD against AERONET by forecast range | `figures/fig12_aod_scores_vs_forecast_range.py` | `fig12/fig12_aod440_scores_vs_forecast_range.nc` | none |
| 13 | Change in RMSE (925 hPa temperature and wind) against the operational analysis, HYBRID vs CLIM | `figures/fig13_rmse_difference.py` | `fig13/fig13_rmse_difference_925hPa.nc` | none |
| 14 | Season-mean HYBRID minus CLIM differences, forecast day 1, 925 hPa | `figures/fig14_seasonal_mean_difference.py` | `fig14/fig14_mean_difference_925hPa.nc` | none |

Fig 4 uses open observations only (387 SYNOP stations; see the data record), so it shows fewer
stations than the figure in the manuscript, which used the ECMWF SYNOP database.

## How the figure data were made

The data files were made from local ECMWF caches (MARS retrievals, the ECMWF `ver0d` verification
tool, IVER, EarthCARE files) by the scripts in `preprocess/`:

| Script | Figure data made |
|---|---|
| `preprocess/dust_case.py` | Figs 1-4 (model values, AERONET values, VIIRS image) |
| `preprocess/synop_radiation.py` (+ `synop_sources/`) | Fig 4 open observations (downloads from the national services) |
| `preprocess/wildfire_case.py` | Figs 5-10 (model values along the EarthCARE track) |
| `preprocess/seasonal_aod.py` | Figs 11-12 |
| `preprocess/seasonal_impact.py` | Figs 13-14 |

These scripts need ECMWF systems and the caches; their input locations are command-line options with
the ECMWF defaults. They are not needed to draw the figures. `retrieval/<group>.md` documents how the
caches were made (MARS requests, tools, EarthCARE file names): `dust_case.md`, `synop_radiation.md`,
`wildfire_case.md`, `seasonal_aod.md`, `seasonal_impact.md`.

The model experiments (IFS cycle 49R1, TL511, 137 levels) are described in the data record:
`experiments.csv`, the forecast namelists of the 20 experiments (`config/namelists/`, with
`config/settings_table.csv`) and `config/model_changes.md`. IFS CY49R1 is available under licence to ECMWF
Member and Co-operating States; no IFS source code is part of the repository or the data record.
The open-source release OpenIFS 48r1 is at https://github.com/ecmwf-ifs/openifs (tag
`openifs-48r1.1_20261116`). IFS Documentation CY49R1: Part IV (Physical Processes),
https://doi.org/10.21957/c731ee1102; Part VIII (Atmospheric Composition),
https://doi.org/10.21957/d13af18259.

## Licence

Code: Apache License 2.0, see `LICENSE`. (C) Copyright 2026- ECMWF.
The processed data on Zenodo are released under CC-BY-4.0. <!-- licences are placeholders until ECMWF confirms -->

## Acknowledgements

- **AERONET** (Figs 2, 3, 12): We thank the principal investigators and their staff for establishing and
  maintaining the AERONET sites used in this investigation. Giles, D. M., et al. (2019), Atmos. Meas. Tech.,
  12, 169-209, https://doi.org/10.5194/amt-12-169-2019.
- **NASA Worldview** (Fig 1): We acknowledge the use of imagery from the NASA Worldview application
  (https://worldview.earthdata.nasa.gov), part of the NASA Earth Science Data and Information System (ESDIS).
- **ESA EarthCARE** (Figs 5-8, 10): Data provided by the European Space Agency (ESA). Products and DOIs above.
- **Surface radiation** (Fig 4): open data of MeteoSwiss, Deutscher Wetterdienst, Meteo-France, KNMI and DMI, under
  their open licences (CC BY 4.0; Licence Ouverte 2.0 for Meteo-France); attributions are in the data record.
- **ECMWF operational analysis** (Figs 13, 14): ECMWF operational analysis, CC-BY-4.0.
