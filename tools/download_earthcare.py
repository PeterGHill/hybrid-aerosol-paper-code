#!/usr/bin/env python3
"""List, check and download the ESA EarthCARE files used by the figures.

Data provided by the European Space Agency (ESA).

The EarthCARE observations are *not* part of the archived figure data: ESA
terms apply and the files are large.  This tool names the exact ESA product
files (baseline BA, frame 01242D, 16 August 2024) and fetches them with *your
own* ESA account.

Where the data come from
------------------------
ESA EarthCARE data are served by the ESA MAAP (Multi-Mission Algorithm and
Analysis Platform), which replaced the older OADS service:

* Catalogue (STAC API, public, no account needed):
  https://catalog.maap.eo.esa.int/catalogue/  -- collection
  ``EarthCAREL1Validated_MAAP`` (Level 1) and ``EarthCAREL2Validated_MAAP``
  (Level 2); the item id of a product is its file name without extension.
* Download of the ``.h5`` file (``enclosure_h5`` asset of the item) needs a
  Bearer access token.  The token is obtained from your *offline token* (valid 90
  days) with the public ESA identity service
  https://iam.maap.eo.esa.int/realms/esa-maap/protocol/openid-connect/token
  (``grant_type=refresh_token``).
* Documentation: https://portal.maap.eo.esa.int/ini/kb/books/collaborative-environment-pal/page/earthcare-maap
  and the example https://catalog.maap.eo.esa.int/doc/examples/ESAMAAP_ecdataaccess.html
  ; data offer: https://earth.esa.int/eogateway/missions/earthcare/data

How to get the credentials (once, free)
---------------------------------------
1. Create an ESA "EO Sign In" account (https://eoiam-idp.eo.esa.int/).
2. Open https://portal.maap.eo.esa.int/ini/services/auth/token/90dToken.php and
   request a 90-day offline token.
3. The ESA page lists three values: ``CLIENT_ID``, ``CLIENT_SECRET`` (the same
   public value for every user, printed on that page) and ``OFFLINE_TOKEN``
   (yours).  Give them to this tool in one of three ways, never in the code:

   * a text file in ESA's format (``CLIENT_ID=...`` one per line) outside the
     repository, passed as ``--credentials-file FILE``;
   * the environment variables ``ESA_MAAP_CLIENT_ID``, ``ESA_MAAP_CLIENT_SECRET``,
     ``ESA_MAAP_OFFLINE_TOKEN``;
   * typed at the prompt (not echoed).

The values are read at run time, kept in memory only, never written to disk or
printed, and only sent to the two ESA hosts named above.

Usage
-----
    python tools/download_earthcare.py --list              # file names only (offline)
    python tools/download_earthcare.py --dry-run           # ask the public catalogue, no credentials
    python tools/download_earthcare.py --check DIR         # compare folder DIR with the list
    python tools/download_earthcare.py --output-dir DIR    # download (asks for credentials)

``--figures fig05 fig06`` restricts the list to the files of those figures.
The figure scripts take the folder with ``--earthcare-dir DIR``; the downloaded
files are stored flat in DIR under their ESA names (``<name>.h5``).

To add a product for another figure, append a row to :data:`FILES` (the file name
is the ESA product name; the catalogue lookup of ``--dry-run`` fills in the size,
which you then copy into the row).
"""

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CATALOGUE = "https://catalog.maap.eo.esa.int/catalogue"
TOKEN_URL = "https://iam.maap.eo.esa.int/realms/esa-maap/protocol/openid-connect/token"
#: hosts that may receive the access token
TRUSTED_HOSTS = ("catalog.maap.eo.esa.int", "iam.maap.eo.esa.int")
ACKNOWLEDGEMENT = "Data provided by the European Space Agency (ESA)."
FRAME = "01242D"
BASELINE = "BA"
USER_AGENT = "hybaer-download-earthcare/1.0"

#: ESA collections and DOIs per product type
PRODUCTS = {
    "ATL_EBD_2A": dict(collection="EarthCAREL2Validated_MAAP",
                       doi="10.57780/eca-4644a1f",
                       title="ATLID Level 2a extinction, backscatter and depolarisation (A-EBD)"),
    "AC__TC__2B": dict(collection="EarthCAREL2Validated_MAAP",
                       doi="10.57780/eca-7ba3052",
                       title="ATLID-CPR synergetic target classification (AC-TC)"),
    "MSI_RGR_1C": dict(collection="EarthCAREL1Validated_MAAP",
                       doi="10.57780/eca-98d4cf5",
                       title="MSI Level 1c regridded radiances"),
    # Fig 10 (BBR effective solar flux):
    "ALL_DF__2B": dict(collection="EarthCAREL2Validated_MAAP",
                       doi="10.57780/eca-a0c3492",
                       title="ATLID BBR CPR MSI DF Level 2B (ALL-DF; BBR effective fluxes)"),
}

