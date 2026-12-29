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
