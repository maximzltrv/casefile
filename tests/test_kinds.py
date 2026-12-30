# ruff: noqa: RUF001 - Cyrillic test data
"""The puzzle kinds: validation, derived answers and what the page may hold."""

import copy
import json
from collections.abc import Callable
from dataclasses import asdict
from importlib.resources import files
from itertools import pairwise
from typing import Any

import pytest

from casefile.content import content_to_json
from casefile.crypto import normalize_answer
from casefile.kinds import holds_letters, shift_letters, shuffle_items
from casefile.loader import QuestError, load_quest, parse_quest
from casefile.model import (
    CipherWidget,
    EnvelopeWidget,
    LockWidget,
    LogicWidget,
    MelodyWidget,
    OrderWidget,
    Puzzle,
    Quest,
)
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Page, parse_page

RunApp = Callable[..., Any]
Change = Callable[[dict[str, Any]], object]

SECRET = "тайна"
SYMBOLS = [
    {"glyph": "❄️", "name": "Снежинка"},
    {"glyph": "⭐", "name": "звезда"},
    {"glyph": "🎄", "name": "Ёлка"},
]
ITEMS = ["Нарядить", "Зажечь", "Подарить", "Убрать"]
PARAMETERS: dict[str, dict[str, Any]] = {
    "cipher": {"message": "Ёлка у Zoo, 5!", "shift": 3},
    "logic": {"rows": ["Лиса", "Заяц"], "columns": ["Шарф", "Мёд"], "clues": ["Первая улика"]},
    "lock": {"symbols": SYMBOLS, "combination": ["звезда", "Ёлка", "Ёлка", "Снежинка"]},
    "melody": {"notes": ["соль", "до2", "до"]},
    "order": {"items": ITEMS},
}
DERIVED = {"lock", "melody", "order"}


def definition(*puzzles: dict[str, Any]) -> dict[str, Any]:
    return {"title": "т", "puzzle": list(puzzles), "final": {"title": "ф", "text": "ф"}}


def puzzle_table(kind: str, **parameters: Any) -> dict[str, Any]:
    """Return a valid puzzle of the kind with some parameters replaced."""
    table: dict[str, Any] = {"title": f"Загадка {kind}", "text": f"Текст {kind}", "kind": kind}
    if kind not in DERIVED:
        table["answer"] = f"ответ {kind}"
    if kind != "text":
        table[kind] = copy.deepcopy(PARAMETERS[kind]) | parameters
    return table


def parse(table: dict[str, Any]) -> Puzzle:
    return parse_quest(definition(table)).puzzles[0]


def error_of(table: dict[str, Any]) -> str:
    """Return the error for a quest with this table as the second puzzle."""
    with pytest.raises(QuestError) as caught:
        parse_quest(definition(puzzle_table("text"), table))
    return str(caught.value)


# Valid definitions.


def test_text_kind_is_the_default() -> None:
    explicit = puzzle_table("text")
    implicit = {key: value for key, value in explicit.items() if key != "kind"}

    for table in (explicit, implicit):
        puzzle = parse(table)
        assert (puzzle.widget, puzzle.hint, puzzle.answer) == (None, None, "ответ text")


def test_hint_is_kept_as_written() -> None:
    assert parse(puzzle_table("text") | {"hint": " a\nb "}).hint == " a\nb "


def test_cipher() -> None:
    puzzle = parse(puzzle_table("cipher"))

    assert isinstance(puzzle.widget, CipherWidget)
    assert puzzle.widget.ciphertext == "Ионг ц Crr, 5!"
    assert puzzle.answer == "ответ cipher"


def test_logic() -> None:
    puzzle = parse(puzzle_table("logic"))

    assert isinstance(puzzle.widget, LogicWidget)
    assert puzzle.widget.rows == ("Лиса", "Заяц")
    assert puzzle.widget.columns == ("Шарф", "Мёд")
    assert puzzle.widget.clues == ("Первая улика",)
    assert puzzle.answer == "ответ logic"


def test_lock() -> None:
    puzzle = parse(puzzle_table("lock"))

    assert isinstance(puzzle.widget, LockWidget)
    assert [asdict(symbol) for symbol in puzzle.widget.symbols] == SYMBOLS
    assert puzzle.widget.dials == 4
    assert normalize_answer(puzzle.answer) == "звезда елка елка снежинка"