#: The files read by the figures.  ``size`` = bytes of the ``.h5`` file as listed
#: by the ESA catalogue (checked by ``--dry-run`` and ``--check``).  ``figures`` names the
#: figure scripts that read the file: Figs 5-8 read the A-EBD extinction and the AC-TC
#: classification (``preprocess.earthcare_obs.frame_observations``), Fig 6 also the MSI
#: image, Fig 10 the BBR fluxes; Fig 9 reads no ESA file.
FILES = [
    dict(name="ECA_EXBA_ATL_EBD_2A_20240816T190326Z_20250721T104840Z_01242D",
         product="ATL_EBD_2A", size=75067752, figures=("fig05", "fig06", "fig07", "fig08")),
    dict(name="ECA_EXBA_AC__TC__2B_20240816T190326Z_20250723T080930Z_01242D",
         product="AC__TC__2B", size=1590062, figures=("fig05", "fig06", "fig07", "fig08")),
    dict(name="ECA_EXBA_MSI_RGR_1C_20240816T190326Z_20250620T171015Z_01242D",
         product="MSI_RGR_1C", size=205042726, figures=("fig06",)),
    dict(name="ECA_EXBA_ALL_DF__2B_20240816T190326Z_20250806T182120Z_01242D",
         product="ALL_DF__2B", size=845101, figures=("fig10",)),
]


# ------------------------------------------------------------------ helpers
def selected_files(figures=None):
    """Rows of :data:`FILES` used by any of ``figures`` (all if empty)."""
    if not figures:
        return list(FILES)
    return [row for row in FILES if set(row["figures"]) & set(figures)]


def file_name(row):
    return row["name"] + ".h5"


def item_url(row):
    collection = PRODUCTS[row["product"]]["collection"]
    return f"{CATALOGUE}/collections/{collection}/items/{row['name']}"


def collection_publications(collection, timeout=60):
    """DOIs ``{doi: citation}`` listed in the public ESA catalogue entry of a collection."""
    url = f"{CATALOGUE}/collections/{collection}"
    with _OPENER.open(_request(url), timeout=timeout) as resp:
        return {p["doi"]: p.get("citation", "") for p in json.load(resp).get("sci:publications", [])}


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but never send the token to a host that is not trusted."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = urllib.parse.urlparse(newurl).hostname
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and host not in TRUSTED_HOSTS:
            new.remove_header("Authorization")
        return new


_OPENER = urllib.request.build_opener(_SafeRedirect)


def _request(url, token=None, data=None):
    headers = {"User-Agent": USER_AGENT}
    if token:
        if urllib.parse.urlparse(url).hostname not in TRUSTED_HOSTS:
            raise ValueError("refusing to send credentials to " + url)
        headers["Authorization"] = "Bearer " + token
    return urllib.request.Request(url, data=data, headers=headers)


def catalogue_item(row, timeout=60, attempts=3):
    """Public STAC item (dict) of a file, from the ESA catalogue (retries on time-out)."""
    for attempt in range(attempts):
        try:
            with _OPENER.open(_request(item_url(row)), timeout=timeout) as resp:
                return json.load(resp)
        except (TimeoutError, urllib.error.URLError):
            if attempt == attempts - 1:
                raise


# --------------------------------------------------------------- credentials
def _read_credentials_file(path):
    values = {}
    for line in Path(path).expanduser().read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def get_credentials(credentials_file=None):
    """Return ``(client_id, client_secret, offline_token)`` (never printed or stored)."""
    from_file = _read_credentials_file(credentials_file) if credentials_file else {}
    out = []
    for key, secret in (("CLIENT_ID", False), ("CLIENT_SECRET", True), ("OFFLINE_TOKEN", True)):
        value = os.environ.get("ESA_MAAP_" + key) or from_file.get(key)
        if not value:
            prompt = f"ESA MAAP {key}: "
            value = getpass.getpass(prompt) if secret else input(prompt)
        out.append(value.strip())
    return tuple(out)


def get_access_token(client_id, client_secret, offline_token, timeout=60):
    """Exchange the offline token for a short-lived access token."""
    body = urllib.parse.urlencode({
        "client_id": client_id, "client_secret": client_secret,
        "grant_type": "refresh_token", "refresh_token": offline_token,
        "scope": "offline_access openid"}).encode()
    try:
        with _OPENER.open(_request(TOKEN_URL, data=body), timeout=timeout) as resp:
            token = json.load(resp).get("access_token")
    except urllib.error.HTTPError as exc:   # do not echo the response body
        raise SystemExit(f"ESA token request failed (HTTP {exc.code}); check the offline "
                         "token (valid 90 days) and the client id/secret.") from None
    if not token:
        raise SystemExit("ESA token request returned no access token.")
    return token


# ----------------------------------------------------------------- actions
def do_list(rows):
    for row in rows:
        info = PRODUCTS[row["product"]]
        print(f"{file_name(row)}\n    product {row['product']} (baseline {BASELINE}, frame {FRAME}), "
              f"{row['size']} bytes, DOI {info['doi']}, figures {', '.join(row['figures'])}")
    print(ACKNOWLEDGEMENT)
    return 0


