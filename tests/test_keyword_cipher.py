# ruff: noqa: RUF001 - Cyrillic test data
"""The cipher with a key word: validation, both implementations, the field on the page."""

import json
from collections.abc import Callable
from importlib.resources import files
from typing import Any

import pytest

from casefile.content import content_to_json
from casefile.kinds import shift_by_key
from casefile.loader import QuestError, load_quest, parse_quest
from casefile.model import CipherWidget, FinalMessage, Puzzle, Quest
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Page, parse_page

RunApp = Callable[..., Any]
Action = tuple[str, ...]

MESSAGE = "Ищи ёлку у Zoo, 5!"
KEY = "ветер"
CIPHERTEXT = shift_by_key(MESSAGE, KEY)
KEY_FORM = (
    "puzzle 1, cipher: 'key' must be one word of 3 to 16 letters,"
    " only Latin or only Russian without 'ё'"
)
ONE_PARAMETER = "puzzle 1, cipher: exactly one of 'shift' and 'key' is required"


def definition(**cipher: object) -> dict[str, Any]:
    puzzle = {"title": "т", "text": "т", "kind": "cipher", "answer": "луна", "cipher": cipher}
    return {"title": "т", "puzzle": [puzzle], "final": {"title": "Финал", "text": "ф"}}


def error_of(**cipher: object) -> str:
    with pytest.raises(QuestError) as caught:
        parse_quest(definition(**cipher))
    return str(caught.value)


def page_of(widget: CipherWidget) -> Page:
    quest = Quest("т", (Puzzle("т", "т", "луна", None, widget),), FinalMessage("Финал", "ф"))
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


@pytest.fixture(scope="module")
def page() -> Page:
    return page_of(CipherWidget(CIPHERTEXT, keyed=True))


def states(run_app: RunApp, page: Page, *actions: Action) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = run_app("drive", **page.as_request(), actions=actions)["states"]
    return result


# Encryption.


@pytest.mark.parametrize(
    ("text", "key", "expected"),
    [
        # The key letters move by 1, 2 and 3 steps. Only the letters of the text use them.
        ("аа, а-а 1", "бвг", "бв, г-б 1"),
        ("Aa, zZ", "bcd", "Bc, cA"),
        # The alphabet has 33 letters, and case stays.
        ("ЕёЯя", "ббб", "ЁжАа"),
        # The other alphabet and look-alikes stay and take no key letter.
        ("аzаKа", "бвг", "бzвKг"),
        ("aжa\u212aa", "bcd", "bжc\u212ad"),
        ("аааа", "БвГ", "бвгб"),
        ("aaaa", "zZz", "zzzz"),
    ],
)
def test_shift_by_key(text: str, key: str, expected: str) -> None:
    assert shift_by_key(text, key) == expected


def test_browser_and_build_agree(run_app: RunApp, page: Page) -> None:
    texts = [
        "Съешь же ЁЛКУ, 5 раз! Quick brown FOX 😀 \u212aї",
        "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ abcdefghijklmnopqrstuvwxyz",
    ]
    keys = ["ветер", "Абв", "яяя", "абвгдежзийклмноп", "щъыьэюя", "lamp", "Zaz", "abcdefghijklmnop"]
    pairs = [(text, key) for text in texts for key in keys]
    encoded = [shift_by_key(text, key) for text, key in pairs]

    calls = [["shiftByKey", text, key, 1] for text, key in pairs]
    calls += [["shiftByKey", text, key, -1] for text, (_, key) in zip(encoded, pairs, strict=True)]
    results = run_app("call", script=page.script, calls=calls)

    assert results == [*encoded, *(text for text, _ in pairs)]


@pytest.mark.parametrize(
    ("key", "same_as"),
    [
        ("ВЕТЕР", KEY),
        (" ве-т7е р! ", KEY),
        ("вётёр", KEY),
        ("ве\u0308тер", KEY),
        ("vвеwтер", KEY),
        ("", None),
        (" 1-ї", None),
        ("lamp", None),
    ],
)
def test_browser_cleans_the_typed_key(
    run_app: RunApp, page: Page, key: str, same_as: str | None
) -> None:
    clear = "Ищи ёлку"
    text = shift_by_key(clear, KEY)

    (result,) = run_app("call", script=page.script, calls=[["shiftByKey", text, key, -1]])

    assert result == (text if same_as is None else clear)


