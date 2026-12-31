"""Read and validate a quest definition.

Error messages name the position of a problem and never the offending value:
the value can be quest text or an answer. This includes unknown key names,
because a misplaced quote can turn quest text into a key.
"""

import re
import tomllib
import unicodedata
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import TypeGuard

from casefile.content import content_to_json, scenes_to_json
from casefile.crypto import normalize_answer
from casefile.kinds import (
    LATIN_LETTERS,
    NOTES,
    RUSSIAN_LETTERS,
    holds_letters,
    shift_by_key,
    shift_letters,
    shuffle_items,
)
from casefile.model import (
    HEROES,
    PLACES,
    STAMPS,
    Cast,
    CipherWidget,
    EnvelopeWidget,
    FinalMessage,
    Line,
    LockSymbol,
    LockWidget,
    LogicWidget,
    MelodyWidget,
    OrderWidget,
    Puzzle,
    Quest,
    Scene,
    Trip,
    Widget,
)

_TOML_ERROR_POSITION = re.compile(r"\(at (line \d+, column \d+|end of document)\)$")

# Only characters that every Unicode version maps the same way may reach the key
# derivation: the browser can ship other Unicode tables than the build machine.
_ANSWER = re.compile(r"[A-Za-zА-Яа-яЁё0-9 ]+")  # noqa: RUF001
_LATIN = re.compile(r"[A-Za-z]")
_CYRILLIC = re.compile(r"[А-Яа-яЁё]")  # noqa: RUF001
_WORD = re.compile(r"[A-Za-z]+|[А-Яа-яЁё]+")  # noqa: RUF001
# The page folds "ё" in the key field, so a key with this letter could never match.
_CIPHER_KEY = re.compile(r"[A-Za-z]{3,16}|[А-Яа-я]{3,16}")  # noqa: RUF001

# In characters. Longer strings do not fit the widgets on a phone; an emoji can
# take ten characters and more.
_MAX_GRID_LABEL = 24
_MAX_GLYPH = 12
_MAX_WRITTEN_GLYPH = 3
_MAX_BELL_LABEL = 4
_MAX_FINAL_LABEL = 40
_MAX_SIGNATURE = 60

# ``templates/app.js`` holds the first two limits for the own variants of the player.
_MAX_COUNTRY = 30
_MAX_STYLE = 40
_MAX_PASS_LINE = 30
# ``templates/app.js`` adds a button with this text to the options.
_OWN_VARIANT = "Свой вариант"
_MAX_INTRO_TITLE = 40
_MAX_INTRO = 600
_TRIP_YEARS = range(2026, 2101)

_MAX_HERO_NAME = 20
_MAX_SCENES = 3
_MAX_SCENE_LINES = 6
_MAX_LINE = 200
# The values of these keys in the JSON form are not text of the definition.
_STRUCTURE_KEYS = frozenset({"kind", "place", "cast", "who"})

# The answer of an envelope puzzle is the only one that keeps the final message
# private, so it must be a phrase.
_MIN_ENVELOPE_WORDS = 4
_MIN_ENVELOPE_WORD = 3

# Unicode calls these letters, but they show nothing.
_HANGUL_FILLERS = frozenset("\u115f\u1160\u3164\uffa0")

# They select the text form or the emoji form of a character and are invisible.
_VARIATION_SELECTORS = re.compile("[\ufe0e\ufe0f]")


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
        # integers; deep nesting exhausts the recursive parser. The original
        # message can quote the file, so drop it.
        except (ValueError, RecursionError) as error:
            position = _TOML_ERROR_POSITION.search(str(error))
            suffix = f" (at {position[1]})" if position else ""
            raise QuestError(f"not a valid TOML file{suffix}") from None
    return parse_quest(data)


