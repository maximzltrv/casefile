# ruff: noqa: RUF001 - Cyrillic and look-alike test data
"""Hostile input for the page and the browser-side code."""

import hashlib
import json
import random
import sys
from base64 import b64encode
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from casefile.crypto import normalize_answer
from casefile.loader import QuestError, parse_quest
from casefile.model import FinalMessage, Puzzle, Quest
from casefile.site import render_page
from support import FAST_ITERATIONS, LOCKED_CONTENTS, QUEST, TYPED_ANSWERS, Page, parse_page
from test_app import play

RunApp = Callable[..., Any]

MARKUP = (
    "</script><script>x=1</script><!--<script> ]]> &lt;/style&gt; $payload ${style} \u2028\u2029\0"
)

# Characters whose case or compatibility mapping expands, depends on the
# context or composes with a neighbour, next to ordinary ones.
TRICKY = [
    *"aZzаЯяЁёЙйЕеИи09 \t\n-_.,!",
    *"İıßẞΣςσіїґІЇҐѐѝӑӗ№™①Ⅷ٣३３Ａ²½ﬁﬃ𝟎𝐀\u212a\u212b😀한",
    *"\u0300\u0301\u0306\u0307\u0308\u0327\u0345\u200b\u200d\ufeff\u00ad\u0085\u00a0\u3000\u2de0\0",
]


def build(quest: Quest) -> Page:
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("İstanbul", "i stanbul"),
        ("Straße", "stra e"),
        ("ΟΔΟΣ", ""),
        ("їжак", "жак"),
        ("ґудзик", "удзик"),
        ("за\u0301мок", "за мок"),
        ("\u200bключ\ufeff", "ключ"),
        ("٣ ३ ３", "3"),
        ("№ 5", "no 5"),
        ("ﬁn", "fin"),
        ("Ⅷ", "viii"),
    ],
)
def test_normalization_of_unusual_characters(run_app: RunApp, answer: str, expected: str) -> None:
    assert normalize_answer(answer) == expected
    assert run_app("normalize", script=build(QUEST).script, inputs=[answer]) == [expected]


def test_normalization_parity_for_character_sequences(run_app: RunApp) -> None:
    # The per-character test cannot see mappings that depend on neighbours.
    rng = random.Random(1)
    inputs = ["".join(rng.choices(TRICKY, k=rng.randint(2, 12))) for _ in range(20_000)]
    inputs += ["Ёж İß№ " * 20_000, "а" + "\u0301" * 20_000 + "б", " " * 100_000 + "я"]

    outputs = run_app("normalize", script=build(QUEST).script, inputs=inputs)

    different = [
        ascii(text[:40])
        for text, output in zip(inputs, outputs, strict=True)
        if normalize_answer(text) != output
    ]
    assert different == []


def test_quest_with_one_puzzle(run_app: RunApp) -> None:
    page = build(replace(QUEST, puzzles=QUEST.puzzles[:1]))

    start, _, wrong, _, final = play(run_app, page, "мимо", TYPED_ANSWERS[0])

    assert len(page.payload["stages"]) == 1
    assert (start["formHidden"], wrong["message"]) == (False, "Неверно")
    assert (final["title"], final["text"]) == (QUEST.final.title, QUEST.final.text)
    assert final["formHidden"]


def test_wrong_answer_at_every_stage_then_success(run_app: RunApp) -> None:
    inputs = [text for typed in TYPED_ANSWERS for text in ("мимо", "?", typed)]

    states = play(run_app, build(QUEST), *inputs)[2::2]

    for number, content in enumerate(LOCKED_CONTENTS):
        wrong, empty, right = states[number * 3 : number * 3 + 3]
        assert wrong["message"] == empty["message"] == "Неверно"
        assert wrong["busy"] == [False, False]
        assert wrong["title"] == empty["title"] == QUEST.puzzles[number].title
        assert (right["title"], right["text"]) == (content["title"], content["text"])


def test_very_long_answer(run_app: RunApp) -> None:
    long_answer = "Очень длинный ответ " * 5_000
    quest = replace(QUEST, puzzles=(replace(QUEST.puzzles[0], answer=long_answer),))

    _, _, wrong, _, final = play(run_app, build(quest), long_answer + "х", long_answer.upper())

    assert wrong["message"] == "Неверно"
    assert final["title"] == QUEST.final.title


