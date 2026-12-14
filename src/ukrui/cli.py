"""Command line for the pipeline steps, so each Snakemake rule runs its step
in its own Python process (decided 2026-12-14): memory is freed after each
job, one failure does not stop the others, and cluster executors can run
any rule as a job.

    python -m ukrui.cli mask --lcm lcm_tiled_py.tif --codes 20 21 \\
        --layer built --output layers/masks_base/built_py.tif \\
        --run london_se_rui_2022 --commit abc123

Each subcommand maps its options onto one function in ukrui.pipeline.
Raster-writing steps take --run and --commit for the provenance tags.
"""

import argparse
import sys
from pathlib import Path

from ukrui import pipeline
from ukrui.outputs import provenance_tags


def _layer(text: str) -> tuple[str, str]:
    """NAME=PATH, as used by stack."""
    name, sep, path = text.partition("=")
    if not sep or not name or not path:
        raise argparse.ArgumentTypeError(f"expected NAME=PATH, got {text!r}")
    return name, path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m ukrui.cli", description="Run one pipeline step.")
    steps = parser.add_subparsers(dest="step", required=True)

    def step(name, help_text, tagged=True):
        sub = steps.add_parser(name, help=help_text)
        sub.add_argument("--output", type=Path, required=True)
        if tagged:
            sub.add_argument("--run", required=True, help="config run name, for the provenance tags")
            sub.add_argument("--commit", required=True, help="git commit, for the provenance tags")
        return sub

    sub = step("study-area", "dissolve and buffer the study area", tagged=False)
    sub.add_argument("--boundaries", type=Path, required=True)
    sub.add_argument("--buffer-m", type=float, required=True)

    sub = step("clip", "clip the source LCM to the buffered study area")
    sub.add_argument("--lcm", type=Path, required=True)
    sub.add_argument("--study-area", type=Path, required=True)
    sub.add_argument("--style-reference", type=Path)

    sub = step("zones", "select zones in the study area", tagged=False)
    sub.add_argument("--zones", type=Path, required=True)
    sub.add_argument("--id-field", required=True)
    sub.add_argument("--id-name", required=True)
    sub.add_argument("--study-area", type=Path, required=True)

    sub = step("mask", "one class mask")
    sub.add_argument("--lcm", type=Path, required=True)
    sub.add_argument("--codes", type=int, nargs="+", required=True)
    sub.add_argument("--layer", required=True)

    sub = step("stack", "stack single-layer files into a VRT")
    sub.add_argument("--layers", type=_layer, nargs="+", required=True, metavar="NAME=PATH")
    sub.add_argument("--style-reference", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> Path:
    """Run the step named in argv; returns the output path."""
    args = _parser().parse_args(argv)
    tags = provenance_tags(args.run, args.commit) if hasattr(args, "run") else None

    if args.step == "study-area":
        return pipeline.study_area_step(args.boundaries, args.buffer_m, args.output)
    if args.step == "clip":
        return pipeline.clip_step(args.lcm, args.study_area, args.output, tags, style_reference=args.style_reference)
    if args.step == "zones":
        return pipeline.zones_step(args.zones, args.id_field, args.id_name, args.study_area, args.output)
    if args.step == "mask":
        return pipeline.mask_step(args.lcm, args.codes, args.layer, args.output, tags)
    if args.step == "stack":
        return pipeline.stack_step(dict(args.layers), args.output, args.style_reference, tags)
    raise AssertionError(f"unhandled step {args.step}")  # argparse rejects unknown steps first


if __name__ == "__main__":
    main(sys.argv[1:])
