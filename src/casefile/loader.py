"""Read and validate a quest definition.

Error messages name the position of a problem and never the offending value:
the value can be quest text or an answer. This includes unknown key names,
because a misplaced quote can turn quest text into a key.
"""

import re
import tomllib
from collections.abc import Mapping
from pathlib import Path

from casefile.crypto import normalize_answer
from casefile.model import FinalMessage, Puzzle, Quest

_TOML_ERROR_POSITION = re.compile(r"\(at (line \d+, column \d+|end of document)\)$")


class QuestError(ValueError):
    """The quest definition is invalid."""


def load_quest(path: Path) -> Quest:
    """Load the quest definition from a TOML file.

    Raises:
        QuestError: The file is not valid TOML or not a valid quest.
        OSError: The file cannot be read.
    """
    with path.open("rb") as file:
        try:
            data = tomllib.load(file)
        # ValueError covers TOMLDecodeError, UnicodeDecodeError and oversized
        # integers. The original message can quote the file, so drop it.
        except ValueError as error:
            position = _TOML_ERROR_POSITION.search(str(error))
            suffix = f" (at {position[1]})" if position else ""
            raise QuestError(f"not a valid TOML file{suffix}") from None
    return parse_quest(data)


def parse_quest(data: Mapping[str, object]) -> Quest:
    """Validate parsed TOML data and convert it to a quest.

    Raises:
        QuestError: The data does not describe a valid quest.
    """
    _check_keys(data, ("title", "puzzle", "final"), "quest")
    title = _text(data, "title", "quest")

    puzzles = data.get("puzzle")
    if not isinstance(puzzles, list) or not puzzles:
        raise QuestError("quest: at least one [[puzzle]] table is required")

    return Quest(
        title=title,
        puzzles=tuple(
            _parse_puzzle(puzzle, f"puzzle {number}")
            for number, puzzle in enumerate(puzzles, start=1)
        ),
        final=_parse_final(data.get("final")),
    )


def _parse_puzzle(data: object, where: str) -> Puzzle:
    table = _table(data, ("title", "text", "answer"), where)
    puzzle = Puzzle(
        title=_text(table, "title", where),
        text=_text(table, "text", where),
        answer=_text(table, "answer", where),
    )
    if not normalize_answer(puzzle.answer):
        raise QuestError(f"{where}: 'answer' has no letters a-z, а-я or digits")  # noqa: RUF001
    return puzzle


def _parse_final(data: object) -> FinalMessage:
    table = _table(data, ("title", "text"), "final")
    return FinalMessage(title=_text(table, "title", "final"), text=_text(table, "text", "final"))


def _table(data: object, allowed: tuple[str, ...], where: str) -> Mapping[str, object]:
    if not isinstance(data, dict):
        raise QuestError(f"{where}: a table is required")
    _check_keys(data, allowed, where)
    return data


def _check_keys(table: Mapping[str, object], allowed: tuple[str, ...], where: str) -> None:
    if not table.keys() <= set(allowed):
        raise QuestError(f"{where}: unknown key; allowed keys: {', '.join(allowed)}")


def _text(table: Mapping[str, object], key: str, where: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value.strip():
        raise QuestError(f"{where}: '{key}' must be a non-empty string")
    return value
