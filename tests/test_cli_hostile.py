"""The build command under hostile conditions."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from casefile.cli import main
from support import EXAMPLE

SECRET = "тайна"
PUZZLE = f'title = "{SECRET}"\n[[puzzle]]\ntitle = "{SECRET}"\ntext = "{SECRET}"\n'
ENTRY_POINT = "import sys; from casefile.cli import main; sys.exit(main())"


def run_with_ascii_output(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", ENTRY_POINT, *args],
        env=os.environ | {"PYTHONIOENCODING": "ascii"},
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )


@pytest.mark.parametrize("directory", ["site", "сайт"])
def test_success_with_ascii_output(tmp_path: Path, directory: str) -> None:
    out = tmp_path / directory

    result = run_with_ascii_output("build", str(EXAMPLE), "--out", str(out))

    assert (out / "index.html").is_file()
    assert "Traceback" not in result.stderr
    assert result.returncode == 0


def test_success_with_closed_stdout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Python sets sys.stdout to None when the shell closes it (">&-").
    monkeypatch.setattr("sys.stdout", None)

    assert main(["build", str(EXAMPLE), "--out", str(tmp_path)]) == 0


def test_error_with_ascii_output(tmp_path: Path) -> None:
    source = tmp_path / "квест.toml"

    result = run_with_ascii_output("build", str(source), "--out", str(tmp_path / "out"))

    assert result.returncode == 1
    assert result.stderr.startswith("casefile: error: cannot read ")
    assert result.stderr.count("\n") == 1


@pytest.mark.parametrize(
    "content",
    [
        f'title = ["{SECRET}"]',
        f'title = {{ {SECRET} = "{SECRET}" }}',
        f'title = {{ "{SECRET}" = "{SECRET}" }}',
        f'"{SECRET}" = "{SECRET}"',
        f'title = "{SECRET}"\ntitle = "{SECRET}"',
        f'title = "{SECRET}"\npuzzle = "{SECRET}"',
        f'title = "{SECRET}"\n[puzzle]\nanswer = "{SECRET}"',
        f"{PUZZLE}answer = 1234567",
        f'{PUZZLE}answer = ["{SECRET}"]',
        f'title = "\\q{SECRET}"',
        f'title = "{SECRET}\\ud800"',
        f'title = "{SECRET * 50_000}',
        f"title = {SECRET}",
    ],
)
def test_errors_do_not_quote_the_definition(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    source = tmp_path / "quest.toml"
    source.write_text(content, encoding="utf-8")

    assert main(["build", str(source), "--out", str(tmp_path / "out")]) == 1

    stdout, stderr = capsys.readouterr()
    assert stdout == ""
    assert stderr.startswith("casefile: error: ")
    assert stderr.count("\n") == 1
    assert SECRET not in stderr
    assert "1234567" not in stderr


def test_deeply_nested_definition(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "quest.toml"
    source.write_text("title = " + "[" * 5_000 + "]" * 5_000)

    assert main(["build", str(source), "--out", str(tmp_path / "out")]) == 1

    assert capsys.readouterr().err.count("\n") == 1


def test_directory_as_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["build", str(tmp_path), "--out", str(tmp_path / "out")]) == 1

    assert capsys.readouterr().err.startswith(f"casefile: error: cannot read {tmp_path}: ")


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs POSIX permissions, not root"
)
@pytest.mark.parametrize("read_only", ["directory", "file"])
def test_read_only_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], read_only: str
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    target = out / "index.html"
    if read_only == "file":
        target.write_text("old")
        target.chmod(0o444)
    else:
        out.chmod(0o555)

    try:
        assert main(["build", str(EXAMPLE), "--out", str(out)]) == 1
    finally:
        out.chmod(0o755)

    stdout, stderr = capsys.readouterr()
    assert stdout == ""
    assert stderr.startswith(f"casefile: error: cannot write {target}: ")
    assert stderr.count("\n") == 1
    if read_only == "file":
        assert target.read_text() == "old"
    else:
        assert not target.exists()


def test_index_is_a_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "index.html").mkdir()

    assert main(["build", str(EXAMPLE), "--out", str(tmp_path)]) == 1

    assert capsys.readouterr().err.startswith("casefile: error: cannot write ")


def test_interrupted_build_keeps_the_old_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(source: Path, destination: Path) -> None:
        raise KeyboardInterrupt

    target = tmp_path / "index.html"
    target.write_text("old")
    monkeypatch.setattr("casefile.cli.os.replace", interrupt)

    with pytest.raises(KeyboardInterrupt):
        main(["build", str(EXAMPLE), "--out", str(tmp_path)])

    assert list(tmp_path.iterdir()) == [target]
    assert target.read_text() == "old"


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX resource limits")
def test_partial_write_keeps_the_old_page(tmp_path: Path) -> None:
    # The limit stops the write in the middle, like a full disk.
    limit = "import resource; resource.setrlimit(resource.RLIMIT_FSIZE, (2048, 2048)); "
    target = tmp_path / "index.html"
    target.write_text("old")

    result = subprocess.run(
        [sys.executable, "-c", limit + ENTRY_POINT, "build", str(EXAMPLE), "--out", str(tmp_path)],
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )

    assert (result.returncode, result.stdout) == (1, "")
    assert result.stderr.startswith(f"casefile: error: cannot write {target}: ")
    assert result.stderr.count("\n") == 1
    assert list(tmp_path.iterdir()) == [target]
    assert target.read_text() == "old"


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell")
@pytest.mark.parametrize("redirection", [">&-", "2>&-", ">&- 2>&-", "<&- >&- 2>&-"])
@pytest.mark.parametrize(("source", "code"), [(str(EXAMPLE), 0), ("missing.toml", 1)])
def test_closed_descriptors_keep_the_exit_code(
    tmp_path: Path, redirection: str, source: str, code: int
) -> None:
    command = [sys.executable, "-c", ENTRY_POINT, "build", source, "--out", str(tmp_path)]

    result = subprocess.run(
        ["sh", "-c", f'"$@" {redirection}', "sh", *command],
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )

    assert result.returncode == code
    assert "Traceback" not in result.stderr
    assert "error" not in result.stdout
    assert (tmp_path / "index.html").is_file() == (code == 0)