@pytest.mark.parametrize(
    ("parameters", "labels"),
    [({}, tuple("12345678")), ({"labels": list("абвгдежз")}, tuple("абвгдежз"))],
)
def test_melody(parameters: dict[str, Any], labels: tuple[str, ...]) -> None:
    puzzle = parse(puzzle_table("melody", **parameters))

    assert isinstance(puzzle.widget, MelodyWidget)
    assert puzzle.widget.labels == labels
    assert puzzle.widget.length == 3
    assert puzzle.answer == "соль до2 до"


def test_order_answer_restores_the_written_order() -> None:
    puzzle = parse(puzzle_table("order"))

    assert isinstance(puzzle.widget, OrderWidget)
    shown = puzzle.widget.items
    assert [shown[int(number) - 1] for number in puzzle.answer.split()] == ITEMS


@pytest.mark.parametrize(
    ("kind", "parameters"),
    [
        ("cipher", {"shift": 1}),
        ("cipher", {"shift": 32}),
        ("cipher", {"message": "ёж", "shift": 26}),
        ("cipher", {"message": "ёж", "shift": -34}),
        ("cipher", {"message": "fox", "shift": 33}),
        ("cipher", {"message": "fox", "shift": 10**30}),
        ("logic", {"rows": list("абвгде"), "columns": ["а" * 24, "б"], "clues": ["а", "а"]}),
        ("lock", {"combination": ["Ёлка"] * 3}),
        ("lock", {"combination": ["Ёлка"] * 6}),
        (
            "lock",
            {"symbols": [{"glyph": g, "name": g} for g in "abcdefgh"], "combination": [*"abh"]},
        ),
        ("lock", {"combination": ["Снежинка", "Снежинка", "Ёлка"]}),
        *(
            ("lock", {"symbols": [*SYMBOLS, {"glyph": glyph, "name": "word"}]})
            for glyph in ("Щит", "123", "1\ufe0f\u20e3", "🎄" * 12)
        ),
        ("melody", {"notes": ["си"] * 16, "labels": ["а" * 4] * 8}),
        ("order", {"items": list("абв")}),
        ("order", {"items": list("абвгдежз")}),
    ],
)
def test_parameters_at_the_limits_are_valid(kind: str, parameters: dict[str, Any]) -> None:
    assert parse(puzzle_table(kind, **parameters)).answer


# Validation errors.


@pytest.mark.parametrize("kind", [SECRET, "Lock", "", 1, ["lock"], {"lock": 1}])
def test_unknown_kind(kind: object) -> None:
    assert error_of(puzzle_table("text") | {"kind": kind}) == (
        "puzzle 2: 'kind' must be one of: text, cipher, logic, lock, melody, order, envelope"
    )


@pytest.mark.parametrize("kind", PARAMETERS)
def test_missing_parameter_table(kind: str) -> None:
    table = puzzle_table(kind)
    del table[kind]

    assert error_of(table) == f"puzzle 2: kind '{kind}' needs a [puzzle.{kind}] table"


@pytest.mark.parametrize("kind", PARAMETERS)
def test_parameter_table_for_another_kind(kind: str) -> None:
    other = "lock" if kind == "cipher" else "cipher"
    message = f"puzzle 2: the table '{kind}' needs kind '{kind}'"

    for table in (puzzle_table(other), puzzle_table("text")):
        assert error_of(table | {kind: PARAMETERS[kind]}) == message


@pytest.mark.parametrize("kind", PARAMETERS)
def test_parameters_must_be_a_table_with_known_keys(kind: str) -> None:
    allowed = {
        "cipher": "message, shift, key",
        "logic": "rows, columns, clues",
        "lock": "symbols, combination",
        "melody": "notes, labels",
        "order": "items",
    }[kind]

    assert error_of(puzzle_table(kind) | {kind: SECRET}) == f"puzzle 2, {kind}: a table is required"
    assert error_of(puzzle_table(kind, **{SECRET: 1})) == (
        f"puzzle 2, {kind}: unknown key; allowed keys: {allowed}"
    )


@pytest.mark.parametrize("kind", ["text", "cipher", "logic"])
def test_required_answer(kind: str) -> None:
    table = puzzle_table(kind)
    del table["answer"]

    assert error_of(table) == "puzzle 2: 'answer' must be a non-empty string"


@pytest.mark.parametrize("kind", ["text", "cipher", "logic"])
def test_written_answer_follows_the_answer_rule(kind: str) -> None:
    assert error_of(puzzle_table(kind) | {"answer": "кто-то"}).startswith("puzzle 2: 'answer' can ")


