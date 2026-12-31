# ruff: noqa: RUF001 - Cyrillic test data
import copy
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest

from casefile.loader import QuestError, load_quest, parse_quest
from casefile.model import (
    CipherWidget,
    EnvelopeWidget,
    LockWidget,
    LogicWidget,
    MelodyWidget,
    OrderWidget,
    Trip,
)
from support import EXAMPLE

SECRET = "тайна"
ANSWER_RULE = "'answer' can hold only Latin letters, Russian letters, digits 0-9 and spaces"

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
        EnvelopeWidget,
    ]
    assert all(puzzle.hint for puzzle in quest.puzzles)
    assert len(quest.puzzles[-1].answer.split()) > 2
    assert quest.final.title == "Дело закрыто"
    assert quest.final.label
    assert quest.final.signature
    assert quest.final.stamp == "star"
    assert quest.final.trip
    assert len(quest.final.trip.passengers) == 2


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
        (
            lambda q: q.update({SECRET: 1}),
            "quest: unknown key; allowed keys: title, puzzle, final, cast",
        ),
        (lambda q: q.pop("puzzle"), "quest: at least one [[puzzle]] table is required"),
        (lambda q: q.update(puzzle=[]), "quest: at least one [[puzzle]] table is required"),
        (lambda q: q.update(puzzle={}), "quest: at least one [[puzzle]] table is required"),
        (lambda q: q["puzzle"].append(SECRET), "puzzle 3: a table is required"),
        (
            lambda q: q["puzzle"][1].update({SECRET: 1}),
            "puzzle 2: unknown key; allowed keys: title, text, kind, hint, answer,"
            " cipher, logic, lock, melody, order, before, after",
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
            "final: unknown key; allowed keys: title, text, label, signature, stamp, trip",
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


# The optional keys of the final message.


def with_final(**keys: object) -> dict[str, Any]:
    return VALID | {"final": VALID["final"] | keys}


def test_final_message_without_optional_keys() -> None:
    final = parse_quest(VALID).final

    assert (final.label, final.signature, final.stamp) == (None, None, "star")


@pytest.mark.parametrize("stamp", ["star", "heart", "plane"])
def test_final_message_keeps_the_optional_keys_as_written(stamp: str) -> None:
    label, signature = "Ё" * 39 + " ", " " + "ё" * 59

    final = parse_quest(with_final(label=label, signature=signature, stamp=stamp)).final

    assert (final.label, final.signature, final.stamp) == (label, signature, stamp)


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        *(
            (key, value, f"'{key}' must be a non-empty string")
            for key in ("label", "signature")
            for value in ("", " \n", 1, [SECRET])
        ),
        ("label", SECRET * 8 + "a", "'label' can hold at most 40 characters"),
        ("signature", SECRET * 12 + "a", "'signature' can hold at most 60 characters"),
        *(
            ("stamp", value, "'stamp' must be one of: star, heart, plane")
            for value in (SECRET, "Star", "", 1, ["star"], {"star": 1})
        ),
    ],
)
def test_invalid_optional_key_of_the_final_message(key: str, value: object, message: str) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(with_final(**{key: value}))

    assert str(caught.value) == f"final: {message}"


# The trip.

TRIP: dict[str, Any] = {
    "year": 2027,
    "countries": ["Перу", "Япония"],
    "styles": ["Горы", "Пляж"],
    "origin": "Снежинск",
    "passengers": ["Лиса"],
}


def test_trip_keeps_its_values_as_written() -> None:
    trip = parse_quest(with_final(trip=TRIP)).final.trip

    assert trip == Trip(2027, ("Перу", "Япония"), ("Горы", "Пляж"), "Снежинск", ("Лиса",))
    assert parse_quest(VALID).final.trip is None


@pytest.mark.parametrize(
    "fields",
    [
        {"year": 2026},
        {"year": 2100},
        {"countries": [str(n) * 30 for n in range(6)], "styles": [str(n) * 40 for n in range(6)]},
        {"origin": "я" * 30, "passengers": ["я" * 30] * 2},
    ],
)
def test_trip_at_its_limits(fields: dict[str, object]) -> None:
    assert parse_quest(with_final(trip=TRIP | fields)).final.trip