def do_dry_run(rows):
    """Look every file up in the public ESA catalogue (no credentials, nothing downloaded)."""
    bad = 0
    for row in rows:
        info = PRODUCTS[row["product"]]
        print(file_name(row))
        print(f"    catalogue item : {item_url(row)}")
        try:
            item = catalogue_item(row)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"    NOT CHECKED    : catalogue not reachable ({exc})")
            bad += 1
            continue
        asset = item.get("assets", {}).get("enclosure_h5", {})
        size = asset.get("file:size")
        doi = item.get("properties", {}).get("sci:doi")
        doi_source = "item"
        if doi is None:     # some items carry no DOI: use the collection's list of product DOIs (version BA)
            try:
                listed = collection_publications(info["collection"])
            except (urllib.error.URLError, OSError, ValueError):
                listed = {}
            if info["doi"] in listed and f"(version {BASELINE})" in listed[info["doi"]]:
                doi, doi_source = info["doi"], "collection list, version " + BASELINE
        problems = []
        if size != row["size"]:
            problems.append(f"size {size} != listed {row['size']}")
        if doi != info["doi"]:
            problems.append(f"DOI {doi} != listed {info['doi']}")
        print(f"    download URL   : {asset.get('href')}")
        print(f"    size / DOI     : {size} bytes / {doi} ({doi_source})")
        print("    status         : " + ("OK (name, size and DOI agree with the list)"
                                        if not problems else "MISMATCH: " + "; ".join(problems)))
        bad += bool(problems)
    print(ACKNOWLEDGEMENT)
    return 1 if bad else 0


def do_check(rows, folder):
    """Compare ``folder`` with the list: every listed file present with the right size, nothing else."""
    folder = Path(folder)
    present = {p.name: p for p in folder.iterdir()} if folder.is_dir() else {}
    bad = 0
    for row in rows:
        path = present.pop(file_name(row), None)
        if path is None:
            print(f"MISSING  {file_name(row)}")
            bad += 1
        elif path.is_symlink() or path.stat().st_size != row["size"]:
            print(f"BAD      {file_name(row)}: " + ("is a symbolic link" if path.is_symlink()
                  else f"size {path.stat().st_size} != {row['size']}"))
            bad += 1
        else:
            print(f"OK       {file_name(row)}  ({row['size']} bytes)")
    for name in sorted(present):
        print(f"EXTRA    {name}")
        bad += 1
    print(f"{folder}: " + ("exactly the listed files" if not bad else f"{bad} problem(s)"))
    return 1 if bad else 0


def do_download(rows, folder, credentials_file=None):
    folder = Path(folder)
    data_env = os.environ.get("HYBAER_DATA_DIR")
    if data_env and (folder.resolve() == Path(data_env).resolve()
                     or Path(data_env).resolve() in folder.resolve().parents):
        raise SystemExit("Refusing to write ESA data into the archived figure-data folder "
                         "(HYBAER_DATA_DIR). Choose another --output-dir.")
    todo = [row for row in rows
            if not (folder / file_name(row)).is_file()
            or (folder / file_name(row)).stat().st_size != row["size"]]
    if not todo:
        print("All files are already present.")
        return do_check(rows, folder) if folder.is_dir() else 0
    folder.mkdir(parents=True, exist_ok=True)
    token = get_access_token(*get_credentials(credentials_file))
    for row in todo:
        target = folder / file_name(row)
        part = target.with_name(target.name + ".part")
        href = catalogue_item(row)["assets"]["enclosure_h5"]["href"]
        print(f"downloading {file_name(row)} ({row['size']} bytes) ...", flush=True)
        try:
            with _OPENER.open(_request(href, token=token), timeout=120) as resp, open(part, "wb") as out:
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
        except urllib.error.HTTPError as exc:
            part.unlink(missing_ok=True)
            raise SystemExit(f"download failed (HTTP {exc.code}) for {file_name(row)}") from None
        if part.stat().st_size != row["size"]:
            size = part.stat().st_size
            part.unlink()
            raise SystemExit(f"{file_name(row)}: got {size} bytes, expected {row['size']}")
        part.replace(target)
    print(ACKNOWLEDGEMENT)
    return do_check(rows, folder)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true", help="print the file names (no network)")
    mode.add_argument("--dry-run", action="store_true",
                      help="look the files up in the public ESA catalogue; no credentials, no download")
    mode.add_argument("--check", metavar="DIR", help="compare DIR with the list (names and sizes)")
    mode.add_argument("--output-dir", metavar="DIR", help="download the files into DIR (asks for credentials)")
    parser.add_argument("--figures", nargs="+", metavar="figNN", help="only the files of these figures")
    parser.add_argument("--credentials-file", help="file with CLIENT_ID=, CLIENT_SECRET=, OFFLINE_TOKEN= lines")
    args = parser.parse_args(argv)
    rows = selected_files(args.figures)
    if not rows:
        parser.error("no listed file belongs to the requested figures (Fig 9 and Figs 1-4, 11-14 "
                     "read no ESA file)")
    if args.list:
        return do_list(rows)
    if args.dry_run:
        return do_dry_run(rows)
    if args.check:
        return do_check(rows, args.check)
    return do_download(rows, args.output_dir, args.credentials_file)


if __name__ == "__main__":
    sys.exit(main())