def parse_quest(data: Mapping[str, object]) -> Quest:
    """Validate parsed TOML data and convert it to a quest.

    The items of an ``order`` puzzle get a new random order in every call.

    Raises:
        QuestError: The data does not describe a valid quest.
    """
    _check_keys(data, ("title", "puzzle", "final", "cast"), "quest")
    title = _text(data, "title", "quest")

    tables = data.get("puzzle")
    if not isinstance(tables, list) or not tables:
        raise QuestError("quest: at least one [[puzzle]] table is required")
    puzzles = tuple(
        _parse_puzzle(table, f"puzzle {number}") for number, table in enumerate(tables, start=1)
    )
    _check_envelope_place(puzzles)
    final = _parse_final(data.get("final"))
    cast = _parse_cast(data["cast"]) if "cast" in data else Cast()
    # The page holds the message of a cipher only in a form that is easy to break.
    first = puzzles[0].widget
    message = [tables[0]["cipher"]["message"]] if isinstance(first, CipherWidget) else []
    _check_public_names(title, puzzles[0], cast, message)
    return Quest(title=title, puzzles=puzzles, final=final, cast=cast)


def _check_envelope_place(puzzles: tuple[Puzzle, ...]) -> None:
    numbers = [
        number
        for number, puzzle in enumerate(puzzles, start=1)
        if isinstance(puzzle.widget, EnvelopeWidget)
    ]
    if len(numbers) > 1:
        raise QuestError("quest: at most one puzzle can have kind 'envelope'")
    if numbers and numbers != [len(puzzles)]:
        raise QuestError(
            f"puzzle {numbers[0]}: kind 'envelope' is allowed only for the last puzzle"
        )


def _parse_puzzle(data: object, where: str) -> Puzzle:
    if isinstance(data, dict) and "envelope" in data:
        raise QuestError(f"{where}: kind 'envelope' has no parameter table")
    allowed = ("title", "text", "kind", "hint", "answer", *_WIDGET_PARSERS, "before", "after")
    table = _table(data, allowed, where)
    title = _text(table, "title", where)
    text = _text(table, "text", where)
    hint = _text(table, "hint", where) if "hint" in table else None
    widget, derived_answer = _parse_widget(table, where)

    if derived_answer is None:
        answer = _text(table, "answer", where)
    elif "answer" in table:
        raise QuestError(f"{where}: 'answer' is not allowed: the build derives it for this kind")
    else:
        answer = derived_answer
    _check_answer(answer, where)
    if isinstance(widget, EnvelopeWidget):
        _check_envelope_answer(answer, where)
    return Puzzle(
        title=title,
        text=text,
        answer=answer,
        hint=hint,
        widget=widget,
        before=_parse_scenes(table, "before", where),
        after=_parse_scenes(table, "after", where),
    )


def _parse_scenes(table: Mapping[str, object], key: str, where: str) -> tuple[Scene, ...]:
    entries = table.get(key, [])
    if not isinstance(entries, list) or len(entries) > _MAX_SCENES:
        raise QuestError(f"{where}: '{key}' must be a list of at most {_MAX_SCENES} tables")
    return tuple(
        _parse_scene(entry, f"{where}, '{key}' scene {number}")
        for number, entry in enumerate(entries, start=1)
    )


def _parse_scene(data: object, where: str) -> Scene:
    table = _table(data, ("place", "cast", "lines"), where)
    place = table.get("place")
    if not isinstance(place, str) or place not in PLACES:
        raise QuestError(f"{where}: 'place' must be one of: {', '.join(PLACES)}")
    heroes = table.get("cast")
    # The membership test comes first: a set cannot hold every TOML value.
    if (
        not isinstance(heroes, list)
        or not heroes
        or not all(hero in HEROES for hero in heroes)
        or len(set(heroes)) < len(heroes)
    ):
        raise QuestError(
            f"{where}: 'cast' must be a list of 1 to {len(HEROES)} different heroes from:"
            f" {', '.join(HEROES)}"
        )
    lines = table.get("lines")
    if not isinstance(lines, list) or len(lines) not in range(1, _MAX_SCENE_LINES + 1):
        raise QuestError(f"{where}: 'lines' must be a list of 1 to {_MAX_SCENE_LINES} tables")
    return Scene(
        place=place,
        cast=tuple(heroes),
        lines=tuple(
            _parse_line(line, heroes, f"{where}, line {number}")
            for number, line in enumerate(lines, start=1)
        ),
    )