YEAR_RULE = "'year' must be an integer from 2026 to 2100"


@pytest.mark.parametrize(
    ("key", "values", "message"),
    [
        ("year", (2025, 2101, 2027.0, "2027", True, None, [2027]), YEAR_RULE),
        *(
            (
                key,
                (SECRET, [], [SECRET], [SECRET] * 2, [SECRET, f" {SECRET}"], [SECRET, 1],
                 [SECRET, " "], [SECRET, "a" * (longest + 1)], list("абвгдеж")),
                f"'{key}' must be a list of 2 to 6 different non-empty strings"
                f" of at most {longest} characters",
            )
            for key, longest in (("countries", 30), ("styles", 40))
        ),
        ("origin", ("", " ", 1, [SECRET]), "'origin' must be a non-empty string"),
        ("origin", (SECRET * 6 + "a",), "'origin' can hold at most 30 characters"),
        (
            "passengers",
            (SECRET, [], [SECRET] * 3, [""], [1], [SECRET * 6 + "a"]),
            "'passengers' must be a list of 1 to 2 non-empty strings of at most 30 characters",
        ),
    ],
)  # fmt: skip
def test_invalid_trip_value(key: str, values: tuple[object, ...], message: str) -> None:
    for value in values:
        with pytest.raises(QuestError) as caught:
            parse_quest(with_final(trip=TRIP | {key: value}))

        assert str(caught.value) == f"final, trip: {message}"


@pytest.mark.parametrize("key", ["countries", "styles"])
@pytest.mark.parametrize("text", ["Свой вариант", " СВОЙ  вариант "])
def test_option_must_not_repeat_the_button_for_an_own_variant(key: str, text: str) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(with_final(trip=TRIP | {key: ["Горы", text]}))

    assert str(caught.value) == (
        f"final, trip: '{key}' must not hold 'Свой вариант': the page adds this button"
    )
    script = (files("casefile") / "templates" / "app.js").read_text(encoding="utf-8")
    assert '[...options, "Свой вариант"]' in script
    assert parse_quest(with_final(trip=TRIP | {key: ["Горы", "Свой вариант тура"]}))


@pytest.mark.parametrize("key", TRIP)
def test_every_trip_key_is_required(key: str) -> None:
    with pytest.raises(QuestError, match=f"^final, trip: '{key}' must be "):
        parse_quest(with_final(trip={k: v for k, v in TRIP.items() if k != key}))


def test_intro_at_its_limits() -> None:
    fields = {"intro_title": "я" * 40, "intro": "а\n\n" + "я" * 597}

    trip = parse_quest(with_final(trip=TRIP | fields)).final.trip

    assert trip
    assert (trip.intro_title, trip.intro) == (fields["intro_title"], fields["intro"])


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"intro_title": SECRET}, "'intro_title' and 'intro' must be used together"),
        ({"intro": SECRET}, "'intro_title' and 'intro' must be used together"),
        *(
            ({"intro_title": SECRET, "intro": SECRET} | {key: value}, f"'{key}' {rule}")
            for key, limit in (("intro_title", 40), ("intro", 600))
            for value, rule in (
                *((bad, "must be a non-empty string") for bad in ("", " \n", 1, [SECRET])),
                ("я" * (limit + 1), f"can hold at most {limit} characters"),
            )
        ),
    ],
)
def test_invalid_intro(fields: dict[str, object], message: str) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(with_final(trip=TRIP | fields))

    assert str(caught.value) == f"final, trip: {message}"


def test_trip_must_be_a_table_of_known_keys() -> None:
    with pytest.raises(QuestError, match=r"^final, trip: a table is required$"):
        parse_quest(with_final(trip=[SECRET]))
    with pytest.raises(QuestError) as caught:
        parse_quest(with_final(trip=TRIP | {SECRET: 1}))
    allowed = "year, countries, styles, origin, passengers, intro_title, intro"
    assert str(caught.value) == f"final, trip: unknown key; allowed keys: {allowed}"


