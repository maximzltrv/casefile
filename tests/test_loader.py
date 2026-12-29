# ruff: noqa: RUF001 - Cyrillic test data
import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from casefile.loader import QuestError, load_quest, parse_quest
from casefile.model import CipherWidget, LockWidget, LogicWidget, MelodyWidget, OrderWidget
from support import EXAMPLE

SECRET = "тайна"

VALID: dict[str, Any] = {
    "title": SECRET,
    "puzzle": [
        {"title": SECRET, "text": SECRET, "answer": SECRET},
        {"title": SECRET, "text": SECRET, "answer": SECRET},
    ],
    "final": {"title": SECRET, "text": SECRET},
}


def test_load_example() -> None:
    quest = load_quest(EXAMPLE)

    assert quest.title == "Дело о новогоднем ключе"
    assert [type(puzzle.widget) for puzzle in quest.puzzles] == [
        CipherWidget,
        LogicWidget,
        LockWidget,
        MelodyWidget,
        OrderWidget,
        type(None),
    ]
    assert all(puzzle.hint for puzzle in quest.puzzles)
    assert len(quest.puzzles[-1].answer.split()) > 2
    assert quest.final.title == "Дело закрыто"


def test_one_puzzle_is_enough() -> None:
    data = VALID | {"puzzle": VALID["puzzle"][:1]}

    assert len(parse_quest(data).puzzles) == 1


def test_text_keeps_its_whitespace() -> None:
    data = VALID | {"title": " a\nb "}

    assert parse_quest(data).title == " a\nb "


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda q: q.pop("title"), "quest: 'title' must be a non-empty string"),
        (lambda q: q.update(title=1), "quest: 'title' must be a non-empty string"),
        (lambda q: q.update(title=""), "quest: 'title' must be a non-empty string"),
        (lambda q: q.update(title=" \n"), "quest: 'title' must be a non-empty string"),
        (lambda q: q.update({SECRET: 1}), "quest: unknown key; allowed keys: title, puzzle, final"),
        (lambda q: q.pop("puzzle"), "quest: at least one [[puzzle]] table is required"),
        (lambda q: q.update(puzzle=[]), "quest: at least one [[puzzle]] table is required"),
        (lambda q: q.update(puzzle={}), "quest: at least one [[puzzle]] table is required"),
        (lambda q: q["puzzle"].append(SECRET), "puzzle 3: a table is required"),
        (
            lambda q: q["puzzle"][1].update({SECRET: 1}),
            "puzzle 2: unknown key; allowed keys: title, text, kind, hint, answer,"
            " cipher, logic, lock, melody, order",
        ),
        (lambda q: q["puzzle"][1].pop("title"), "puzzle 2: 'title' must be a non-empty string"),
        (lambda q: q["puzzle"][1].pop("text"), "puzzle 2: 'text' must be a non-empty string"),
        (lambda q: q["puzzle"][1].pop("answer"), "puzzle 2: 'answer' must be a non-empty string"),
        (lambda q: q["puzzle"][1].update(hint=" "), "puzzle 2: 'hint' must be a non-empty string"),
        (lambda q: q["puzzle"][1].update(hint=1), "puzzle 2: 'hint' must be a non-empty string"),
        (lambda q: q.pop("final"), "final: a table is required"),
        (lambda q: q.update(final=SECRET), "final: a table is required"),
        (
            lambda q: q["final"].update(answer=SECRET),
            "final: unknown key; allowed keys: title, text",
        ),
        (lambda q: q["final"].pop("title"), "final: 'title' must be a non-empty string"),
        (lambda q: q["final"].pop("text"), "final: 'text' must be a non-empty string"),
    ],
)
def test_invalid_definition(change: Callable[[dict[str, Any]], object], message: str) -> None:
    data = copy.deepcopy(VALID)
    change(data)

    with pytest.raises(QuestError) as caught:
        parse_quest(data)

    assert str(caught.value) == message


def with_answer(answer: str) -> dict[str, Any]:
    data = copy.deepcopy(VALID)
    data["puzzle"][1]["answer"] = answer
    return data


@pytest.mark.parametrize(
    "answer",
    ["AZaz09", "АЯаяЁё", "  два   слова ", "кот cat", "42", "дом2 b2"],
)
def test_valid_answer_is_kept_as_written(answer: str) -> None:
    assert parse_quest(with_answer(answer)).puzzles[1].answer == answer


@pytest.mark.parametrize(
    "answer",
    [
        "тайна!",
        "кто-то",
        "два\tслова",
        "два\nслова",
        "тайна\n",
        "два\u00a0слова",
        "и\u0306од",
        "їжак",
        "ѐж",
        "café",
        "ﬁn",
        "\u212a",
        "５",
        "٣",
        "東",
        "!?",
        "@",
        "[",
        "`",
        "{",
        "/",
        ":",
        "\u040f",
        "\u0450",
    ],
)
def test_answer_with_other_characters_is_rejected(answer: str) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(with_answer(answer))

    assert str(caught.value) == (
        "puzzle 2: 'answer' can hold only Latin letters, Russian letters, digits 0-9 and spaces"
    )


@pytest.mark.parametrize("answer", ["cтол", "стoл", "два cлова", "Ёx", "a1б"])
def test_answer_with_mixed_alphabets_in_one_word_is_rejected(answer: str) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(with_answer(answer))

    assert str(caught.value) == "puzzle 2: 'answer' mixes Latin and Cyrillic letters in one word"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (f'title = "{SECRET}" {SECRET}'.encode(), "not a valid TOML file (at line 1, column 17)"),
        (f'title = """{SECRET}'.encode(), "not a valid TOML file (at end of document)"),
        (b'title = "\xff"', "not a valid TOML file"),
        (b"title = " + b"1" * 5000, "not a valid TOML file"),
        (b"title = " + b"[" * 5000 + b"]" * 5000, "not a valid TOML file"),
        (b"title = " + b"{a = " * 5000 + b"1" + b"}" * 5000, "not a valid TOML file"),
    ],
    ids=[
        "syntax",
        "unterminated",
        "encoding",
        "oversized-integer",
        "nested-arrays",
        "nested-inline-tables",
    ],
)
def test_invalid_toml(tmp_path: Path, content: bytes, message: str) -> None:
    path = tmp_path / "quest.toml"
    path.write_bytes(content)

    with pytest.raises(QuestError) as caught:
        load_quest(path)

    assert str(caught.value) == message
    assert caught.value.__suppress_context__


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_quest(tmp_path / "missing.toml")
