# Wildfire case, EarthCARE frame 01242D, 16 August 2024: how the inputs of Figs 5 and 6 were made

Figs 5 (map) and 6 (cross section) compare the IFS experiments with EarthCARE on 16 August 2024,
frame `01242D` (descending, 19:03-19:15 UTC, 67.5 N to 22.5 N over Quebec and the western
Atlantic).  This note records how the cached model inputs were produced from MARS (not rerun for
the archive) and where the EarthCARE files come from.  Paths marked `D:` are in
`$HOME/python/make_all_plots_for_paper.py` (the authors' original plotting code); other file names
refer to the same folder. `$HOME` and `$PERM` are the ECMWF environment variables of the personal home
and permanent file systems.
Nothing there was changed.

## Experiments

| Name | expver (class `rd`, stream `oper`) | Used in | Source |
|---|---|---|---|
| COMPO | `j20z` | Figs 5-10 | D:37 |
| COMPO-CYC | `j20y` | Figs 7-10 | D:38 |
| HYBRID | `jdcw` | Figs 6-10 | D:42 |
| HYBRID-CYC | `jdcx` | Figs 7-10 | D:43 |
| CLIM | `j2i1` | Figs 6-10 | D:46 |

All forecasts start at 00 UTC and are valid at 18 UTC on 16 August 2024 (the model time closest
to the middle of the frame, 19:09, on the 3-hourly CAMS archive).  The older HYBRID runs
(`j1wc`, before the wet-deposition fix) are not used: the paper PNG of Fig 6 is byte-identical to
the output of the original code with `jdcw` (checked 7 December 2026).

## Step 1: track files and global AOD map (MARS, original code, not rerun)

Driver: `D:491-495` (`fire_plots`) calls, for forecast offsets of 0-4 days and the five
experiments,

```python
run_extract_Oct2026.run_extract(fc_day_offset=<0..4>, get_met_from_cams=1, output_aerosol=1,
    output_aerosol_mmr=1, do_fluxes=1, do_evaluation=1, frame_id='01242D', product='ATL_EBD_2A',
    skip_rays=1, cams_exp=<expver>, cams_classi='rd', date='2024/08/16', do_species_aod=1)
```

`run_extract_Oct2026.py` (the Python version of the MATLAB program `run_extract.m`; the contact in
the track files is R. Hogan, ECMWF):

* **Track of the frame**: `find_orbit_geo` (`:738-857`) reads latitude, longitude and time of the
  ESA A-EBD file (`:749` glob `/ec/vol/earthcare/data/L2a/ATL_EBD_2A/<date>/*/*01242D.h5`, last
  file in sorted order = baseline BA) and keeps the profiles inside the frame limits (`:824`,
  `bounds` at `:30-37`, frame D: 22.5-67.5 N): 4948 profiles, every profile (`skip_rays=1`).
* **MARS requests** (`get_grib`, `:873-912`; written to a `.mars` file and run with `mars -e`):
  `retrieve, anoffset=9, stream=oper, expver=<expver>, class=rd, type=fc, param=..., levtype=...,
  level=1/to/137, date=<start date>, time=00:00:00, step=<h>, grid=0.25/0.25, area=<N/W/S/E of the
  frame, 1 degree padded>`.  Date and step (`grib_details`, `:666-735`): the 00 UTC forecast
  `fc_day_offset` days before the valid date (`:718`), step = hours to the 3-hourly time nearest the
  middle of the frame (`:714-722`); for offset 0 date 2024-08-16, step 18; for offset 24 h date
  2024-08-15, step 42.
  * model levels (`:114-117`): paramIds 75/76/130/133/246/247/248/135/152/203; surface (`:118-121`):
    129/243/235/172/31/141/32 (`land_fraction` = land-sea mask 172);
  * aerosol (`:127-131`): 210001-210011, 210247-210249, 210252, 210253 (mass mixing ratios) and
    215180 (extinction at 355 nm, `aerosol_ext_355`), 215181, 215183;
  * species AOD at 550 nm (`:135-145`, only Fig 9) and fluxes (`:122-126`, only Fig 10).
* **GRIB to NetCDF**: `get_ifs_netcdf` (`:860-871`): `module load ecmwf-toolbox && grib_to_netcdf
  -D NC_FLOAT -k 3 -d 3 -s`.
* **Interpolation to the track**: bilinear in latitude/longitude (`bilinear_interpolation`, `:1080`;
  calls at `:315-417`) to the positions of the EarthCARE profiles; the full-level height `height_fl`
  is interpolated from the half-level heights (`:504-508`).
* **Output**: `$PERM/earthcare/ifs/2024/08/16/earthcare_ifs_rd-<expver>_skip1_fc_offset<H>_init<date>T0000Z_valid<date>T1800Z_01242D.h5`
  (`:628`).  Fig 6 uses offset 0 (`H=0`) of `j20z`, `jdcw`, `j2i1`; variables `latitude`, `longitude`,
  `land_fraction`, `aerosol_ext_355` (m-1, 4948 x 137), `height_fl` (m, 4948 x 137), `valid_time`,
  `initialization_time`; the global attribute `ifs_cycle` of these files reads `48r1`, whatever
  the cycle of the experiment (a template text of the extraction code; not used).
* **Global AOD map** (`:208-214`): the request of the aerosol file is reused with `levtype=sfc`,
  `area=90/-180/-90/180`, `param=210218` (total AOD at 355 nm) and written to
  `$PERM/IFS/rd_<expver>/2024/08/16/aer_earthcare_01242D_skip1_fcoffset<H>_rd_<expver>_<date>_<step>_sfc_aod_map.nc`
  (variable `aod355`, 0.25 degree).  Fig 5 uses the file with `H=0`
  (`..._fcoffset0_rd_j20z_20240816_18.0_sfc_aod_map.nc`; MARS request in the `.mars` file next to
  it: `date=2024-08-16, step=18.0, param=210218`).

## Step 2: figure data (`preprocess/wildfire_case.py`, no MARS)

Reads the track files and the map file (options `--track-dir`, `--map-dir`, defaults above) and
writes, in `<data-dir>`:

| File | Content |
|---|---|
| `fig05/wildfire_aod355_map_COMPO_fc_offset0.nc` | `aod355` (179 x 241, 22.75-67.25 N, 100-40 W), `track_latitude`, `track_longitude` (4948 points); attributes: experiment, expver, MARS request, initialization/valid time, region |
| `fig06/wildfire_track_ext355_fc_offset0.nc` | for COMPO, HYBRID, CLIM: `aerosol_ext_355_<name>` and `height_fl_<name>` (3333 track points x 137 levels: latitudes 29.8-60.2 N), `latitude`, `longitude`, `land_fraction` |

The map region is that of `plot_earthcare_cams_frame.py:1342-1347` (latitude extent of the track,
longitude within 30 degrees of the middle track point).  The Fig 6 window is the plotted
latitude range 30-60 N (`hybrid_paper_wildfire_case.py:241`) plus 0.2 degrees on each side so that
the nearest-neighbour matching of the EarthCARE profiles at the window edges is unchanged.  The
track positions are those of the EarthCARE profiles (they were taken from the ESA file), no other
EarthCARE value is stored.

## Which forecast does Fig 5 show?

**Decision (author, 7 December 2026): Fig 5 shows the offset-0 forecast** (started 16 August
00 UTC, step 18 h, valid 18 UTC), as the caption says "initialised at 00 UTC on 16 August 2024".
The author remade the paper figure by setting `fc_offset='0'` in `D:496` and passing
`fc_offset=fc_offset, skip_rays=skip_rays` to `plot_aod_track_map2` at `plot_earthcare_cams_frame.py:483`.

**Final route (author, 7 December 2026): the final `EarthCARE_CAMS_map.png` is the output of `cross_section_plot`
(`D:497`)**, i.e. the `make_plots` call of `plot_earthcare_multimodel_frame.py:80`.  An intermediate version
(written by `D:496` `compare_frame`, title "CAMS vs EarthCARE AOD", EarthCARE quality status 0) was replaced.
The final PNG (193,773 B) is byte-identical to
`IMAGES/plot_earthcare_cams_frame/01242D/EXBA/Frame_aod_rd-j20z_skip1_fc_offset0_..._map.png` and was identified
by rendering both routes with the original functions into a temporary folder: the `cross_section_plot` route
(`qual_thresh=1`, title "COMPO") differs from the paper PNG in 22 pixels (0.000008, a coastline segment, Natural
Earth data version); the `compare_frame` route (`qual_thresh=0`, title "CAMS") by 0.0019 (EarthCARE boxes, title).

The two routes differ only in:

* **ATLID quality filter**: `cross_section_plot` uses `qual_thresh=1` (`hybrid_paper_wildfire_case.py:241`),
  `compare_frame` its default 0 (`plot_earthcare_cams_frame.py:354`).  With 1 there are 3999 boxes with a value
  along the track and the mean filled AOD is 1.220; with 0, 3710 boxes and 1.207; the maxima (2.393 smoothed, 4.305
  filled) are the same.  Fig 6-8 also use 1.
* **Title**: `cross_section_plot` titles the map with the model name ("COMPO vs EarthCARE AOD"); `compare_frame`
  calls the model `CAMS` (`:416`, `model_list=['CAMS']` at `:434`).
* Everything else is the same: `read_ext_atl_ebd` with `mask_var='synergetic_target_classification_low_resolution'`,
  `trim_lat_earthcare`, `fix_ec_simpleclass`, `fill_ec_ext`, `calc_355_aod(smooth_width=15, 'mean',
  min_valid_frac=0.5)`, and the map drawn by `plot_aod_track_map2` (`lon_halfwidth=30`, `lat_range=[]`, offset-0 map file).

`figures/fig05_earthcare_map.py` uses `QUALITY_THRESHOLD = 1` and the title word `COMPO`; the output is identical to
the render of the original functions (difference 0.000000) and differs from the paper PNG in the 22 pixels above.
The archive holds only the offset-0 map.

Why the first published version was different:

* The first published PNG showed the **offset-24 forecast** (started 15 August 00 UTC, step 42 h,
  valid 16 August 18 UTC), although the original output file is called `..._fc_offset0_..._map.png`.
  That PNG (`EarthCARE_CAMS_map.png`) is byte-identical to
  `IMAGES/plot_earthcare_cams_frame/01242D/EXBA/Frame_aod_rd-j20z_skip1_fc_offset0_particle_extinction_coefficient_355nm_low_resolution_synergetic_target_classification_low_resolution_01242D_map.png`
  (27 Nov 09:05; the comment `D:574` is the copy command of this file to `EarthCARE_CAMS_map.png`),
  which is written by `cross_section_plot` (`D:497`) through
  `plot_earthcare_multimodel_frame.py:80` and `plot_earthcare_cams_frame.py:make_plots`.  There
  (`plot_earthcare_cams_frame.py:483`) `plot_aod_track_map2` is called **without `fc_offset`** (its
  default is `'24'`, `:1305`), so it reads the `fcoffset24` map file while the output name and the
  EarthCARE data use offset 0.  The plain call `compare_frame(...)` (`D:496`) also uses the default
  `fc_offset='24'`; it differs only by the title ("CAMS vs EarthCARE AOD") and by the quality
  threshold of the EarthCARE data (0 instead of 1, `:354`).
* Rendering the original code with the offset-0 map file gives a clearly different picture
  (normalised pixel difference to the paper figure 0.07); with the offset-24 file 0.0014
  (differences only in coastlines).
* `python preprocess/wildfire_case.py --map-fc-offset 24` (and the same option of
  `figures/fig05_earthcare_map.py`) builds that old map; it is not archived.
* With the offset-0 map the archived code reproduces the original code exactly (normalised pixel
  difference 0.000000, checked against a render of the original functions with the offset-0 map
  file, 7 December 2026).

Note: `D:496` (`compare_frame`) and `D:497` (`cross_section_plot`) write the **same file name** for the map
(`Frame_aod_rd-j20z_skip1_fc_offset0_..._map.png`); in driver order `D:497` runs second and overwrites the
`compare_frame` version.  The paper figure is the `D:497` output (title "COMPO", quality <= 1), so no extra step is
needed when the driver is run as it is.  `make_social_media_plot` (`:583`) still omits `fc_offset` (not used in the paper).

## EarthCARE files (ESA, not archived)

Baseline BA, frame 01242D (orbit 01242, 16 August 2024).  *Data provided by the European Space
Agency (ESA).*

| Product | File (`.h5`) | Size | DOI | Read by |
|---|---|---|---|---|
| ATL_EBD_2A (A-EBD) | `ECA_EXBA_ATL_EBD_2A_20240816T190326Z_20250721T104840Z_01242D` | 75,067,752 B | 10.57780/eca-4644a1f | Figs 5, 6 |
| AC__TC__2B (AC-TC) | `ECA_EXBA_AC__TC__2B_20240816T190326Z_20250723T080930Z_01242D` | 1,590,062 B | 10.57780/eca-7ba3052 | Figs 5, 6 |
| MSI_RGR_1C | `ECA_EXBA_MSI_RGR_1C_20240816T190326Z_20250620T171015Z_01242D` | 205,042,726 B | 10.57780/eca-98d4cf5 | Fig 6a |
| ALL_DF__2B (ATLID-BBR-CPR-MSI DF; BBR effective flux) | `ECA_EXBA_ALL_DF__2B_20240816T190326Z_20250806T182120Z_01242D` | 845,101 B | 10.57780/eca-a0c3492 | Fig 10 |

Figs 7 and 8 read the same A-EBD and AC-TC files as Figs 5 and 6; Fig 9 uses no EarthCARE file.  The
catalogue item of the ALL_DF__2B file carries no DOI; `--dry-run` takes it from the collection's list of product
DOIs (title "EarthCARE ATLID BBR CPR MSI DF Level 2B", version BA).

Original location: `/ec/vol/earthcare/data/L2a/ATL_EBD_2A/2024/08/16/<name>/<name>.h5` (path used in
`D:496` and `hybrid_paper_wildfire_case.py:241`, `:255`), `.../L2b/AC__TC__2B/2024/08/16/...`
(`cams_v_earthcare.py:896-900`), `.../L1/MSI_RGR_1C/2024/08/16/...` (`plot_earthcare_cams_frame.py:714`) and
`.../L2b/ALL_DF__2B/2024/08/16/...` (`hybrid_paper_wildfire_case.py:662`),
copies of the ESA files that were downloaded earlier from the ESA online dissemination service.

Download for others: `tools/download_earthcare.py` (see its docstring) uses the ESA MAAP:
STAC catalogue `https://catalog.maap.eo.esa.int/catalogue/` (collections
`EarthCAREL2Validated_MAAP`, `EarthCAREL1Validated_MAAP`, public search) and the `enclosure_h5`
asset with a bearer token obtained from the user's own 90-day offline token
(`https://portal.maap.eo.esa.int/ini/services/auth/token/90dToken.php`; needs a free ESA EO Sign In
account).  No credential is stored in this repository.

```bash
python tools/download_earthcare.py --list          # names
python tools/download_earthcare.py --dry-run       # checks name, size and DOI in the public catalogue
python tools/download_earthcare.py --output-dir DIR   # asks for the credentials; DIR = --earthcare-dir
python tools/download_earthcare.py --check DIR     # DIR holds exactly the listed files
```

## Step 3: figures

```bash
python preprocess/wildfire_case.py --data-dir DATA            # needs the ECMWF caches above
python figures/fig05_earthcare_map.py --earthcare-dir DIR --data-dir DATA
python figures/fig06_earthcare_cross_section.py --earthcare-dir DIR --data-dir DATA
python figures/fig07_aod_comparison.py --earthcare-dir DIR --data-dir DATA
python figures/fig08_extinction_profiles.py --earthcare-dir DIR --data-dir DATA
python figures/fig09_species_aod.py --data-dir DATA
python figures/fig10_toa_flux.py --earthcare-dir DIR --data-dir DATA
python tests/check_numbers.py fig05   # ... fig10
```

`preprocess/earthcare_obs.py` holds the processing of the ESA files (the original functions
`cams_v_earthcare.py:865-926` `read_ext_atl_ebd`, `plot_earthcare_cams_frame.py:618-629`
`trim_lat_earthcare`, `:778-815` `fix_ec_simpleclass`/`fill_ec_ext`, `:745-775` `calc_355_aod`,
`:640-708` `interp_model_ec` with `cams_v_earthcare.py:706-757` `match_earthcare_cams`, `:711-742`
`read_mrgr`): target classification masks cloud, quality status above 1 is dropped, attenuated
pixels below 7 km are filled with the extinction of the nearest unattenuated pixel above, the
optical depth is the height integral smoothed over 15 profiles (at least half valid).
The figure code follows `plot_earthcare_cams_frame.py:819-1031` (`plot_frames2`), `:1137-1195`
(`add_missing_mask`, `add_lat_ticks`) and `:1305-1389` (`plot_aod_track_map2`) with
`InitialIFSAerosolAnalysis.py:64-103` (`ifs_global_map_plot`); the colour map is `colormaps.py:237-248`.
The output of Fig 6 is identical to the paper PNG (all 6400 x 4800 pixels); that of Fig 5 is
identical to a render of the original functions of the `compare_frame` route with the offset-0 map and differs
from the remade paper PNG in 22 pixels (a coastline segment, Natural Earth data version).

## Figs 7-10

All four use the track files of step 1 for the five experiments (`D:498-502`):

| Fig | Original call | Track files (`earthcare_ifs_rd-<expver>_skip1_fc_offset<H>_...h5`) | Figure data (`preprocess/wildfire_case.py`) |
|---|---|---|---|
| 7 | `aod_comparison` (`hybrid_paper_wildfire_case.py:245-281`, D:498) | `H` = 0, 24, 48, 72, 96 (25 files) | `fig07/wildfire_track_ext355_all_offsets.nc`: `aerosol_ext_355` and `height_fl` (experiment, offset, 3333 track points of 29.8-60.2 N, 137 levels) |
| 8 | `ext_comparison` (`:285-335`, D:499) | `H` = 0, 48, 96 (15 files) | `fig08/wildfire_track_ext355_latitude_bands.nc`: the same at the 689 track points of the bands 36.3-38.3, 44-46 and 49-51 N (+0.05 degrees) |
| 9 | `speciation_aod_comparison` (`:430-612`, D:500) | `H` = 0, variables `ssaod550`, `duaod550`, `omaod550`, `bcaod550`, `suaod550`, `niaod550`, `amaod550`, `soaod550` (MARS paramIds 210208-210212, 210250, 210251, 215226, `run_extract_Oct2026.py:135-145`) | `fig09/wildfire_species_aod550_fc_offset0.nc`: `aod550` (5 experiments x 3 bands x 8 species), the plotted band means |
| 10 | `toa_rad_comparison(clr_mask='BBR')` (`:652-697`, D:502) and `plot_toa_flux_comparison` (`:700-840`) | `H` = 0, variables `flux_dn_sw_toa`, `flux_net_sw_toa`, `flux_net_sw_toa_clear` (MARS paramIds 212, 178, 208; `run_extract_Oct2026.py:122-126`) | `fig10/wildfire_toa_sw_flux_fc_offset0.nc`: the three fluxes at all 4948 track points (the legend statistics use the whole frame) |

Scripts: `figures/fig07_aod_comparison.py`, `fig08_extinction_profiles.py`, `fig09_species_aod.py`,
`fig10_toa_flux.py` (outputs `output/figNN_*.png` and `output/figNN_numbers.json`).  Fig 7 needs
A-EBD + AC-TC, Fig 8 the same, Fig 10 ALL_DF__2B; Figs 9 uses only the figure data.

* **Fig 7**: model AOD = height integral (over the EarthCARE heights) of the model extinction matched to the
  EarthCARE profiles (as Fig 6), 15-profile running mean (`calc_355_aod`); EarthCARE from `SmoothedOpticalDepth_fill`
  (line) and `_min`/`_max` (band).  The legend `T+18h ... T+114h` is the `valid_time` of the track files
  (`_build_fc_offset_to_actual_hour_map`, `:37-76`).  Line `:256` (outlier removal of the EarthCARE AOD) has no effect, because
  `calc_355_aod` recomputes `OpticalDepth` from the extinction right after it (`:257`); it is not reproduced.
* **Fig 8**: mean over the EarthCARE profiles with latitude inside the band (strict inequalities); EarthCARE
  uncertainty = standard deviation of the filled, doubled and zero-filled extinction (`:308`, `:323`); model profiles
  are masked where the EarthCARE mean is NaN (`:309-313`); the shown lead times are those of offsets 0, 48, 96 h
  (18, 66, 114 h).
* **Fig 9**: band means of the species AOD over the track profiles with latitude within the band (inclusive,
  `:521-525`).  Reproduced is the five-experiment version that the current driver makes; the older six-bar version
  (`je86`, HYBRID+SULPHATE) in `~/IMAGES` is not used.
* **Fig 10**: the clear-sky mask (`:673-680`) and the nearest-sample matching (`match_spatial_fluxes`, `:184-232`)
  as in the original; EarthCARE is smoothed over 30 model points before and, for the clear-sky curve, after the
  masking (`:736-747`).
* **Font size**: the original figures were drawn inside one process in which earlier plot functions had set
  `font.size` to 11 (`plot_earthcare_cams_frame.py:833`, the last call before Fig 7); the figure scripts set
  `font.size = 11`.  With the default 10 the text is shifted by a fraction of a pixel and nothing is byte-identical.
* The paper PNGs of Figs 7-10 are byte-identical to the output of the original functions run in this
  environment (checked 7 December 2026, `plt.savefig` redirected to a temporary folder).

## Remarks on the original code (not changed)

* `plot_earthcare_cams_frame.py:483`: no `fc_offset` is passed to `plot_aod_track_map2` (see above).
* `hybrid_paper_wildfire_case.py:242`: `return data` inside the loop over forecast offsets, so
  `cross_section_plot` only draws offset 0 (which is the one wanted).
* `plot_earthcare_cams_frame.py:737`: invalid-value warning (negative MSI radiance fill values)
  and `read_mrgr` does not remove fill values (`> 1e35` after the square root never holds); the
  affected pixels are white in panel (a).  Reproduced as it is.
* Text of the paper: "aerosol optical depths as large as 5" (`main.html:800`): the maximum COMPO AOD
  at 355 nm in the plotted (offset-0) map is 6.50 (the colour scale stops at 5).
* Fig 9: the caption (`main.html:949`) says "355-nm" but the figure shows the 550 nm species AOD (y label,
  `hybrid_paper_wildfire_case.py:564`, fields `*aod550`).  The text (`main.html:942-946`) says the organic matter
  AOD is "notably smaller in HYBRID than COMPO"; in the figure it is nearly equal (36.3-38.3 N: 0.3370 vs 0.3354;
  44-46 N: 0.8246 vs 0.8157; 49-51 N: 2.0790 vs 2.0781), only the -CYC experiments are lower (all values are in
  `output/fig09_numbers.json`).  The text also says "as a function of altitude", but Fig 9 has no altitude axis.
