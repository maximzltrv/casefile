"""Command line interface."""

import argparse
import errno
import os
import secrets
import sys
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from typing import TextIO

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
        _replace_file(target, page.encode())
    except OSError as error:
        return _fail(f"cannot write {target}: {error.strerror}")

    _print_line(f"Wrote {target}", sys.stdout)
    return 0


def _replace_file(target: Path, data: bytes) -> None:
    """Write a file atomically. A symlink is replaced, not followed."""
    # Replacing needs write access to the directory only, so respect the
    # protection of an existing file explicitly.
    if target.exists() and not target.is_symlink() and not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
    # Not tempfile: its files are readable by the owner only, and the page keeps
    # the mode of the temporary file.
    temporary = target.with_name(f".{target.name}.{secrets.token_hex(8)}.tmp")
    # Outside the try block: if the path exists, the file is not ours to delete.
    file = temporary.open("xb")
    try:
        with file:
            file.write(data)
        os.replace(temporary, target)
    except BaseException:
        # A failed cleanup must not hide the original error.
        with suppress(OSError):
            temporary.unlink()
        raise


def _fail(message: str) -> int:
    _print_line(f"casefile: error: {message}", sys.stderr)
    return 1


def _print_line(message: str, stream: TextIO | None) -> None:
    """Print a line without ever failing: the exit code reports the result."""
    # Python sets a standard stream to None if its descriptor is closed.
    if stream is None:
        return
    encoding = stream.encoding or "utf-8"
    text = message.encode(encoding, "backslashreplace").decode(encoding)
    try:
        # Without the flush, a closed pipe fails only at interpreter exit.
        print(text, file=stream, flush=True)
    except OSError:
        # The text stays in the buffer. Close the stream, or the interpreter
        # flushes it again at exit, fails and changes the exit code to 120.
        with suppress(OSError):
            stream.close()