@pytest.mark.parametrize("answer", [SECRET, "", 1])
@pytest.mark.parametrize("kind", sorted(DERIVED))
def test_forbidden_answer(kind: str, answer: object) -> None:
    assert error_of(puzzle_table(kind) | {"answer": answer}) == (
        "puzzle 2: 'answer' is not allowed: the build derives it for this kind"
    )


ROWS = "'rows' must be a list of 2 to 6 different non-empty strings of at most 24 characters"
COLUMNS = ROWS.replace("rows", "columns")
CLUES = "'clues' must be a list of one or more non-empty strings"
COMBINATION = "'combination' must be a list of 3 to 6 names from 'symbols'"
SYMBOL_COUNT = "'symbols' must be a list of 3 to 8 tables"
NOTES = "'notes' must be a list of 3 to 16 notes from: до ре ми фа соль ля си до2"
LABELS = "'labels' must be a list of 8 non-empty strings of at most 4 characters"
OPEN_LOCK = "'combination' must not hold only the first symbol: every dial starts at it"
WRITTEN_GLYPH = "'glyph' with a letter or a digit can hold at most 3 characters"
ORDER = "'items' must be a list of 3 to 8 different non-empty strings"


@pytest.mark.parametrize(
    ("kind", "parameters", "message"),
    [
        ("cipher", {"message": " "}, "'message' must be a non-empty string"),
        ("cipher", {"message": 1}, "'message' must be a non-empty string"),
        *(
            (
                "cipher",
                {"message": text},
                "'message' must hold at least one Russian or Latin letter",
            )
            for text in ("12:30", "東", "\u212a", "ї")
        ),
        *(
            ("cipher", {"shift": shift}, "'shift' must be an integer")
            for shift in (None, True, 3.0, "3", [3])
        ),
        *(
            (
                "cipher",
                {"message": "ёж", "shift": shift},
                "'shift' must not be a multiple of the alphabet size, 33",
            )
            for shift in (0, 33, -66)
        ),
        *(
            (
                "cipher",
                {"message": message, "shift": 26},
                "'shift' must not be a multiple of the alphabet size, 26",
            )
            for message in ("fox", "ёж fox")
        ),
        *(
            (
                "cipher",
                {"message": "ёж fox", "shift": shift},
                "'shift' must be from 1 to 32 if 'message' holds Russian and Latin letters",
            )
            for shift in (-1, 34)
        ),
        *(
            ("logic", {key: value}, message)
            for key, message in (("rows", ROWS), ("columns", COLUMNS))
            for value in (
                None,
                SECRET,
                ["а"],
                list("абвгдеж"),
                ["а", " "],
                ["а", 1],
                ["а", "а" * 25],
                ["а б", " а  б"],
            )
        ),
        *(("logic", {"clues": value}, CLUES) for value in (None, SECRET, [], ["а", ""], [1])),
        *(
            ("lock", {"symbols": value}, SYMBOL_COUNT)
            for value in (None, SECRET, SYMBOLS[:2], SYMBOLS * 3)
        ),
        *(
            ("lock", {"combination": value}, COMBINATION)
            for value in (
                None,
                "Ёлка",
                ["Ёлка"] * 2,
                ["Ёлка"] * 7,
                ["Ёлка", "Ёлка", SECRET],
                ["Ёлка", "Ёлка", "ёлка"],
                ["Ёлка", "Ёлка", ["Ёлка"]],
            )
        ),
        *(("lock", {"combination": ["Снежинка"] * count}, OPEN_LOCK) for count in (3, 6)),
        *(
            ("melody", {"notes": value}, NOTES)
            for value in (
                None,
                "до ре ми",
                ["до"] * 2,
                ["до"] * 17,
                ["до", "до", "до3"],
                ["до", "до", "До"],
                ["до", "до", 1],
            )
        ),
        *(
            ("melody", {"labels": value}, LABELS)
            for value in (None, "12345678", ["1"] * 7, ["1"] * 9, ["1"] * 7 + [" "], ["а" * 5] * 8)
        ),
        *(
            ("order", {"items": value}, ORDER)
            for value in (
                None,
                SECRET,
                ["а", "б"],
                list("абвгдежзи"),
                ["а", "б", ""],
                ["а", "б", "а"],
                ["а", "б", "а "],
            )
        ),
    ],
)
def test_invalid_parameters(kind: str, parameters: dict[str, Any], message: str) -> None:
    assert error_of(puzzle_table(kind, **parameters)) == f"puzzle 2, {kind}: {message}"