def test_browser_takes_the_alphabet_from_the_first_known_letter(
    run_app: RunApp, page: Page
) -> None:
    calls = [["shiftByKey", "а a", key, 1] for key in ("1бbb", "bбб")]

    assert run_app("call", script=page.script, calls=calls) == ["б a", "а b"]


# Validation.


@pytest.mark.parametrize(
    ("message", "key"),
    [
        (MESSAGE, "ель"),
        (MESSAGE, "ВЕТЕР"),
        (MESSAGE, "б" * 16),
        (MESSAGE, "ааб"),
        ("ёж Zoo", "lamp"),
    ],
)
def test_valid_key(message: str, key: str) -> None:
    (puzzle,) = parse_quest(definition(message=message, key=key)).puzzles

    assert content_to_json(puzzle)["widget"] == {
        "kind": "cipher",
        "ciphertext": shift_by_key(message, key),
        "keyed": True,
    }


@pytest.mark.parametrize("parameters", [{}, {"shift": 3, "key": KEY}, {"shift": 0, "key": 1}])
def test_exactly_one_of_shift_and_key(parameters: dict[str, object]) -> None:
    assert error_of(message=MESSAGE, **parameters) == ONE_PARAMETER


@pytest.mark.parametrize(
    "key",
    [
        *(None, 3, True, ["ветер"], "", "   "),
        *("ел", "б" * 17, "два слова", " ветер", "ветер\n", "ветер1", "кто-то"),
        *("ёлка", "ЁЛКА", "вeтер", "їжак", "\u212aey"),
    ],
)
def test_bad_key_form(key: object) -> None:
    assert error_of(message=MESSAGE, key=key) == KEY_FORM


@pytest.mark.parametrize("key", ["ааа", "АаА", "aaa", "A" * 16])
def test_key_that_changes_nothing(key: str) -> None:
    assert error_of(message=MESSAGE, key=key) == (
        "puzzle 1, cipher: 'key' must not hold only the first letter of the alphabet:"
        " it changes nothing"
    )


@pytest.mark.parametrize(("message", "key"), [("Zoo 5", KEY), ("ёж", "lamp"), ("12:30", KEY)])
def test_message_without_a_letter_of_the_key(message: str, key: str) -> None:
    assert error_of(message=message, key=key) == (
        "puzzle 1, cipher: 'message' must hold at least one letter of the alphabet of 'key'"
    )


@pytest.mark.parametrize(
    ("message", "key"), [("Ёж", "ааб"), ("5 ёж, Zoo", "ААбв"), ("Zo, ёж", "aab")]
)
def test_key_that_does_not_reach_the_message(message: str, key: str) -> None:
    assert error_of(message=message, key=key) == (
        "puzzle 1, cipher: 'key' does not change the message"
    )
    # One more letter meets the first key letter that moves.
    longer = message + ("ж" if key[0] in "аА" else "z")
    assert parse_quest(definition(message=longer, key=key))


# The page.


def test_page_holds_no_key() -> None:
    html = render_page(
        parse_quest(definition(message=MESSAGE, key=KEY)), iterations=FAST_ITERATIONS
    )
    payload = parse_page(html).payload
    templates = "".join(
        (files("casefile") / "templates" / name).read_text(encoding="utf-8")
        for name in ("index.html", "style.css", "app.js")
    )

    # The exact keys: the length of the key is a secret too.
    assert payload["first"]["widget"] == {
        "kind": "cipher",
        "ciphertext": CIPHERTEXT,
        "keyed": True,
    }
    assert html.lower().count(KEY) == templates.lower().count(KEY)
    assert MESSAGE not in html


