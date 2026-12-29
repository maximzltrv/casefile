"""Command line interface."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from casefile.loader import QuestError, load_quest
from casefile.site import render_page


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``casefile`` command and return its exit code."""
    args = _build_parser().parse_args(argv)
    return _build(args.quest, args.out)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="casefile", description="Build a static puzzle quest.")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")
    build = commands.add_parser("build", help="write the quest page")
    build.add_argument("quest", type=Path, metavar="QUEST", help="quest definition (TOML)")
    build.add_argument(
        "--out",
        type=Path,
        default=Path("docs"),
        metavar="DIR",
        help="output directory for index.html (default: %(default)s)",
    )
    return parser


def _build(source: Path, out: Path) -> int:
    try:
        quest = load_quest(source)
    except QuestError as error:
        return _fail(f"{source}: {error}")
    except OSError as error:
        return _fail(f"cannot read {source}: {error.strerror}")

    page = render_page(quest)
    target = out / "index.html"
    try:
        out.mkdir(parents=True, exist_ok=True)
        # Bytes, not text: newline translation would break the CSP hashes.
        target.write_bytes(page.encode())
    except OSError as error:
        return _fail(f"cannot write {target}: {error.strerror}")

    print(f"Wrote {target}")
    return 0


def _fail(message: str) -> int:
    print(f"casefile: error: {message}", file=sys.stderr)
    return 1
