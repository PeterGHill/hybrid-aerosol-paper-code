#!/usr/bin/env python3
"""Compare a new figure with a reference figure.

Usage:  compare_figures.py REF.png NEW.png OUT.png

Writes OUT.png with three panels side by side: reference | new | absolute
difference (white = identical, dark = different).  If NEW has a different
pixel size from REF it is resized to the size of REF (and this is reported).
Prints both image sizes and the normalised mean absolute pixel difference
(0 = identical, 1 = black vs white everywhere), averaged over R, G and B.
Transparent pixels are composited on white first.

Exit status: 0 on success (whatever the difference), 2 on bad input.
"""

import argparse
import sys

import numpy as np
from PIL import Image


def load_rgb(path):
    """Open an image as an RGB image, compositing transparency on white."""
    img = Image.open(path)
    img.load()
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    return img.convert("RGB")


def compare(ref_path, new_path, out_path):
    """Return (mean_abs_diff_normalised, ref_size, new_size, resized)."""
    ref = load_rgb(ref_path)
    new = load_rgb(new_path)
    ref_size, new_size = ref.size, new.size
    resized = new_size != ref_size
    if resized:
        new = new.resize(ref_size, Image.Resampling.LANCZOS)

    ref_arr = np.asarray(ref, dtype=np.int16)
    new_arr = np.asarray(new, dtype=np.int16)
    diff = np.abs(ref_arr - new_arr)
    score = float(diff.mean() / 255.0)

    diff_img = Image.fromarray((255 - diff).astype(np.uint8), mode="RGB")

    gap = 10
    width, height = ref_size
    canvas = Image.new("RGB", (3 * width + 2 * gap, height), (128, 128, 128))
    canvas.paste(ref, (0, 0))
    canvas.paste(new, (width + gap, 0))
    canvas.paste(diff_img, (2 * (width + gap), 0))
    canvas.save(out_path)
    return score, ref_size, new_size, resized


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("ref", help="reference image (e.g. the paper figure)")
    parser.add_argument("new", help="newly generated image")
    parser.add_argument("out", help="output image (side by side + difference)")
    args = parser.parse_args(argv)

    try:
        score, ref_size, new_size, resized = compare(args.ref, args.new, args.out)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"reference size: {ref_size[0]} x {ref_size[1]} px  ({args.ref})")
    print(f"new size:       {new_size[0]} x {new_size[1]} px  ({args.new})")
    if resized:
        print(f"NOTE: sizes differ; new image was resized to {ref_size[0]} x "
              f"{ref_size[1]} px (Lanczos) before comparing.")
    print(f"normalised mean absolute pixel difference: {score:.6f}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
