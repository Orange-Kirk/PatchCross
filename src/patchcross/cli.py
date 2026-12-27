"""Command-line interface for Git repositories containing pytest suites."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import __version__
from .engine import verify
from .report import TITLE, page, save, write
from .snapshots import InputError


def parser():
    cli = argparse.ArgumentParser(
        prog="patchcross", description="Compare a fix against original and proposed tests."
    )
    cli.add_argument("--version", action="version", version=f"patchcross {__version__}")
    sub = cli.add_subparsers(dest="subcommand", required=True)
    check = sub.add_parser("verify", help="Run trusted pytest code in four fresh Git snapshots")
    check.add_argument("--base", required=True, help="Branch or commit to find the merge base with")
    check.add_argument("--head", default="HEAD", help="Proposed revision (default HEAD)")
    check.add_argument("--repo", type=Path, default=Path("."), help="Target local Git repository")
    check.add_argument(
        "--tests", default="tests", help="Test directory to swap, relative to the repo root"
    )
    check.add_argument(
        "--select",
        action="append",
        default=[],
        metavar="PATH[::NODE]",
        help="Limit all four runs to this path or pytest node inside --tests. Repeatable.",
    )
    check.add_argument(
        "--out",
        type=Path,
        default=Path(".patchcross"),
        help="Report directory under the current directory",
    )
    check.add_argument(
        "--timeout", type=int, default=120, help="Seconds per cell per attempt (default 120)"
    )
    check.add_argument(
        "--repeat",
        type=int,
        choices=range(1, 11),
        default=1,
        help="Repeat each cell to reveal unstable outcomes",
    )
    check.add_argument(
        "--keep-logs",
        action="store_true",
        help="Keep potentially sensitive raw pytest logs locally",
    )
    check.add_argument(
        "--include-test-diff",
        action="store_true",
        help="Embed the test directory diff in local HTML and JSON. Review for private data first.",
    )
    check.add_argument(
        "--label", default="Patch review", help="Public display name for this report"
    )
    gallery = sub.add_parser(
        "gallery", help="Combine local report.json files into one offline HTML page"
    )
    gallery.add_argument("reports", nargs="+", type=Path)
    gallery.add_argument("--out", type=Path, default=Path("patchcross.html"))
    gallery.add_argument(
        "--lang", choices=("en", "zh"), default="en", help="Initial report language"
    )
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.subcommand == "gallery":
            if args.out.suffix.lower() != ".html" or ".git" in [
                p.casefold() for p in args.out.resolve().parts
            ]:
                raise InputError("Choose an HTML file outside .git.")
            if (
                args.out.exists()
                and "<title>PatchCross · Patch review</title>"
                not in args.out.read_text(encoding="utf-8")
            ):
                raise InputError("Refusing to overwrite an unrelated HTML file.")
            records = [json.loads(p.read_text(encoding="utf-8")) for p in args.reports]
            if not all(
                isinstance(r, dict) and r.get("schema") == 1 and r.get("verdict") in TITLE
                for r in records
            ):
                raise InputError("Expected PatchCross v1 reports.")
            args.out.parent.mkdir(parents=True, exist_ok=True)
            write(args.out, page(records, args.lang))
            print(args.out)
            return 0
        if args.timeout < 1:
            raise InputError("--timeout must be positive")
        args.out = args.out.absolute()
        if args.out.is_symlink() or ".git" in [p.casefold() for p in args.out.resolve().parts]:
            raise InputError("Choose a regular output directory outside .git.")
        manifest = args.out / "report.json"
        protected = [args.out / ("report." + ext) for ext in ("md", "html", "json")]
        if any(
            p.is_symlink() or p.exists() and (not p.is_file() or p.stat().st_nlink > 1)
            for p in protected
        ):
            raise InputError("Report files must be regular, unlinked files.")
        if any(p.exists() for p in protected):
            if not manifest.is_file():
                raise InputError("Report names already in use. Choose a fresh --out directory.")
            old = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(old, dict) or old.get("schema") != 1 or "patchcross" not in old:
                raise InputError("Output directory already contains unrelated files.")
        result = verify(args)
        result["label"] = args.label
        save(result, args.out)
        counts = result["counts"]
        print(f"PatchCross: {TITLE[result['verdict']]}")
        print(
            f"{counts.get('reproduced', 0)} fail -> pass | {counts.get('old_break', 0)} old tests broke | "
            f"{counts.get('hidden', 0)} hidden | {counts.get('uncertain', 0)} uncertain"
        )
        for name, cell in result["cells"].items():
            if cell["errors"]:
                print(name + ": " + ", ".join(cell["errors"]), file=sys.stderr)
        print(args.out / "report.html")
        return {"verified": 0, "inconclusive": 2}.get(result["verdict"], 1)
    except (InputError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"patchcross: {exc}", file=sys.stderr)
        return 2
