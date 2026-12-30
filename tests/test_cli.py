import errno
import io
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from casefile.cli import main
from casefile.loader import load_quest
from casefile.model import OrderWidget
from support import EXAMPLE, parse_page

SECRET = "тайна"
ENTRY_POINT = "import sys; from casefile.cli import main; sys.exit(main())"


def test_build_example(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], run_app: Callable[..., Any]
) -> None:
    out = tmp_path / "new" / "site"

    assert main(["build", str(EXAMPLE), "--out", str(out)]) == 0

    target = out / "index.html"
    assert capsys.readouterr() == (f"Wrote {target}\n", "")
    assert list(out.iterdir()) == [target]
    page = parse_page(target.read_text(encoding="utf-8"))
    assert page.payload["kdf"]["iterations"] == 600_000
    quest = load_quest(EXAMPLE)
    answers = [puzzle.answer for puzzle in quest.puzzles]

    def open_stages(answers: list[str]) -> Any:
        attempts = [answers[:count] for count in range(1, len(answers) + 1)]
        return run_app("decrypt", script=page.script, payload=page.payload, attempts=attempts)

    # Every build shuffles the items again, so this order comes from the page.
    order = quest.puzzles[4]
    assert isinstance(order.widget, OrderWidget)
    correct = [order.widget.items[int(number) - 1] for number in order.answer.split()]
    shown = open_stages(answers[:4])[-1]["widget"]["items"]
    answers[4] = " ".join(str(shown.index(item) + 1) for item in correct)

    assert [result["text"] for result in open_stages(answers)] == [
        *(puzzle.text for puzzle in quest.puzzles[1:]),
        quest.final.text,
    ]


