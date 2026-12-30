# ruff: noqa: RUF001 - Cyrillic test data
import hashlib
import json
from dataclasses import replace

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from casefile.crypto import PBKDF2_ITERATIONS, EncryptedStage, encrypt_quest, normalize_answer
from casefile.model import FinalMessage
from support import FAST_ITERATIONS, LOCKED_CONTENTS, QUEST

NORMALIZED = ["синий ключ", "елка 42", "полная луна"]

NORMALIZATION_TABLE = [
    ("ответ", "ответ"),
    ("ОТВЕТ Yes", "ответ yes"),
    ("  два \t\n слова\u00a0тут ", "два слова тут"),
    ("Ёлка ёж", "елка еж"),
    ("Е\u0308лка", "елка"),
    ("И\u0306од", "йод"),
    ("«Кто-то», 1/2!", "кто то 1 2"),
    ("snake_case", "snake case"),
    ("ＡＢＣ１２", "abc12"),
    ("x²", "x2"),
    ("\u212a", "k"),
    ("İ", "i"),
    ("café", "caf"),
    ("яѐ", "я"),
    ("а😀б", "а б"),
    ("azая09", "azая09"),
    ("", ""),
    (" \n", ""),
    ("?!… 東", ""),
]


def decrypt(stage: EncryptedStage, number: int, answers: list[str]) -> object:
    """Decrypt with an independent PBKDF2 implementation and spelled-out parameters."""
    password = "\n".join(answers).encode()
    key = hashlib.pbkdf2_hmac("sha256", password, stage.salt, FAST_ITERATIONS, 32)
    aad = f"casefile:v1:{number}".encode()
    return json.loads(AESGCM(key).decrypt(stage.nonce, stage.ciphertext, aad))


@pytest.mark.parametrize(("answer", "expected"), NORMALIZATION_TABLE)
def test_normalize_answer(answer: str, expected: str) -> None:
    assert normalize_answer(answer) == expected
    assert normalize_answer(expected) == expected


def test_round_trip() -> None:
    stages = encrypt_quest(QUEST, iterations=FAST_ITERATIONS)

    assert [
        decrypt(stage, number, NORMALIZED[:number]) for number, stage in enumerate(stages, start=1)
    ] == LOCKED_CONTENTS


@pytest.mark.parametrize(
    "answers",
    [
        ["синий ключ", "елка 43"],
        ["красный ключ", "елка 42"],
        ["елка 42", "синий ключ"],
        ["елка 42"],
        ["синий ключ"],
        [],
    ],
)
def test_wrong_answers_fail(answers: list[str]) -> None:
    stage = encrypt_quest(QUEST, iterations=FAST_ITERATIONS)[1]

    with pytest.raises(InvalidTag):
        decrypt(stage, 2, answers)


def test_stage_is_bound_to_its_position() -> None:
    stage = encrypt_quest(QUEST, iterations=FAST_ITERATIONS)[0]

    with pytest.raises(InvalidTag):
        decrypt(stage, 2, NORMALIZED[:1])


def test_every_stage_has_a_fresh_salt_and_nonce() -> None:
    stages = [stage for _ in range(2) for stage in encrypt_quest(QUEST, iterations=FAST_ITERATIONS)]

    assert {len(stage.salt) for stage in stages} == {16}
    assert {len(stage.nonce) for stage in stages} == {12}
    assert len({stage.salt for stage in stages}) == len(stages) == 6
    assert len({stage.nonce for stage in stages}) == 6


def final_text_for_plaintext_size(size: int) -> str:
    empty = json.dumps({"kind": "final", "title": "t", "text": "", "stamp": "star"})
    return "x" * (size - len(empty))


@pytest.mark.parametrize(
    ("plaintext_size", "padded_size"),
    [(100, 1024), (1023, 1024), (1024, 1024), (1025, 2048), (2048, 2048), (2049, 3072)],
)
def test_ciphertext_shows_the_content_size_in_steps(plaintext_size: int, padded_size: int) -> None:
    text = final_text_for_plaintext_size(plaintext_size)
    quest = replace(QUEST, puzzles=QUEST.puzzles[:1], final=FinalMessage("t", text))

    (stage,) = encrypt_quest(quest, iterations=FAST_ITERATIONS)

    assert len(stage.ciphertext) == padded_size + 16
    content = {"kind": "final", "title": "t", "text": text, "stamp": "star"}
    assert decrypt(stage, 1, NORMALIZED[:1]) == content


def test_production_iteration_count() -> None:
    assert PBKDF2_ITERATIONS == 600_000
