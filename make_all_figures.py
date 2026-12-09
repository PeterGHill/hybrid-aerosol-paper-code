#!/usr/bin/env python3
"""Make all 14 figures of the paper from the archived figure data and check their key numbers.

For every figure the script runs ``figures/figNN_*.py`` (which writes ``output/figNN_*.png`` and
``output/figNN_numbers.json``) and then ``tests/check_numbers.py figNN`` (which compares the numbers
with ``tests/expected/figNN.json``).  A 14-row summary is printed at the end.

Figures 5-8 and 10 also need ESA EarthCARE files (not part of the archived data; fetch them with
``tools/download_earthcare.py``).  Without ``--earthcare-dir`` these five figures are skipped with a
message and the exit status is non-zero.

Exit status: 0 if all 14 figures were made and every key number passed, else 1.
(2 for a wrong command line, e.g. a data folder that does not exist.)

Data provided by the European Space Agency (ESA) for the EarthCARE figures.

Usage:
    python make_all_figures.py --data-dir DIR --earthcare-dir DIR
    python make_all_figures.py --data-dir DIR --figures 1 2 9      # only some figures
The data folder can also be given by the environment variable HYBAER_DATA_DIR.
"""

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT))

from hybaer import paths  # noqa: E402  (offline map data, data and output folders)

#: (figure number, script, needs the ESA EarthCARE files)
FIGURES = [
    (1, "fig01_aod_maps.py", False),
    (2, "fig02_aeronet_timeseries.py", False),
    (3, "fig03_aeronet_leadtime.py", False),
    (4, "fig04_synop_ghi_error_map.py", False),
    (5, "fig05_earthcare_map.py", True),
    (6, "fig06_earthcare_cross_section.py", True),
    (7, "fig07_aod_comparison.py", True),
    (8, "fig08_extinction_profiles.py", True),
    (9, "fig09_species_aod.py", False),
    (10, "fig10_toa_flux.py", True),
    (11, "fig11_seasonal_mean_aod.py", False),
    (12, "fig12_aod_scores_vs_forecast_range.py", False),
    (13, "fig13_rmse_difference.py", False),
    (14, "fig14_seasonal_mean_difference.py", False),
]

#: result words of the summary table
OK, FAILED, SKIPPED, NOT_RUN = "ok", "FAILED", "SKIPPED", "-"