def test_build_overwrites_index_only(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("old")
    (tmp_path / "other.txt").write_text("keep")

    assert main(["build", str(EXAMPLE), "--out", str(tmp_path)]) == 0

    assert (tmp_path / "index.html").read_bytes().startswith(b"<!DOCTYPE html>")
    assert (tmp_path / "other.txt").read_text() == "keep"


def test_symlink_is_replaced_and_not_followed(tmp_path: Path) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    out = tmp_path / "out"
    out.mkdir()
    target = out / "index.html"
    target.symlink_to(victim)

    assert main(["build", str(EXAMPLE), "--out", str(out)]) == 0

    assert victim.read_text() == "keep"
    assert not target.is_symlink()
    assert target.read_bytes().startswith(b"<!DOCTYPE html>")


def test_failed_write_keeps_the_old_page_and_no_temporary_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "index.html"
    target.write_text("old")
    seen: list[Path] = []

    def fail(source: Path, destination: Path) -> None:
        assert source.read_bytes().startswith(b"<!DOCTYPE html>")
        assert destination == target
        seen.append(source)
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr("casefile.cli.os.replace", fail)

    assert main(["build", str(EXAMPLE), "--out", str(tmp_path)]) == 1

    assert capsys.readouterr() == (
        "",
        f"casefile: error: cannot write {target}: No space left on device\n",
    )
    assert [path.parent for path in seen] == [tmp_path]
    assert list(tmp_path.iterdir()) == [target]
    assert target.read_text() == "old"


@pytest.mark.parametrize("kind", ["file", "symlink"])
def test_existing_file_at_the_temporary_path_is_not_deleted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    monkeypatch.setattr("casefile.cli.secrets.token_hex", lambda size: "known")
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    out = tmp_path / "out"
    out.mkdir()
    planted = out / ".index.html.known.tmp"
    if kind == "file":
        planted.write_text("keep")
    else:
        planted.symlink_to(victim)

    assert main(["build", str(EXAMPLE), "--out", str(out)]) == 1

    target = out / "index.html"
    assert capsys.readouterr() == ("", f"casefile: error: cannot write {target}: File exists\n")
    assert list(out.iterdir()) == [planted]
    assert planted.is_symlink() == (kind == "symlink")
    assert planted.read_text() == victim.read_text() == "keep"


def test_failed_cleanup_does_not_hide_the_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_replace(source: Path, destination: Path) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    def fail_unlink(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr("casefile.cli.os.replace", fail_replace)
    monkeypatch.setattr(Path, "unlink", fail_unlink)

    assert main(["build", str(EXAMPLE), "--out", str(tmp_path)]) == 1

    assert capsys.readouterr().err.endswith(": No space left on device\n")


def test_no_cleanup_after_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_unlink(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(Path, "unlink", fail_unlink)

    assert main(["build", str(EXAMPLE), "--out", str(tmp_path)]) == 0


def run_with_broken_pipe(stream: str, *args: str) -> tuple[int, str]:
    """Run the command with one output stream on a pipe that nobody reads.

    Returns the exit code and the content of the other output stream.
    """
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        result = subprocess.run(
            [sys.executable, "-c", ENTRY_POINT, *args],
            stdout=write_end if stream == "stdout" else subprocess.PIPE,
            stderr=write_end if stream == "stderr" else subprocess.PIPE,
            encoding="utf-8",
            timeout=60,
        )
    finally:
        os.close(write_end)
    return result.returncode, result.stderr if stream == "stdout" else result.stdout


def test_success_with_broken_stdout_pipe(tmp_path: Path) -> None:
    result = run_with_broken_pipe("stdout", "build", str(EXAMPLE), "--out", str(tmp_path))

    assert result == (0, "")
    assert (tmp_path / "index.html").is_file()


def test_error_with_broken_stderr_pipe(tmp_path: Path) -> None:
    result = run_with_broken_pipe("stderr", "build", str(tmp_path / "missing.toml"))

    assert result == (1, "")


def test_error_with_closed_stderr_stays_out_of_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stderr", None)

    assert main(["build", str(tmp_path / "missing.toml")]) == 1

    assert capsys.readouterr().out == ""


def test_page_has_the_usual_file_mode(tmp_path: Path) -> None:
    ordinary = tmp_path / "ordinary"
    ordinary.touch()

    assert main(["build", str(EXAMPLE), "--out", str(tmp_path)]) == 0

    assert (tmp_path / "index.html").stat().st_mode == ordinary.stat().st_mode


def test_success_line_escapes_what_stdout_cannot_encode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    buffer = io.BytesIO()
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(buffer, encoding="ascii", newline=""))
    out = tmp_path / "я"

    assert main(["build", str(EXAMPLE), "--out", str(out)]) == 0

    sys.stdout.flush()
    assert buffer.getvalue().decode("ascii") == f"Wrote {tmp_path}/\\u044f/index.html\n"


def test_default_output_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["build", str(EXAMPLE)]) == 0

    assert (tmp_path / "docs" / "index.html").is_file()


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (f'title = "{SECRET}', "not a valid TOML file (at end of document)"),
        (f'title = "{SECRET}"', "quest: at least one [[puzzle]] table is required"),
    ],
)
def test_invalid_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str, message: str
) -> None:
    source = tmp_path / "quest.toml"
    source.write_text(content, encoding="utf-8")
    out = tmp_path / "out"

    assert main(["build", str(source), "--out", str(out)]) == 1

    assert capsys.readouterr() == ("", f"casefile: error: {source}: {message}\n")
    assert not out.exists()


def test_unreadable_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "missing.toml"

    assert main(["build", str(source), "--out", str(tmp_path / "out")]) == 1

    assert capsys.readouterr() == (
        "",
        f"casefile: error: cannot read {source}: No such file or directory\n",
    )


def test_unwritable_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "file"
    out.write_text("not a directory")

    assert main(["build", str(EXAMPLE), "--out", str(out)]) == 1

    stdout, stderr = capsys.readouterr()
    assert stdout == ""
    assert stderr.startswith(f"casefile: error: cannot write {out / 'index.html'}: ")
    assert stderr.count("\n") == 1


def test_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        main([])

    assert caught.value.code == 2
    assert "COMMAND" in capsys.readouterr().err
