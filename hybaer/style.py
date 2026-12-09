"""Experiment names, display labels and colours used in the paper figures.

All values were taken from the original (unpublished) plotting code in
``$HOME/python`` (the authors' original plotting code; paths below are relative to that folder).  The
original code has *no* single colour table: colours are assigned by position
in a list, so the colour of an experiment differs between figures.  They are
reproduced here per figure so that regenerated figures look like the paper.

Original references (file:line)
-------------------------------
Experiment names / dict order
    make_all_plots_for_paper.py:26-36 (dust), :37-46 (wildfire),
    :48-56 (JJA 2024), :57-65 (DJF 2024/25).  Order in every dict is
    COMPO, COMPO-CYC, HYBRID, HYBRID-CYC, CLIM; the dict keys are passed
    unchanged as the display labels (e.g. make_all_plots_for_paper.py:485-486,
    :497-500, :525-535).
Figures 2, 3 (Aeronet time series, lead-time bars)
    AerosolAeronetComparison.py:25 ``colorlist=['r','g','b','c','m']``, used by
    position in model_list at :48 (lines) and :328 (bars); Aeronet is black
    'k' (:41, :329); observation range 'lightgrey' (:324).
Figure 12 (AOD statistics vs forecast range)
    make_ver0d_fc_range_plots.py:103-104 colours ['k','r','b','g','c','m'] and
    markers ['*','o','>','+','x','s'], used by position in the dict
    (``djf24_exp_dict`` order, make_ver0d_fc_range_plots.py:112-118).
Figures 7, 8, 10 (wildfire case: AOD, extinction profiles, TOA flux)
    No colour given: matplotlib default property cycle in model_list order
    (fire_exp_dict order, make_all_plots_for_paper.py:498-502):
    hybrid_paper_wildfire_case.py:272 (Fig 7; the colour cycle there runs over
    lead times, models are separate panels), :326 (Fig 8), :765/:787/:806/:827
    (Fig 10).  EarthCARE is 'k' (:268, :321); shading 'lightgrey' (:269) or
    'grey' alpha 0.2 (:324).
Figure 9 (species AOD bars)
    hybrid_paper_wildfire_case.py:476-485 species, :538 tab10 colours by
    species.  Experiments are bar clusters with no experiment colour.
Figures 1, 4, 5, 6, 11, 13, 14
    No experiment colours; experiments appear only as panel titles/labels
    (Fig 1: make_all_plots_for_paper.py:484, Fig 4: :488, Fig 6: :497,
    Fig 11: :540-557).
"""

# Experiment names (also the display labels in the paper).
COMPO = "COMPO"
COMPO_CYC = "COMPO-CYC"
HYBRID = "HYBRID"
HYBRID_CYC = "HYBRID-CYC"
CLIM = "CLIM"

# Canonical order (order of the experiment dicts in make_all_plots_for_paper.py).
EXPERIMENTS = (COMPO, COMPO_CYC, HYBRID, HYBRID_CYC, CLIM)

# Display labels: the original driver passes the dict keys through unchanged.
LABELS = {name: name for name in EXPERIMENTS}

# Order in which each figure lists the experiments, where it differs from
# EXPERIMENTS.  Fig 1: make_all_plots_for_paper.py:484; Fig 4: :488
# (only CLIM and HYBRID); Fig 6: :497; Fig 11: :540.
FIGURE_EXPERIMENT_ORDER = {
    "fig01": (CLIM, HYBRID, HYBRID_CYC, COMPO, COMPO_CYC),
    "fig04": (CLIM, HYBRID),
    "fig06": (COMPO, HYBRID, CLIM),
    "fig11": (CLIM, HYBRID, COMPO),
}

# Colours per figure (matplotlib colour specifiers).
_DEFAULT_CYCLE = {name: f"C{i}" for i, name in enumerate(EXPERIMENTS)}

FIGURE_COLOURS = {
    # AerosolAeronetComparison.py:25
    "fig02": dict(zip(EXPERIMENTS, ["r", "g", "b", "c", "m"])),
    "fig03": dict(zip(EXPERIMENTS, ["r", "g", "b", "c", "m"])),
    # make_ver0d_fc_range_plots.py:103 (the sixth entry 'm' is unused)
    "fig12": dict(zip(EXPERIMENTS, ["k", "r", "b", "g", "c"])),
    # matplotlib default cycle by position (see module docstring)
    "fig08": dict(_DEFAULT_CYCLE),
    "fig10": dict(_DEFAULT_CYCLE),
}

# Markers in fig 12 (make_ver0d_fc_range_plots.py:104)
FIG12_MARKERS = dict(zip(EXPERIMENTS, ["*", "o", ">", "+", "x"]))

# Observation colours: Aeronet markers/lines and EarthCARE are black.
OBS_COLOUR = "k"            # AerosolAeronetComparison.py:41,329; hybrid_paper_wildfire_case.py:268,321
OBS_RANGE_COLOUR = "lightgrey"  # AerosolAeronetComparison.py:324; hybrid_paper_wildfire_case.py:269

# Fig 9 species, in plotting order (hybrid_paper_wildfire_case.py:476-485);
# colours are plt.get_cmap('tab10')(index) (:538).
SPECIES_FIELDS = (
    ("ssaod550", "Sea-salt"),
    ("duaod550", "Dust"),
    ("omaod550", "Organic Matter"),
    ("bcaod550", "Black carbon"),
    ("suaod550", "Sulphate"),
    ("niaod550", "Nitrate"),
    ("amaod550", "Ammonium"),
    ("soaod550", "SOA"),
)
SPECIES_TAB10_INDEX = {label: i for i, (_, label) in enumerate(SPECIES_FIELDS)}

# Season labels in fig 11 (make_all_plots_for_paper.py:556-557)
SEASON_LABELS = {"DJF": "DJF 2024/25", "JJA": "JJA 2024"}


def label(experiment):
    """Display label of an experiment."""
    return LABELS[experiment]


def colour(experiment, figure):
    """Colour of ``experiment`` in ``figure`` (e.g. ``'fig02'``).

    Raises ``KeyError`` for figures that do not colour by experiment
    (see :data:`FIGURE_COLOURS`).  Fig 7 uses the default cycle for lead
    times, not experiments, so it is also absent.
    """
    return FIGURE_COLOURS[figure][experiment]