def test_shift_form_is_unchanged() -> None:
    (puzzle,) = parse_quest(definition(message="Ёж", shift=1)).puzzles

    # The text and not only the value: the order of the keys is a part of the form.
    assert json.dumps(content_to_json(puzzle)["widget"], ensure_ascii=False) == (
        '{"kind": "cipher", "ciphertext": "Жз"}'
    )


def test_shift_form_keeps_its_control(run_app: RunApp) -> None:
    (state,) = states(run_app, page_of(CipherWidget("Жз")))

    assert state["keyword"] is None
    assert state["widgetTags"].count("button") == 2
    assert "Ключевое слово" not in state["widget"]


def test_field_decodes_live(run_app: RunApp, page: Page) -> None:
    keys = (KEY, "ВЁТЕР", "ветка", "", "вет")

    first, *others = states(run_app, page, *(("keyword", key) for key in keys))

    captions = ["Шифр", CIPHERTEXT, "Ключевое слово", "Расшифровка"]
    # An empty field shows the encrypted text.
    assert sorted(first["widget"]) == sorted([*captions, CIPHERTEXT])
    assert first["widgetTags"] == ["p", "p", "label", "input", "p", "p"]
    assert first["fieldVisible"]
    decoded = []
    for state in others:
        rest = list(state["widget"])
        for text in captions:
            rest.remove(text)
        decoded += rest
    assert decoded[:2] == [MESSAGE, MESSAGE]
    assert decoded[3] == CIPHERTEXT
    for wrong in (decoded[2], decoded[4]):
        assert wrong not in (MESSAGE, CIPHERTEXT)
        # Only the letters of the alphabet change.
        assert wrong.endswith(" Zoo, 5!")


def test_field_turns_off_the_help_of_the_keyboard(run_app: RunApp, page: Page) -> None:
    (state,) = states(run_app, page)

    assert state["keyword"] == {
        "type": "text",
        "autocomplete": "off",
        "autocapitalize": "off",
        "autocorrect": "off",
        "spellcheck": "false",
        "enterkeyhint": "done",
    }


def test_enter_in_the_field_submits_nothing(run_app: RunApp, page: Page) -> None:
    *_, typed, entered, solved = states(
        run_app, page, ("type", "луна"), ("keyword", KEY), ("enter-keyword",), ("submit",)
    )

    assert entered == typed
    assert solved["title"] == "Финал"


def test_wrong_answer_keeps_the_decoded_text(run_app: RunApp, page: Page) -> None:
    *_, state = states(run_app, page, ("keyword", KEY), ("type", "мимо"), ("submit",))

    assert state["message"] == "Неверно"
    assert MESSAGE in state["widget"]


def test_locked_cipher_shows_its_field_only_after_the_first_answer(run_app: RunApp) -> None:
    data = definition(message=MESSAGE, key=KEY)
    data["puzzle"].insert(0, {"title": "Дверь", "text": "т", "answer": "ключ"})
    html = render_page(parse_quest(data), iterations=FAST_ITERATIONS)
    # The ciphertext of a locked stage is a secret as well: the key word is easy to guess.
    assert CIPHERTEXT not in html
    assert '"keyed"' not in html

    door, *_, opened, decoded = states(
        run_app, parse_page(html), ("type", "ключ"), ("submit",), ("keyword", KEY)
    )

    assert door["keyword"] is None
    assert opened["keyword"] is not None
    assert CIPHERTEXT in opened["widget"]
    assert MESSAGE in decoded["widget"]


# The example.


def test_example_hides_the_key_in_the_text(run_app: RunApp) -> None:
    quest = load_quest(EXAMPLE)
    puzzle = quest.puzzles[0]
    assert isinstance(puzzle.widget, CipherWidget)
    assert puzzle.widget.keyed

    # One word of the text is the key.
    words = "".join(char if char.isalpha() else " " for char in puzzle.text).split()
    calls = [["shiftByKey", puzzle.widget.ciphertext, word, -1] for word in words]
    script = parse_page(render_page(quest, iterations=FAST_ITERATIONS)).script
    decoded = run_app("call", script=script, calls=calls)

    assert sum(puzzle.answer in text for text in decoded) == 1