def _parse_line(data: object, heroes: list[str], where: str) -> Line:
    table = _table(data, ("who", "text", "name"), where)
    # An empty or absent "who" is the narrator.
    who = table.get("who", "")
    if who != "" and who not in heroes:
        raise QuestError(f"{where}: 'who' must be empty or a hero from the 'cast' of the scene")
    return Line(
        text=_limited_text(table, "text", where, _MAX_LINE),
        who=str(who) or None,
        name=_short_text(table, "name", where, _MAX_HERO_NAME),
    )


def _parse_cast(data: object) -> Cast:
    where = "cast"
    table = _table(data, HEROES, where)
    names = {hero: _limited_text(table, hero, where, _MAX_HERO_NAME) for hero in table}
    for hero, name in names.items():
        # The check of the public part compares folded text.
        if not _fold(name):
            raise QuestError(f"{where}: '{hero}' must hold a Latin or Russian letter or a digit")
    return Cast(**names)


def _check_public_names(title: str, first: Puzzle, cast: Cast, clear: list[str]) -> None:
    """Reject a name of the cast in the part of the page that anyone can read."""
    # Without default names the JSON form holds only text of the definition.
    shown = content_to_json(first) | scenes_to_json(first.before, names={})
    public = [title, *clear, *_texts(shown)]
    texts = [_fold(text) for text in public]
    for hero, name in cast.names().items():
        if any(_fold(name) in text for text in texts):
            raise QuestError(
                f"cast: the name of '{hero}' occurs in the public part of the page:"
                " the title, the first puzzle or the scenes before it"
            )


def _fold(text: str) -> str:
    """Return ``text`` as the check of the public part compares it.

    Format characters, combining marks, Hangul fillers and control characters other
    than whitespace do not count. The answers do not use this form: the browser mirrors
    only ``normalize_answer``.
    """
    kept: list[str] = []
    for char in unicodedata.normalize("NFD", "".join(filter(_counts, text))):
        # A decomposed "й" is "и" with a breve, and it is a letter of its own.
        breve = char == "\u0306" and kept and kept[-1] in ("и", "И")
        if unicodedata.category(char) not in ("Mn", "Me", "Mc") or breve:
            kept.append(char)
    return normalize_answer(unicodedata.normalize("NFC", "".join(kept)))


def _counts(char: str) -> bool:
    """Tell if the character can be a part of a name; the marks are checked later."""
    category = unicodedata.category(char)
    if category == "Cc":
        return char.isspace()
    return category != "Cf" and char not in _HANGUL_FILLERS