@pytest.mark.parametrize(
    ("symbol", "message"),
    [
        (SECRET, ", symbol 4: a table is required"),
        (
            {"glyph": "а", "name": "б", SECRET: 1},
            ", symbol 4: unknown key; allowed keys: glyph, name",
        ),
        ({"name": "б"}, ", symbol 4: 'glyph' must be a non-empty string"),
        ({"glyph": "🎄" * 13, "name": "б"}, ", symbol 4: 'glyph' can hold at most 12 characters"),
        *(
            ({"glyph": glyph, "name": "б"}, f", symbol 4: {WRITTEN_GLYPH}")
            for glyph in ("ключ", "1234", "⭐⭐⭐7", "д" * 12)
        ),
        ({"glyph": "а"}, ", symbol 4: 'name' must be a non-empty string"),
        *(
            (
                {"glyph": "а", "name": name},
                ", symbol 4: 'name' must be one word of only Latin or only Russian letters",
            )
            for name in ("два слова", "дом2", "кот!", "кoт", "ёж ", "їжак")
        ),
        *(
            ({"glyph": glyph, "name": "б"}, ": every symbol needs a different 'glyph'")
            for glyph in (" ⭐", "⭐\ufe0f", "⭐\ufe0e", " \ufe0f⭐", "❄", "❄\ufe0e")
        ),
        ({"glyph": "а", "name": "Звезда"}, ": every symbol needs a different 'name'"),
        ({"glyph": "а", "name": "елка"}, ": every symbol needs a different 'name'"),
    ],
)
def test_invalid_symbol(symbol: object, message: str) -> None:
    table = puzzle_table("lock", symbols=[*SYMBOLS, symbol])

    assert error_of(table) == f"puzzle 2, lock{message}"


# The example shows the patterns that the README recommends.


def test_example_combination_is_not_a_run_of_neighbors() -> None:
    (puzzle,) = (p for p in load_quest(EXAMPLE).puzzles if isinstance(p.widget, LockWidget))
    assert isinstance(puzzle.widget, LockWidget)
    names = [symbol.name for symbol in puzzle.widget.symbols]
    places = [names.index(name) for name in puzzle.answer.split()]

    steps = {(after - before) % len(names) for before, after in pairwise(places)}
    # The dials turn in both directions and wrap around.
    assert steps.isdisjoint({0, 1, len(names) - 1})


def test_example_ends_with_a_strong_answer() -> None:
    quest = load_quest(EXAMPLE)
    *_, last = quest.puzzles
    words = set(normalize_answer(last.answer).split())
    final = quest.final
    texts = [quest.title, final.title, final.text, final.label or "", final.signature or ""]
    for puzzle in quest.puzzles:
        texts += [puzzle.title, puzzle.text, puzzle.hint or "", repr(asdict(puzzle)["widget"])]

    assert isinstance(last.widget, EnvelopeWidget)
    assert len(words) >= 4
    assert words.isdisjoint(normalize_answer(" ".join(texts)).split())


# Letter shift and shuffling.


def test_shift_keeps_case_and_other_characters() -> None:
    assert shift_letters("Яё Ее, Zz-Aa 1ї", 1) == "Аж Ёё, Aa-Bb 1ї"
    assert shift_letters(shift_letters("Съешь ёжика, fox!", 45), -45) == "Съешь ёжика, fox!"


def test_shuffle_never_keeps_the_order_and_varies() -> None:
    results = [shuffle_items("абв") for _ in range(300)]

    # Every order except the original one appears; a miss has a chance of 1e-28.
    assert {"".join(items) for items, _ in results} == {"авб", "бав", "бва", "ваб", "вба"}
    for items, answer in results:
        assert [items[int(number) - 1] for number in answer.split()] == list("абв")
        assert answer != "1 2 3"


def test_two_builds_shuffle_differently() -> None:
    tables = definition(puzzle_table("order", items=list("абвгдежз")))

    # Five equal builds in a row have a chance of 40 000 ** -4.
    assert len({parse_quest(tables).puzzles[0].answer for _ in range(5)}) > 1


@pytest.mark.parametrize(
    ("text", "alphabet", "expected"),
    [("1б", "аб", True), ("Б", "аб", True), ("1в", "аб", False), ("", "аб", False)],
)
def test_holds_letters(text: str, alphabet: str, expected: bool) -> None:
    assert holds_letters(text, alphabet) == expected


# What reaches the page.