def run_logged(command, log_path, env):
    """Run ``command``; write stdout and stderr to ``log_path``.  Return (exit status, text)."""
    proc = subprocess.run(command, cwd=REPO_ROOT, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    log_path.write_text(proc.stdout)
    return proc.returncode, proc.stdout


def tail(text, n=8):
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return "\n".join("      " + line for line in lines[-n:])


def make_figure(number, script, needs_earthcare, data_dir, earthcare_dir, env, log_dir):
    """Make one figure and check its numbers.  Return a dict for the summary table."""
    tag = f"fig{number:02d}"
    row = dict(number=number, script=f"figures/{script}", figure=NOT_RUN, numbers=NOT_RUN,
               png="", seconds=0.0, note="")

    if needs_earthcare and earthcare_dir is None:
        row.update(figure=SKIPPED, note="needs --earthcare-dir")
        print(f"[{tag}] SKIPPED: needs the ESA EarthCARE files. Fetch them with "
              f"tools/download_earthcare.py and pass --earthcare-dir DIR.")
        return row

    # Remove results of an earlier run, so that old files can never pass for new ones.
    for old in paths.output_dir().glob(f"{tag}_*"):
        if old.is_file():
            old.unlink()

    command = [sys.executable, str(REPO_ROOT / "figures" / script), "--data-dir", str(data_dir)]
    if needs_earthcare:
        command += ["--earthcare-dir", str(earthcare_dir)]
    start = time.time()
    print(f"[{tag}] running figures/{script} ...", flush=True)
    status, text = run_logged(command, log_dir / f"{tag}.log", env)
    row["seconds"] = time.time() - start
    pngs = sorted(paths.output_dir().glob(f"{tag}_*.png"))
    if status != 0 or not pngs:
        row.update(figure=FAILED, note=f"script exit status {status}" if status else "no PNG written")
        print(f"[{tag}] FAILED ({row['note']}); log: {log_dir / (tag + '.log')}\n{tail(text)}")
        return row
    row.update(figure=OK, png=str(pngs[0].relative_to(REPO_ROOT)))

    status, text = run_logged([sys.executable, str(REPO_ROOT / "tests" / "check_numbers.py"), tag],
                              log_dir / f"{tag}_numbers.log", env)
    n_pass = len(re.findall(r"^PASS ", text, flags=re.MULTILINE))
    n_fail = len(re.findall(r"^FAIL ", text, flags=re.MULTILINE))
    row["numbers"] = f"{n_pass}/{n_pass + n_fail} pass"
    if status != 0 or n_fail or not n_pass:
        row["numbers"] = row["numbers"] if n_pass + n_fail else "FAILED"
        row["note"] = "key numbers differ" if n_fail else "check_numbers failed"
        row["numbers_ok"] = False
        print(f"[{tag}] key numbers FAILED; log: {log_dir / (tag + '_numbers.log')}\n"
              f"{tail(text, 12)}")
    else:
        row["numbers_ok"] = True
        print(f"[{tag}] {row['png']}; key numbers {row['numbers']} ({row['seconds']:.0f} s)")
    return row


def print_summary(rows):
    header = f"{'Fig':>3}  {'script':<48} {'figure':<8} {'key numbers':<14} {'time/s':>6}  note"
    print("\n" + header + "\n" + "-" * len(header))
    for r in rows:
        print(f"{r['number']:>3}  {r['script']:<48} {r['figure']:<8} {r['numbers']:<14} "
              f"{r['seconds']:>6.0f}  {r['note']}")
    print("-" * len(header))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog="Data provided by the European Space Agency (ESA) for the EarthCARE figures.")
    paths.add_data_dir_argument(parser)
    parser.add_argument("--earthcare-dir", type=Path, default=None,
                        help="folder with the ESA EarthCARE files (needed for Figs 5-8 and 10; "
                             "get them with tools/download_earthcare.py). Without it these five "
                             "figures are skipped and the exit status is non-zero.")
    parser.add_argument("--figures", type=int, nargs="+", metavar="N", default=None,
                        help="make only these figures (default: all 14)")
    args = parser.parse_args(argv)

    data_dir = paths.data_dir(args.data_dir)
    if not data_dir.is_dir():
        print(f"error: data folder {data_dir} does not exist. Download and unpack the Zenodo "
              f"data record and pass it with --data-dir DIR (or set HYBAER_DATA_DIR).",
              file=sys.stderr)
        return 2
    earthcare_dir = args.earthcare_dir
    if earthcare_dir is not None:
        earthcare_dir = earthcare_dir.expanduser().resolve()
        if not earthcare_dir.is_dir():
            print(f"warning: --earthcare-dir {earthcare_dir} is not a folder; "
                  f"EarthCARE figures are skipped.", file=sys.stderr)
            earthcare_dir = None
    wanted = set(args.figures) if args.figures else {f[0] for f in FIGURES}
    unknown = wanted - {f[0] for f in FIGURES}
    if unknown:
        print(f"error: unknown figure number(s) {sorted(unknown)} (1-14)", file=sys.stderr)
        return 2

    env = dict(os.environ)
    env.setdefault("MPLBACKEND", "Agg")
    log_dir = paths.output_path("logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    print(f"data folder:      {data_dir}")
    print(f"EarthCARE folder: {earthcare_dir if earthcare_dir else '(not given)'}")
    print(f"output folder:    {paths.output_dir()}\n")

    rows = [make_figure(n, script, needs_ec, data_dir, earthcare_dir, env, log_dir)
            for n, script, needs_ec in FIGURES if n in wanted]
    print_summary(rows)

    n_ok = sum(r["figure"] == OK and r.get("numbers_ok") for r in rows)
    n_skipped = sum(r["figure"] == SKIPPED for r in rows)
    n_failed = len(rows) - n_ok - n_skipped
    print(f"{n_ok} of {len(rows)} figures made with all key numbers passing; "
          f"{n_failed} failed; {n_skipped} skipped.")
    if n_skipped:
        print("Skipped figures need the ESA EarthCARE files: python tools/download_earthcare.py "
              "--output-dir DIR, then run again with --earthcare-dir DIR.")
    print("Logs: " + str(log_dir.relative_to(REPO_ROOT)) + "/")
    return 0 if n_ok == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
