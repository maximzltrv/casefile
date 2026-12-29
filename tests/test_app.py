"""Run the inline script of a generated page under Node.js."""

import sys
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from casefile.crypto import normalize_answer
from casefile.model import FinalMessage
from casefile.site import render_page
from support import FAST_ITERATIONS, LOCKED_CONTENTS, QUEST, TYPED_ANSWERS, Page, parse_page
from test_crypto import NORMALIZATION_TABLE

RunApp = Callable[..., Any]


@pytest.fixture(scope="module")
def page() -> Page:
    return parse_page(render_page(QUEST, iterations=FAST_ITERATIONS))


def play(run_app: RunApp, page: Page, *inputs: str, **options: bool) -> list[dict[str, Any]]:
    """Submit the inputs one after another and return the page states."""
    elements = {
        element.attrs["id"]: {**element.attrs, "textContent": element.text}
        for element in page.elements
        if "id" in element.attrs
    }
    states: list[dict[str, Any]] = run_app(
        "play", script=page.script, elements=elements, inputs=inputs, **options
    )
    return states


def test_normalization_table(run_app: RunApp, page: Page) -> None:
    inputs = [answer for answer, _ in NORMALIZATION_TABLE]

    assert run_app("normalize", script=page.script, inputs=inputs) == [
        expected for _, expected in NORMALIZATION_TABLE
    ]


def test_normalization_parity_for_every_character(run_app: RunApp, page: Page) -> None:
    # Unassigned characters are out: Python and Node.js can ship different
    # Unicode versions. That cannot lock a player out, because the loader admits
    # only ASCII and basic Cyrillic characters in answers. Surrogates and
    # private use have no mappings.
    inputs = [
        f"a{char}b"
        for char in map(chr, range(sys.maxunicode + 1))
        if unicodedata.category(char) not in {"Cn", "Cs", "Co"}
    ]

    outputs = run_app("normalize", script=page.script, inputs=inputs)

    assert len(outputs) == len(inputs) > 100_000
    different = [
        f"U+{ord(text[1]):04X}"
        for text, output in zip(inputs, outputs, strict=True)
        if normalize_answer(text) != output
    ]
    assert different == []


def test_browser_code_decrypts_every_stage(run_app: RunApp, page: Page) -> None:
    attempts = [TYPED_ANSWERS[:count] for count in (1, 2, 3)]

    results = run_app("decrypt", script=page.script, payload=page.payload, attempts=attempts)

    assert results == LOCKED_CONTENTS


def test_browser_code_rejects_wrong_answers(run_app: RunApp, page: Page) -> None:
    attempts = [["синий замок"], ["красный ключ", "елка 42"], ["елка 42", "синий ключ"]]

    results = run_app("decrypt", script=page.script, payload=page.payload, attempts=attempts)

    assert results == [None, None, None]


def test_play_from_first_puzzle_to_final_message(run_app: RunApp, page: Page) -> None:
    start, *states = play(run_app, page, *TYPED_ANSWERS)

    assert start == {
        "documentTitle": QUEST.title,
        "questTitle": QUEST.title,
        "title": QUEST.puzzles[0].title,
        "text": QUEST.puzzles[0].text,
        "message": "",
        "input": "",
        "formHidden": False,
        "busy": [False, False],
        "focused": None,
    }
    for waiting in states[::2]:
        assert waiting["message"] == "Проверяем ответ…"
        assert waiting["busy"] == [True, True]
    assert states[1::2] == [
        start
        | {
            "title": content["title"],
            "text": content["text"],
            "formHidden": content["kind"] == "final",
            "focused": "stage-title",
        }
        for content in LOCKED_CONTENTS
    ]


def test_wrong_answer_keeps_the_puzzle_and_allows_a_retry(run_app: RunApp, page: Page) -> None:
    start, _, wrong, _, right = play(run_app, page, "зелёный ключ", TYPED_ANSWERS[0])

    assert wrong == start | {"message": "Неверно", "input": "зелёный ключ"}
    assert right["title"] == LOCKED_CONTENTS[0]["title"]


def test_empty_answer_is_wrong_without_key_derivation(run_app: RunApp, page: Page) -> None:
    start, immediate, after = play(run_app, page, " ?! ")

    assert immediate == after == start | {"message": "Неверно", "input": " ?! "}


def test_second_submission_is_ignored_while_checking(run_app: RunApp, page: Page) -> None:
    states = play(run_app, page, TYPED_ANSWERS[0], resubmit=True)

    assert states[-1]["title"] == LOCKED_CONTENTS[0]["title"]


def test_start_clears_a_busy_state_that_the_browser_restored(run_app: RunApp, page: Page) -> None:
    (start,) = play(run_app, page, restoredBusy=True)

    assert start["busy"] == [False, False]


def test_browser_code_decrypts_content_longer_than_one_step(run_app: RunApp) -> None:
    text = "Длинный текст.\n" * 500
    quest = replace(QUEST, final=FinalMessage("Финал", text))
    page = parse_page(render_page(quest, iterations=FAST_ITERATIONS))

    assert play(run_app, page, *TYPED_ANSWERS)[-1]["text"] == text


@pytest.mark.parametrize("failure", ["withoutCrypto", "brokenDecrypt"])
def test_technical_failure_is_not_reported_as_wrong_answer(
    run_app: RunApp, page: Page, failure: str
) -> None:
    start, _, after = play(run_app, page, TYPED_ANSWERS[0], **{failure: True})

    assert "HTTPS" in after["message"]
    assert after == start | {"message": after["message"], "input": TYPED_ANSWERS[0]}
