#!/usr/bin/env python3
"""Check the numbers quoted for a figure against expected values.

Usage:  check_numbers.py figNN [--output-dir DIR] [--expected-dir DIR]

Compares ``output/figNN_numbers.json`` (written by the figure script) with
``tests/expected/figNN.json``.  Expected-file format::

    {"name": {"value": 1.234,         # float, or a string
              "decimals": 2,          # compare after rounding to 2 decimals
              "source": "text"}}      # where the number comes from (paper text)

or, instead of "decimals", ``"rtol": 0.01`` (relative tolerance; numbers
are compared with ``abs(a - b) <= rtol * abs(expected)``).  String values
must match exactly; a numeric value without "decimals"/"rtol" must match
exactly.

Prints PASS or FAIL for every expected value.  Exit status is 1 if any value
FAILs or is missing from the output file (or either file is missing/invalid),
else 0.  Values in the output file that are not in the expected file are
listed as INFO and do not affect the exit status.
"""

import argparse
import json
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _raw(entry):
    """Value of an output entry: either a bare value or {"value": ...}."""
    if isinstance(entry, dict) and "value" in entry:
        return entry["value"]
    return entry


def compare_one(expected, actual):
    """Return (ok, description) for one expected entry and the actual value."""
    exp_val = expected["value"]
    if isinstance(exp_val, str) or not _is_number(exp_val):
        ok = actual == exp_val
        return ok, f"expected {exp_val!r}, got {actual!r}"
    if not _is_number(actual):
        return False, f"expected number {exp_val!r}, got {actual!r}"
    if math.isnan(exp_val) or math.isnan(actual):
        ok = math.isnan(exp_val) and math.isnan(actual)
        return ok, f"expected {exp_val}, got {actual}"
    if "decimals" in expected:
        d = int(expected["decimals"])
        ok = round(actual, d) == round(exp_val, d)
        return ok, (f"expected {round(exp_val, d)} (rounded to {d} dp), "
                    f"got {round(actual, d)} (raw {actual!r})")
    if "rtol" in expected:
        rtol = float(expected["rtol"])
        ok = abs(actual - exp_val) <= rtol * abs(exp_val)
        return ok, f"expected {exp_val} (rtol {rtol}), got {actual!r}"
    ok = actual == exp_val
    return ok, f"expected {exp_val} (exact), got {actual!r}"


def load_json(path, what):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"FAIL  {what} file not found: {path}")
    except json.JSONDecodeError as exc:
        print(f"FAIL  {what} file is not valid JSON ({path}): {exc}")
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("figure", help="figure id, e.g. fig09")
    parser.add_argument("--output-dir", default=REPO_ROOT / "output",
                        type=Path, help="folder with figNN_numbers.json "
                        "(default: <repo>/output)")
    parser.add_argument("--expected-dir", default=REPO_ROOT / "tests" / "expected",
                        type=Path, help="folder with figNN.json "
                        "(default: <repo>/tests/expected)")
    args = parser.parse_args(argv)

    expected = load_json(args.expected_dir / f"{args.figure}.json", "expected")
    actual = load_json(args.output_dir / f"{args.figure}_numbers.json", "output")
    if expected is None or actual is None:
        return 1
    if not expected:
        print("FAIL  expected file contains no values")
        return 1

    n_fail = 0
    for name, entry in expected.items():
        if "value" not in entry:
            print(f"FAIL  {name}: expected entry has no 'value'")
            n_fail += 1
            continue
        if name not in actual:
            print(f"FAIL  {name}: missing from output ({entry.get('source', '')})")
            n_fail += 1
            continue
        ok, text = compare_one(entry, _raw(actual[name]))
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {text}"
              + (f"  [{entry['source']}]" if "source" in entry else ""))
        n_fail += not ok

    for name in actual:
        if name not in expected:
            print(f"INFO  {name}: in output but not in expected file")

    n = len(expected)
    print(f"{args.figure}: {n - n_fail}/{n} passed" + ("" if not n_fail else f", {n_fail} FAILED"))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
