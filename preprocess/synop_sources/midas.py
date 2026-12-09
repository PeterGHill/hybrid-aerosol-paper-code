"""Met Office MIDAS Open, UK radiation observations (OGL v3) - SKIPPED.

Dataset ``uk-radiation-obs`` (CEDA archive) is listed without login, but every data file
(``dap.ceda.ac.uk/badc/ukmo-midas-open/...``) redirects to the CEDA login page
(checked 2026-12-02, also for the station-metadata CSV).  The brief allows no accounts,
so this source is skipped and the UK stations stay unmatched.
"""

from .common import SourceResult

INFO = dict(
    key="midas",
    label="Met Office MIDAS Open",
    licence="Open Government Licence v3.0",
    attribution="Contains Met Office data (c) Crown copyright, MIDAS Open: UK Hourly Weather "
                "Observation Data, CEDA Archive",
    url="https://data.ceda.ac.uk/badc/ukmo-midas-open/data/uk-radiation-obs/",
)
CHECK_URL = ("https://dap.ceda.ac.uk/badc/ukmo-midas-open/data/uk-radiation-obs/dataset-version-202507/"
             "midas-open_uk-radiation-obs_dv-202507_station-metadata.csv")


def load(stations, dl):
    """Probe one file; skip (clearly) if it needs a login."""
    try:
        r = dl.session.head(CHECK_URL, timeout=60, allow_redirects=False)
    except Exception as exc:  # network problems: also a skip, not a failure of the run
        return SourceResult.skipped(INFO, f"CEDA not reachable ({exc})")
    if r.status_code in (301, 302, 303, 307, 308) and "login" in r.headers.get("Location", ""):
        return SourceResult.skipped(
            INFO, "needs a CEDA account (file download redirects to the CEDA login page): skipped")
    return SourceResult.skipped(
        INFO, f"single files are reachable (HTTP {r.status_code}) but this source is not implemented")
