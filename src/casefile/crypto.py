"""Answer normalization, key derivation and encryption of the quest stages.

``templates/app.js`` implements the browser side of the same scheme. A change
to normalization, key material, KDF, cipher or associated data must land in
both files.
"""

import json
import math
import os
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from casefile.content import NEUTRAL_NAMES, content_to_json, scenes_to_json
from casefile.model import Quest

FORMAT_VERSION = 1
PBKDF2_ITERATIONS = 600_000

_KEY_BYTES = 32
_SALT_BYTES = 16
_NONCE_BYTES = 12
_CONTENT_STEP_BYTES = 1024

_SEPARATORS = re.compile(r"[^a-zа-я0-9]+")  # noqa: RUF001


@dataclass(frozen=True, slots=True)
class EncryptedStage:
    """Ciphertext of one stage (GCM tag appended) and its public parameters."""

    salt: bytes
    nonce: bytes
    ciphertext: bytes


def normalize_answer(answer: str) -> str:
    """Reduce an answer to lower-case words of a-z, а-я and 0-9.

    The result is empty if the answer holds none of these characters.
    """  # noqa: RUF002
    text = unicodedata.normalize("NFKC", answer).lower().replace("ё", "е")  # noqa: RUF001
    return _SEPARATORS.sub(" ", text).strip()


def encrypt_quest(
    quest: Quest, *, iterations: int = PBKDF2_ITERATIONS
) -> tuple[EncryptedStage, ...]:
    """Encrypt everything behind the first puzzle, one stage per puzzle.

    Stage k opens with the answers to puzzles 1..k. It holds puzzle k+1, or
    the final message after the last puzzle, and the scenes in front of it. Pass a
    lower ``iterations`` only in tests.
    """
    answers = [normalize_answer(puzzle.answer) for puzzle in quest.puzzles]
    names = {**NEUTRAL_NAMES, **quest.cast.names()}
    contents = [
        content_to_json(puzzle) | scenes_to_json((*previous.after, *puzzle.before), names)
        for previous, puzzle in pairwise(quest.puzzles)
    ]
    contents.append(
        content_to_json(quest.final) | scenes_to_json(quest.puzzles[-1].after, names)
    )
    return tuple(
        _encrypt_stage(number, answers[:number], content, iterations)
        for number, content in enumerate(contents, start=1)
    )


def _encrypt_stage(
    number: int, answers: Sequence[str], content: dict[str, object], iterations: int
) -> EncryptedStage:
    salt = os.urandom(_SALT_BYTES)
    nonce = os.urandom(_NONCE_BYTES)
    plaintext = json.dumps(content, ensure_ascii=False).encode()
    # GCM keeps the plaintext length. Trailing spaces hide the exact length of
    # the content; JSON parsers ignore them.
    padded_size = math.ceil(len(plaintext) / _CONTENT_STEP_BYTES) * _CONTENT_STEP_BYTES
    ciphertext = AESGCM(_derive_key(answers, salt, iterations)).encrypt(
        nonce, plaintext.ljust(padded_size), f"casefile:v{FORMAT_VERSION}:{number}".encode()
    )
    return EncryptedStage(salt=salt, nonce=nonce, ciphertext=ciphertext)


def _derive_key(answers: Sequence[str], salt: bytes, iterations: int) -> bytes:
    kdf = PBKDF2HMAC(algorithm=SHA256(), length=_KEY_BYTES, salt=salt, iterations=iterations)
    return kdf.derive("\n".join(answers).encode())