def every_kind() -> Quest:
    return parse_quest(
        definition(*(puzzle_table(kind) | {"hint": f"Совет {kind}"} for kind in PARAMETERS))
    )


@pytest.fixture(scope="module")
def page() -> Page:
    return parse_page(render_page(every_kind(), iterations=FAST_ITERATIONS))


def test_browser_decrypts_a_quest_with_every_kind(run_app: RunApp) -> None:
    quest = every_kind()
    page = parse_page(render_page(quest, iterations=FAST_ITERATIONS))
    answers = [puzzle.answer for puzzle in quest.puzzles]
    attempts = [answers[:count] for count in range(1, len(answers) + 1)]

    results = run_app("decrypt", script=page.script, payload=page.payload, attempts=attempts)

    contents = [json.loads(json.dumps(content_to_json(puzzle))) for puzzle in quest.puzzles]
    assert [page.payload["first"], *results[:-1]] == contents
    assert results[-1] == {"kind": "final", "title": "ф", "text": "ф", "stamp": "star"}


def test_content_has_one_form_for_every_kind() -> None:
    expected: dict[str, object] = {
        "cipher": {"kind": "cipher", "ciphertext": "Ионг ц Crr, 5!"},
        "logic": {"kind": "logic", **PARAMETERS["logic"]},
        "lock": {"kind": "lock", "symbols": SYMBOLS, "dials": 4},
        "melody": {"kind": "melody", "labels": list("12345678"), "length": 3},
    }
    for kind, widget in expected.items():
        content = content_to_json(parse(puzzle_table(kind) | {"hint": "Совет"}))
        assert json.loads(json.dumps(content)) == {
            "kind": "puzzle",
            "title": f"Загадка {kind}",
            "text": f"Текст {kind}",
            "hint": "Совет",
            "widget": widget,
        }


@pytest.mark.parametrize("kind", PARAMETERS)
def test_public_first_puzzle_holds_no_secret(kind: str) -> None:
    puzzle = parse(puzzle_table(kind))
    quest = parse_quest(definition(puzzle_table(kind)))
    html = render_page(quest, iterations=FAST_ITERATIONS)
    payload = parse_page(html).payload
    first = payload["first"]

    # The exact keys: a new one needs a decision about its secrecy.
    assert first.keys() == {"kind", "title", "text", "widget"}
    assert (
        first["widget"].keys()
        == {
            "cipher": {"kind", "ciphertext"},
            "logic": {"kind", "rows", "columns", "clues"},
            "lock": {"kind", "symbols", "dials"},
            "melody": {"kind", "labels", "length"},
            "order": {"kind", "items"},
        }[kind]
    )
    # A short string can appear by chance in random base64, so search without it.
    for stage in payload["stages"]:
        for name in ("salt", "nonce", "ct"):
            html = html.replace(stage.pop(name), "")
    public = json.dumps(payload, ensure_ascii=False)
    # The fixed templates hold some of the words. The page must not add to them.
    templates = "".join(
        (files("casefile") / "templates" / name).read_text(encoding="utf-8")
        for name in ("index.html", "style.css", "app.js")
    )
    if kind == "order":
        # Another build shuffles again, so take the answer of this page.
        assert first["widget"]["items"] != ITEMS
        answer = " ".join(str(first["widget"]["items"].index(item) + 1) for item in ITEMS)
    else:
        answer = puzzle.answer
    for text in (answer, normalize_answer(answer), "Ёлка у Zoo", "Zoo", "shift", "combination"):
        assert text not in public
        assert html.count(text) == templates.count(text)
    for note in ("соль", "до2"):
        assert note not in public
        assert html.count(note) == templates.count(note)


def test_locked_puzzles_hold_nothing_in_clear() -> None:
    quest = parse_quest(definition(puzzle_table("text"), *map(puzzle_table, PARAMETERS)))
    payload = parse_page(render_page(quest, iterations=FAST_ITERATIONS)).payload

    public = json.dumps({key: payload[key] for key in payload if key != "stages"})
    assert "widget" not in public
    assert "hint" not in public
    assert all(stage.keys() == {"salt", "nonce", "ct"} for stage in payload["stages"])


def test_repr_holds_no_widget_content() -> None:
    for puzzle in every_kind().puzzles:
        assert "=" not in repr(puzzle)
        assert "=" not in repr(puzzle.widget)
        if isinstance(puzzle.widget, LockWidget):
            assert "=" not in repr(puzzle.widget.symbols[0])