def test_stage_needs_all_earlier_answers(run_app: RunApp) -> None:
    page = build(QUEST)
    attempts = [
        ["мимо", TYPED_ANSWERS[1]],
        ["мимо", *TYPED_ANSWERS[1:]],
        [TYPED_ANSWERS[0], "мимо", TYPED_ANSWERS[2]],
        [*TYPED_ANSWERS[:2], "мимо"],
    ]

    results = run_app("decrypt", script=page.script, payload=page.payload, attempts=attempts)

    assert results == [None] * 4


def test_swapped_stages_do_not_open(run_app: RunApp) -> None:
    page = build(QUEST)
    payload = page.payload
    payload["stages"][0], payload["stages"][1] = payload["stages"][1], payload["stages"][0]
    attempts = [TYPED_ANSWERS[:1], TYPED_ANSWERS[:2]]

    results = run_app("decrypt", script=page.script, payload=payload, attempts=attempts)

    assert results == [None, None]


@pytest.mark.parametrize(("bound_to", "opens"), [(2, True), (1, False), (3, False)])
def test_browser_checks_the_stage_index(run_app: RunApp, bound_to: int, opens: bool) -> None:
    # The key is correct in every case, so only the associated data can fail.
    page = build(QUEST)
    payload = page.payload
    password = "синий ключ\nелка 42".encode()
    key = hashlib.pbkdf2_hmac("sha256", password, bytes(16), FAST_ITERATIONS, 32)
    content = {"kind": "final", "title": "t", "text": "t"}
    ciphertext = AESGCM(key).encrypt(
        bytes(12), json.dumps(content).encode(), f"casefile:v1:{bound_to}".encode()
    )
    payload["stages"][1] = {
        "salt": b64encode(bytes(16)).decode(),
        "nonce": b64encode(bytes(12)).decode(),
        "ct": b64encode(ciphertext).decode(),
    }

    results = run_app("decrypt", script=page.script, payload=payload, attempts=[TYPED_ANSWERS[:2]])

    assert results == [content if opens else None]


def test_damaged_payload_is_a_technical_failure(run_app: RunApp) -> None:
    page = build(QUEST)
    payload = page.payload
    payload["stages"][0]["ct"] = "!"
    page.find("script", id="payload").text = json.dumps(payload)

    states = play(run_app, page, TYPED_ANSWERS[0], TYPED_ANSWERS[0])

    for state in states[2::2]:
        assert "HTTPS" in state["message"]
        assert state["busy"] == [False, False]


def test_markup_in_quest_text_stays_text(run_app: RunApp) -> None:
    hostile = Quest(
        title=MARKUP,
        puzzles=(Puzzle(MARKUP, MARKUP, "ключ"), Puzzle(MARKUP, MARKUP, "замок")),
        final=FinalMessage(MARKUP, MARKUP),
    )
    page, plain = build(hostile), build(QUEST)

    # The same elements, script, style and policy as for a harmless quest.
    assert [(e.tag, e.attrs) for e in page.elements] == [(e.tag, e.attrs) for e in plain.elements]
    assert page.script == plain.script
    assert page.find("style").text == plain.find("style").text

    start, _, second, _, final = play(run_app, page, "ключ", "замок")
    assert start["documentTitle"] == start["questTitle"] == MARKUP
    for state in (start, second, final):
        assert (state["title"], state["text"]) == (MARKUP, MARKUP)


def test_every_accepted_answer_normalizes_the_same_way(run_app: RunApp) -> None:
    def accepted(answer: str) -> bool:
        puzzle = {"title": "t", "text": "t", "answer": answer}
        final = {"title": "t", "text": "t"}
        try:
            parse_quest({"title": "t", "puzzle": [puzzle], "final": final})
        except QuestError:
            return False
        return True

    # A digit in front keeps the space acceptable and mixes no alphabets.
    characters = [char for char in map(chr, range(sys.maxunicode + 1)) if accepted(f"1{char}")]
    assert len(characters) == 26 * 2 + 33 * 2 + 10 + 1

    # No character expands or disappears, and neighbours do not interact.
    assert all(len(normalize_answer(f"1{char}1")) == 3 for char in characters)
    pairs = [first + second for first in characters for second in characters]
    outputs = run_app("normalize", script=build(QUEST).script, inputs=pairs)
    assert outputs == [normalize_answer(pair) for pair in pairs]
