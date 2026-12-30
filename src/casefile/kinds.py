# ruff: noqa: RUF001 - Cyrillic alphabet and note names
"""Letter shifts, note names and shuffling behind the puzzle kinds.

``templates/app.js`` holds the browser side: the same alphabets and the same
note names. Change both files together.
"""

import secrets
from collections.abc import Sequence
from itertools import cycle
from string import ascii_lowercase

RUSSIAN_LETTERS = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
LATIN_LETTERS = ascii_lowercase

NOTES = ("до", "ре", "ми", "фа", "соль", "ля", "си", "до2")


def holds_letters(text: str, alphabet: str) -> bool:
    """Tell whether the text holds a letter of the alphabet in either case."""
    return not set(text).isdisjoint(alphabet + alphabet.upper())


def shift_letters(text: str, shift: int) -> str:
    """Apply a Caesar shift to Russian and Latin letters.

    Each letter moves within its own alphabet and keeps its case. Every other
    character stays.
    """
    table: dict[int, int] = {}
    for alphabet in (RUSSIAN_LETTERS, LATIN_LETTERS):
        offset = shift % len(alphabet)
        shifted = alphabet[offset:] + alphabet[:offset]
        table |= str.maketrans(alphabet + alphabet.upper(), shifted + shifted.upper())
    return text.translate(table)


def shift_by_key(text: str, key: str) -> str:
    """Encrypt the letters of the key's alphabet with a key word (Vigenere).

    Each of them moves forward by the alphabet index of the next key letter and
    keeps its case. Every other character stays and takes no key letter. The key
    holds letters of one alphabet, in either case.
    """
    alphabet = RUSSIAN_LETTERS if holds_letters(key, RUSSIAN_LETTERS) else LATIN_LETTERS
    shifts = cycle([alphabet.index(letter) for letter in key.lower()])

    def move(char: str) -> str:
        for letters in (alphabet, alphabet.upper()):
            if char in letters:
                return letters[(letters.index(char) + next(shifts)) % len(letters)]
        return char

    return "".join(map(move, text))


def shuffle_items(items: Sequence[str]) -> tuple[tuple[str, ...], str]:
    """Shuffle different items and return them with the answer that sorts them.

    The answer lists the 1-based positions in the shuffled list, in the order
    of ``items``. The result is never in the original order, so at least two
    items are necessary.
    """
    original = list(range(len(items)))
    shuffled = original.copy()
    while shuffled == original:
        secrets.SystemRandom().shuffle(shuffled)
    answer = " ".join(str(shuffled.index(index) + 1) for index in original)
    return tuple(items[index] for index in shuffled), answer