# The envelope puzzle.

PHRASE = "якорь мармелад овраг кот"


def with_envelope(**keys: object) -> dict[str, Any]:
    """Return a quest whose second and last puzzle has the kind ``envelope``."""
    envelope = {"title": SECRET, "text": SECRET, "kind": "envelope", "answer": PHRASE} | keys
    return VALID | {"puzzle": [VALID["puzzle"][0], envelope]}


@pytest.mark.parametrize(
    "answer",
    [
        PHRASE,
        "  Ёлка  якорь 123 дом2 ещё ",
        "anchor Marmalade ravine telescope",
        "anchor 123 ravine cat2",
        # Digits belong to no script.
        "123 456 789 1011",
    ],
)
def test_envelope(answer: str) -> None:
    puzzle = parse_quest(with_envelope(answer=answer, hint=SECRET)).puzzles[1]

    assert isinstance(puzzle.widget, EnvelopeWidget)
    assert (puzzle.answer, puzzle.hint) == (answer, SECRET)


def test_envelope_can_be_the_only_puzzle() -> None:
    data = with_envelope()

    assert len(parse_quest(data | {"puzzle": data["puzzle"][1:]}).puzzles) == 1


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        *(
            (answer, "'answer' for kind 'envelope' must have at least 4 words")
            for answer in ("тайна", "якорь мармелад овраг", "якорь мармелад  овраг ", "да да да")
        ),
        *(
            (
                answer,
                "every word of 'answer' for kind 'envelope' must have at least 3 characters",
            )
            for answer in ("якорь мармелад овраг ёж", "а якорь мармелад овраг кот")
        ),
        *(
            (answer, "'answer' for kind 'envelope' must not repeat a word")
            for answer in ("кот якорь кот овраг", "Ёлка якорь елка овраг", "кот лес дом сад КОТ")
        ),
        *(
            (
                answer,
                "all words of 'answer' for kind 'envelope' must use one script, Latin or Cyrillic",
            )
            for answer in (
                "якорь мармелад овраг cat",
                # The last word is Latin and looks like a Cyrillic one.
                "якорь мармелад овраг poca",
                "anchor ravine telescope ёлка",
                "якорь 123 456 cat",
            )
        ),
        ("кто-то якорь мармелад овраг", ANSWER_RULE),
        (1, "'answer' must be a non-empty string"),
    ],
)
def test_invalid_envelope_answer(answer: object, message: str) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(with_envelope(answer=answer))

    assert str(caught.value) == f"puzzle 2: {message}"


def test_envelope_needs_an_answer() -> None:
    data = with_envelope()
    del data["puzzle"][1]["answer"]

    with pytest.raises(QuestError, match=r"^puzzle 2: 'answer' must be a non-empty string$"):
        parse_quest(data)


@pytest.mark.parametrize("kind", ["envelope", "text"])
@pytest.mark.parametrize("table", [{}, {SECRET: SECRET}, SECRET])
def test_envelope_has_no_parameter_table(kind: str, table: object) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(with_envelope(kind=kind, envelope=table))

    assert str(caught.value) == "puzzle 2: kind 'envelope' has no parameter table"


def test_envelope_must_be_the_last_puzzle() -> None:
    data = with_envelope()

    with pytest.raises(QuestError) as caught:
        parse_quest(data | {"puzzle": data["puzzle"][::-1]})

    assert str(caught.value) == "puzzle 1: kind 'envelope' is allowed only for the last puzzle"


def test_quest_has_at_most_one_envelope() -> None:
    data = with_envelope()

    with pytest.raises(QuestError) as caught:
        parse_quest(data | {"puzzle": data["puzzle"][1:] * 2})

    assert str(caught.value) == "quest: at most one puzzle can have kind 'envelope'"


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

    assert str(caught.value) == f"puzzle 2: {ANSWER_RULE}"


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
