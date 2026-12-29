import errno
import io
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from casefile.cli import main
from casefile.loader import load_quest
from support import EXAMPLE, parse_page

SECRET = "тайна"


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
    results = run_app(
        "decrypt",
        script=page.script,
        payload=page.payload,
        attempts=[answers[:count] for count in (1, 2, 3)],
    )
    assert [result["text"] for result in results] == [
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