def _texts(value: object) -> Iterator[str]:
    """Yield the strings of the definition in the JSON form of a puzzle."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in _STRUCTURE_KEYS:
                yield from _texts(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _texts(item)


def _parse_widget(table: Mapping[str, object], where: str) -> tuple[Widget | None, str | None]:
    """Return the widget and, if its parameters define the answer, the answer."""
    kind = table.get("kind", "text")
    kinds = ("text", *_WIDGET_PARSERS, "envelope")
    if not isinstance(kind, str) or kind not in kinds:
        raise QuestError(f"{where}: 'kind' must be one of: {', '.join(kinds)}")
    for name in _WIDGET_PARSERS:
        if name in table and name != kind:
            raise QuestError(f"{where}: the table '{name}' needs kind '{name}'")
    if kind == "text":
        return None, None
    if kind == "envelope":
        return EnvelopeWidget(), None
    if kind not in table:
        raise QuestError(f"{where}: kind '{kind}' needs a [puzzle.{kind}] table")
    return _WIDGET_PARSERS[kind](table[kind], f"{where}, {kind}")


def _parse_cipher(data: object, where: str) -> tuple[Widget, None]:
    table = _table(data, ("message", "shift", "key"), where)
    message = _text(table, "message", where)
    if ("shift" in table) == ("key" in table):
        raise QuestError(f"{where}: exactly one of 'shift' and 'key' is required")
    if "key" in table:
        ciphertext = _encrypt_with_key(message, table["key"], where)
        return CipherWidget(ciphertext=ciphertext, keyed=True), None
    return CipherWidget(ciphertext=_encrypt_with_shift(message, table["shift"], where)), None


def _encrypt_with_key(message: str, key: object, where: str) -> str:
    if not isinstance(key, str) or not _CIPHER_KEY.fullmatch(key):
        raise QuestError(
            f"{where}: 'key' must be one word of 3 to 16 letters,"
            " only Latin or only Russian without 'ё'"
        )
    alphabet = RUSSIAN_LETTERS if holds_letters(key, RUSSIAN_LETTERS) else LATIN_LETTERS
    if set(key.lower()) == {alphabet[0]}:
        raise QuestError(
            f"{where}: 'key' must not hold only the first letter of the alphabet:"
            " it changes nothing"
        )
    if not holds_letters(message, alphabet):
        raise QuestError(
            f"{where}: 'message' must hold at least one letter of the alphabet of 'key'"
        )
    ciphertext = shift_by_key(message, key)
    # The first letter of the alphabet moves nothing, so a short message can meet only
    # such letters of the key.
    if ciphertext == message:
        raise QuestError(f"{where}: 'key' does not change the message")
    return ciphertext


def _encrypt_with_shift(message: str, shift: object, where: str) -> str:
    # TOML booleans arrive as bool, a subclass of int.
    if not isinstance(shift, int) or isinstance(shift, bool):
        raise QuestError(f"{where}: 'shift' must be an integer")

    alphabets = [
        letters for letters in (RUSSIAN_LETTERS, LATIN_LETTERS) if holds_letters(message, letters)
    ]
    if not alphabets:
        raise QuestError(f"{where}: 'message' must hold at least one Russian or Latin letter")
    for letters in alphabets:
        if shift % len(letters) == 0:
            raise QuestError(
                f"{where}: 'shift' must not be a multiple of the alphabet size, {len(letters)}"
            )
    # The control on the page has one step per Russian letter. Outside its range
    # no single step decodes both alphabets.
    if len(alphabets) > 1 and not 0 < shift < len(RUSSIAN_LETTERS):
        raise QuestError(
            f"{where}: 'shift' must be from 1 to {len(RUSSIAN_LETTERS) - 1}"
            " if 'message' holds Russian and Latin letters"
        )
    return shift_letters(message, shift)


def _parse_logic(data: object, where: str) -> tuple[Widget, None]:
    table = _table(data, ("rows", "columns", "clues"), where)
    rows, columns = (
        _strings(table, key, where, 2, 6, longest=_MAX_GRID_LABEL, different=True)
        for key in ("rows", "columns")
    )
    clues = table.get("clues")
    if not isinstance(clues, list) or not clues or not all(map(_is_text, clues)):
        raise QuestError(f"{where}: 'clues' must be a list of one or more non-empty strings")
    return LogicWidget(rows=rows, columns=columns, clues=tuple(clues)), None


def _parse_lock(data: object, where: str) -> tuple[Widget, str]:
    table = _table(data, ("symbols", "combination"), where)
    entries = table.get("symbols")
    if not isinstance(entries, list) or len(entries) not in range(3, 9):
        raise QuestError(f"{where}: 'symbols' must be a list of 3 to 8 tables")
    symbols = tuple(
        _parse_symbol(entry, f"{where}, symbol {number}")
        for number, entry in enumerate(entries, start=1)
    )
    for key, values in (
        ("glyph", {_VARIATION_SELECTORS.sub("", symbol.glyph).strip() for symbol in symbols}),
        ("name", {normalize_answer(symbol.name) for symbol in symbols}),
    ):
        if len(values) < len(symbols):
            raise QuestError(f"{where}: every symbol needs a different '{key}'")

    names = [symbol.name for symbol in symbols]
    combination = table.get("combination")
    if (
        not isinstance(combination, list)
        or len(combination) not in range(3, 7)
        or not all(name in names for name in combination)
    ):
        raise QuestError(f"{where}: 'combination' must be a list of 3 to 6 names from 'symbols'")
    if set(combination) == {names[0]}:
        raise QuestError(
            f"{where}: 'combination' must not hold only the first symbol: every dial starts at it"
        )
    return LockWidget(symbols=symbols, dials=len(combination)), " ".join(combination)


def _parse_symbol(data: object, where: str) -> LockSymbol:
    table = _table(data, ("glyph", "name"), where)
    glyph = _text(table, "glyph", where)
    if len(glyph) > _MAX_GLYPH:
        raise QuestError(f"{where}: 'glyph' can hold at most {_MAX_GLYPH} characters")
    if len(glyph) > _MAX_WRITTEN_GLYPH and any(map(str.isalnum, glyph)):
        raise QuestError(
            f"{where}: 'glyph' with a letter or a digit can hold"
            f" at most {_MAX_WRITTEN_GLYPH} characters"
        )
    name = _text(table, "name", where)
    if not _WORD.fullmatch(name):
        raise QuestError(f"{where}: 'name' must be one word of only Latin or only Russian letters")
    return LockSymbol(glyph=glyph, name=name)


def _parse_melody(data: object, where: str) -> tuple[Widget, str]:
    table = _table(data, ("notes", "labels"), where)
    notes = table.get("notes")
    if (
        not isinstance(notes, list)
        or len(notes) not in range(3, 17)
        or not all(note in NOTES for note in notes)
    ):
        allowed = " ".join(NOTES)
        raise QuestError(f"{where}: 'notes' must be a list of 3 to 16 notes from: {allowed}")
    labels = tuple(str(number) for number in range(1, len(NOTES) + 1))
    if "labels" in table:
        labels = _strings(table, "labels", where, len(NOTES), len(NOTES), longest=_MAX_BELL_LABEL)
    return MelodyWidget(labels=labels, length=len(notes)), " ".join(notes)


def _parse_order(data: object, where: str) -> tuple[Widget, str]:
    table = _table(data, ("items",), where)
    # Equal items would have only one accepted order that nobody can see.
    items = _strings(table, "items", where, 3, 8, different=True)
    shuffled, answer = shuffle_items(items)
    return OrderWidget(items=shuffled), answer


_WIDGET_PARSERS: Mapping[str, Callable[[object, str], tuple[Widget, str | None]]] = {
    "cipher": _parse_cipher,
    "logic": _parse_logic,
    "lock": _parse_lock,
    "melody": _parse_melody,
    "order": _parse_order,
}


def _check_answer(answer: str, where: str) -> None:
    # A valid answer cannot be empty after normalization: it holds at least one
    # letter or digit.
    if not _ANSWER.fullmatch(answer):
        raise QuestError(
            f"{where}: 'answer' can hold only Latin letters, Russian letters, digits 0-9 and spaces"
        )
    if any(_LATIN.search(word) and _CYRILLIC.search(word) for word in answer.split()):
        raise QuestError(f"{where}: 'answer' mixes Latin and Cyrillic letters in one word")


def _check_envelope_answer(answer: str, where: str) -> None:
    # The key derivation sees the normalized words, so compare these.
    words = normalize_answer(answer).split()
    if len(words) < _MIN_ENVELOPE_WORDS:
        raise QuestError(
            f"{where}: 'answer' for kind 'envelope' must have at least {_MIN_ENVELOPE_WORDS} words"
        )
    if any(len(word) < _MIN_ENVELOPE_WORD for word in words):
        raise QuestError(
            f"{where}: every word of 'answer' for kind 'envelope'"
            f" must have at least {_MIN_ENVELOPE_WORD} characters"
        )
    if len(set(words)) < len(words):
        raise QuestError(f"{where}: 'answer' for kind 'envelope' must not repeat a word")
    # On paper a Latin word can look like a Cyrillic one. Digits belong to no script.
    if _LATIN.search(answer) and _CYRILLIC.search(answer):
        raise QuestError(
            f"{where}: all words of 'answer' for kind 'envelope' must use one script,"
            " Latin or Cyrillic"
        )


def _parse_final(data: object) -> FinalMessage:
    where = "final"
    table = _table(data, ("title", "text", "label", "signature", "stamp", "trip"), where)
    title = _text(table, "title", where)
    text = _text(table, "text", where)
    label = _short_text(table, "label", where, _MAX_FINAL_LABEL)
    signature = _short_text(table, "signature", where, _MAX_SIGNATURE)
    stamp = table.get("stamp", STAMPS[0])
    if not isinstance(stamp, str) or stamp not in STAMPS:
        raise QuestError(f"{where}: 'stamp' must be one of: {', '.join(STAMPS)}")
    trip = _parse_trip(table["trip"], f"{where}, trip") if "trip" in table else None
    return FinalMessage(
        title=title, text=text, label=label, signature=signature, stamp=stamp, trip=trip
    )


def _parse_trip(data: object, where: str) -> Trip:
    table = _table(
        data,
        ("year", "countries", "styles", "origin", "passengers", "intro_title", "intro"),
        where,
    )
    year = table.get("year")
    # A float can be equal to an integer of the range.
    if not isinstance(year, int) or year not in _TRIP_YEARS:
        raise QuestError(
            f"{where}: 'year' must be an integer from {_TRIP_YEARS[0]} to {_TRIP_YEARS[-1]}"
        )
    if ("intro_title" in table) != ("intro" in table):
        raise QuestError(f"{where}: 'intro_title' and 'intro' must be used together")
    return Trip(
        year=year,
        countries=_options(table, "countries", where, _MAX_COUNTRY),
        styles=_options(table, "styles", where, _MAX_STYLE),
        origin=_limited_text(table, "origin", where, _MAX_PASS_LINE),
        passengers=_strings(table, "passengers", where, 1, 2, longest=_MAX_PASS_LINE),
        intro_title=_short_text(table, "intro_title", where, _MAX_INTRO_TITLE),
        intro=_short_text(table, "intro", where, _MAX_INTRO),
    )


def _options(table: Mapping[str, object], key: str, where: str, longest: int) -> tuple[str, ...]:
    options = _strings(table, key, where, 2, 6, longest=longest, different=True)
    if any(" ".join(option.split()).lower() == _OWN_VARIANT.lower() for option in options):
        raise QuestError(
            f"{where}: '{key}' must not hold '{_OWN_VARIANT}': the page adds this button"
        )
    return options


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
    if not _is_text(value):
        raise QuestError(f"{where}: '{key}' must be a non-empty string")
    return value


def _short_text(table: Mapping[str, object], key: str, where: str, longest: int) -> str | None:
    """Return an optional string of at most ``longest`` characters."""
    return _limited_text(table, key, where, longest) if key in table else None


def _limited_text(table: Mapping[str, object], key: str, where: str, longest: int) -> str:
    value = _text(table, key, where)
    if len(value) > longest:
        raise QuestError(f"{where}: '{key}' can hold at most {longest} characters")
    return value


def _is_text(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def _strings(
    table: Mapping[str, object],
    key: str,
    where: str,
    fewest: int,
    most: int,
    *,
    longest: int | None = None,
    different: bool = False,
) -> tuple[str, ...]:
    """Return a list of ``fewest`` to ``most`` non-empty strings."""
    values = table.get(key)
    if (
        not isinstance(values, list)
        or not fewest <= len(values) <= most
        or not all(map(_is_text, values))
        or (longest is not None and any(len(value) > longest for value in values))
        or (different and len({" ".join(value.split()) for value in values}) < len(values))
    ):
        count = f"{fewest} to {most}" if fewest < most else f"{most}"
        rule = f"a list of {count} {'different ' if different else ''}non-empty strings"
        limit = "" if longest is None else f" of at most {longest} characters"
        raise QuestError(f"{where}: '{key}' must be {rule}{limit}")
    return tuple(values)
