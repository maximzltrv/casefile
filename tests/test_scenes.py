# ruff: noqa: RUF001 - Cyrillic test data
"""The story scenes between the puzzles: definition, placement and the page."""

import json
import re
from collections.abc import Callable
from typing import Any

import pytest

from casefile.loader import QuestError, load_quest, parse_quest
from casefile.model import (
    HEROES,
    PLACES,
    Cast,
    FinalMessage,
    Line,
    Puzzle,
    Quest,
    Scene,
    Trip,
)
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Page, parse_page, storage_key

RunApp = Callable[..., Any]
Action = tuple[str, ...]

NEXT, TAP = ("click", "Дальше"), ("tap",)
# The input guard after the last scene ends.
WAIT = ("wait",)
RESTART = (("click", "Начать заново"), ("click", "Да, стереть"))
FIRST = (("type", "раз"), ("submit",))
SECOND = (("type", "два"), ("submit",))


def scene(text: str, place: str = "hall", who: str | None = None) -> Scene:
    return Scene(place, ("detective",), (Line(text, who),))


OPENING = Scene(
    "outside",
    ("detective", "dog"),
    (Line("Ночь."), Line("Идём.", "detective"), Line("Гав!", "dog", "Щенок")),
)
MIDDLE = Scene("lobby", ("detective", "guest", "dog"), (Line("Привет.", "guest"),))
QUEST = Quest(
    "Квест",
    (
        Puzzle("Дверь 1", "Текст 1", "раз", before=(OPENING,), after=(scene("После 1"),)),
        Puzzle("Дверь 2", "Текст 2", "два", before=(MIDDLE,), after=(scene("После 2", "office"),)),
    ),
    FinalMessage("Финал", "Конец"),
    Cast(detective="Метелица", guest="Ёлкин"),
)


def build(quest: Quest) -> Page:
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


@pytest.fixture(scope="module")
def page() -> Page:
    return build(QUEST)


def drive(run_app: RunApp, page: Page, *actions: Action, **options: object) -> dict[str, Any]:
    result: dict[str, Any] = run_app("drive", **page.as_request(), actions=actions, **options)
    return result


def saved(page: Page, **values: object) -> dict[str, str]:
    text = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    return {storage_key(page): text}


def stored_value(result: dict[str, Any], page: Page) -> Any:
    return json.loads(result["storage"][storage_key(page)])


def words(state: dict[str, Any]) -> str | None:
    return None if state["scene"] is None else state["scene"]["text"]


# The definition.


def definition(**puzzle: object) -> dict[str, Any]:
    return {
        "title": "Квест",
        "puzzle": [{"title": "Дверь", "text": "Где?", "answer": "ключ", **puzzle}],
        "final": {"title": "Финал", "text": "Конец"},
    }


def scene_table(**changes: object) -> dict[str, Any]:
    table = {"place": "hall", "cast": ["detective"], "lines": [{"text": "Тихо."}]}
    return table | changes


def with_line(**keys: object) -> dict[str, Any]:
    return definition(before=[scene_table(lines=[{"text": "Тихо.", **keys}])])


def parsed_line(**keys: object) -> Line:
    return parse_quest(with_line(**keys)).puzzles[0].before[0].lines[0]


def test_definition_becomes_scenes() -> None:
    data = definition(
        before=[scene_table()],
        after=[
            scene_table(
                place="office",
                cast=["dog", "guest"],
                lines=[{"who": "dog", "text": "Гав!", "name": "Щенок"}],
            )
        ],
    ) | {"cast": {"guest": "Ёлкин"}}

    quest = parse_quest(data)

    (before,) = quest.puzzles[0].before
    (after,) = quest.puzzles[0].after
    assert (before.place, before.cast, before.lines[0].who) == ("hall", ("detective",), None)
    assert (after.place, after.cast) == ("office", ("dog", "guest"))
    assert (after.lines[0].who, after.lines[0].name) == ("dog", "Щенок")
    assert quest.cast.names() == {"guest": "Ёлкин"}


def test_quest_without_scenes_has_none() -> None:
    quest = parse_quest(definition())

    assert (quest.puzzles[0].before, quest.puzzles[0].after, quest.cast) == ((), (), Cast())


def test_limits_are_inclusive() -> None:
    line = {"who": "dog", "text": "а" * 200, "name": "б" * 20}
    full = scene_table(cast=list(HEROES), lines=[line] * 6)
    data = definition(before=[full] * 3, after=[]) | {"cast": {hero: "я" * 20 for hero in HEROES}}

    quest = parse_quest(data)

    assert len(quest.puzzles[0].before) == 3
    assert len(quest.puzzles[0].before[0].lines) == 6
    assert quest.puzzles[0].after == ()


@pytest.mark.parametrize("who", [{}, {"who": ""}])
def test_narrator_has_no_hero(who: dict[str, str]) -> None:
    assert parsed_line(**who).who is None


LIST = "puzzle 1: 'before' must be a list of at most 3 tables"
SCENE = "puzzle 1, 'before' scene 1"
CAST = f"{SCENE}: 'cast' must be a list of 1 to 3 different heroes from: detective, guest, dog"
LINES = f"{SCENE}: 'lines' must be a list of 1 to 6 tables"
PLACE = f"{SCENE}: 'place' must be one of: outside, lobby, office, hall"
LINE = f"{SCENE}, line 1"
WHO = f"{LINE}: 'who' must be empty or a hero from the 'cast' of the scene"
SECRET = "тайна"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (definition(before=SECRET), LIST),
        (definition(before={}), LIST),
        (definition(before=[scene_table()] * 4), LIST),
        (definition(after=[scene_table()] * 4), LIST.replace("before", "after")),
        (definition(before=[SECRET]), f"{SCENE}: a table is required"),
        (
            definition(before=[scene_table(**{SECRET: 1})]),
            f"{SCENE}: unknown key; allowed keys: place, cast, lines",
        ),
        (definition(before=[scene_table(place=SECRET)]), PLACE),
        (definition(before=[scene_table(place=["hall"])]), PLACE),
        (definition(before=[{"cast": ["dog"], "lines": [{"text": "а"}]}]), PLACE),
        (definition(before=[scene_table(cast="dog")]), CAST),
        (definition(before=[scene_table(cast=[])]), CAST),
        (definition(before=[scene_table(cast=[SECRET])]), CAST),
        (definition(before=[scene_table(cast=[["dog"]])]), CAST),
        (definition(before=[scene_table(cast=["dog", "dog"])]), CAST),
        (definition(before=[scene_table(lines=[])]), LINES),
        (definition(before=[scene_table(lines=SECRET)]), LINES),
        (definition(before=[scene_table(lines=[{"text": "а"}] * 7)]), LINES),
        (definition(before=[scene_table(lines=[SECRET])]), f"{LINE}: a table is required"),
        (with_line(**{SECRET: 1}), f"{LINE}: unknown key; allowed keys: who, text, name"),
        (with_line(who=SECRET), WHO),
        # A hero who is not on the picture.
        (with_line(who="guest"), WHO),
        (with_line(who=1), WHO),
        (with_line(text=""), f"{LINE}: 'text' must be a non-empty string"),
        (with_line(text="а" * 201), f"{LINE}: 'text' can hold at most 200 characters"),
        (with_line(name=" "), f"{LINE}: 'name' must be a non-empty string"),
        (with_line(name="а" * 21), f"{LINE}: 'name' can hold at most 20 characters"),
        (definition() | {"cast": SECRET}, "cast: a table is required"),
        (
            definition() | {"cast": {SECRET: "а"}},
            "cast: unknown key; allowed keys: detective, guest, dog",
        ),
        (definition() | {"cast": {"dog": 1}}, "cast: 'dog' must be a non-empty string"),
        (definition() | {"cast": {"dog": "а" * 21}}, "cast: 'dog' can hold at most 20 characters"),
        (
            definition() | {"cast": {"guest": "?!"}},
            "cast: 'guest' must hold a Latin or Russian letter or a digit",
        ),
    ],
)
def test_invalid_scene_definition(data: dict[str, Any], message: str) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(data)

    assert str(caught.value) == message


# The names of the cast stay out of the public part.

NAME = "Ёлочкин"
# The check reads text as the answers are read: case, "ё" and punctuation do not count.
HIDDEN = "здесь был ЕЛОЧКИН!"
LEAK = (
    "cast: the name of 'guest' occurs in the public part of the page:"
    " the title, the first puzzle or the scenes before it"
)
LOCK = {
    "symbols": [{"glyph": "1", "name": "раз"}, {"glyph": "2", "name": "Ёлочкин"},
                {"glyph": "3", "name": "три"}],
    "combination": ["Ёлочкин", "раз", "три"],
}  # fmt: skip


def public_change(change: str) -> dict[str, Any]:
    data = definition()
    puzzle = data["puzzle"][0]
    if change == "title":
        data["title"] = HIDDEN
    elif change in ("puzzle title", "text", "hint"):
        puzzle[change.removeprefix("puzzle ")] = HIDDEN
    elif change == "line":
        puzzle["before"] = [scene_table(lines=[{"text": HIDDEN}])]
    elif change == "name plate":
        puzzle["before"] = [scene_table(lines=[{"text": "а", "name": NAME}])]
    else:
        del puzzle["answer"]
        puzzle.update(kind="lock", lock=LOCK)
    return data | {"cast": {"guest": NAME}}


@pytest.mark.parametrize(
    "change", ["title", "puzzle title", "text", "hint", "line", "name plate", "widget"]
)
def test_cast_name_in_the_public_part_is_rejected(change: str) -> None:
    with pytest.raises(QuestError) as caught:
        parse_quest(public_change(change))

    assert str(caught.value) == LEAK


@pytest.mark.parametrize("cipher", [{"shift": 3}, {"key": "ключ"}])
def test_cast_name_in_the_first_cipher_message_is_rejected(cipher: dict[str, Any]) -> None:
    data = definition()
    del data["puzzle"][0]["answer"]
    data["puzzle"][0] |= {"answer": "раз", "kind": "cipher"}
    data["puzzle"][0]["cipher"] = {"message": HIDDEN, **cipher}
    data |= {"cast": {"guest": NAME}}

    with pytest.raises(QuestError) as caught:
        parse_quest(data)

    assert str(caught.value) == LEAK


def test_cast_name_in_a_later_cipher_message_is_allowed() -> None:
    data = definition()
    cipher = {"message": HIDDEN, "shift": 3}
    data["puzzle"].append(
        {"title": "т", "text": "т", "answer": "два", "kind": "cipher", "cipher": cipher}
    )
    data |= {"cast": {"guest": NAME}}

    assert parse_quest(data).cast.guest == NAME


@pytest.mark.parametrize(
    "mark",
    ["\u0301", "\u00ad", "\u200b"],
    ids=["stress mark", "soft hyphen", "zero width space"],
)
@pytest.mark.parametrize("marked", ["text", "name"])
def test_invisible_character_does_not_hide_a_cast_name(mark: str, marked: str) -> None:
    hidden = NAME[:3] + mark + NAME[3:]
    data = definition()
    data["puzzle"][0]["text"] = hidden if marked == "text" else NAME
    data |= {"cast": {"guest": hidden if marked == "name" else NAME}}

    with pytest.raises(QuestError) as caught:
        parse_quest(data)

    assert str(caught.value) == LEAK


@pytest.mark.parametrize(
    "ignored",
    ["\u20dd", "\u0903", "\u115f", "\u1160", "\u3164", "\uffa0", "\x01", "\x7f", "\x9f"],
    ids=lambda char: f"U+{ord(char):04X}",
)
def test_character_that_shows_nothing_does_not_hide_a_cast_name(ignored: str) -> None:
    data = definition()
    data["puzzle"][0]["text"] = NAME[:3] + ignored + NAME[3:]
    data |= {"cast": {"guest": NAME}}

    with pytest.raises(QuestError) as caught:
        parse_quest(data)

    assert str(caught.value) == LEAK


@pytest.mark.parametrize("space", ["\n", "\t", "\x1f", "\x85"], ids=repr)
def test_control_character_that_is_whitespace_still_separates(space: str) -> None:
    data = definition()
    data["puzzle"][0]["text"] = NAME[:3] + space + NAME[3:]
    data |= {"cast": {"guest": NAME}}

    assert parse_quest(data).cast.guest == NAME


@pytest.mark.parametrize(
    ("text", "found"),
    [("Йод", True), ("Йо\u0301д", True), ("Й\u0301од", True), ("Иод", False)],
)
def test_guard_keeps_the_short_i_as_its_own_letter(text: str, found: bool) -> None:
    data = definition()
    data["puzzle"][0]["text"] = text
    data |= {"cast": {"guest": "Йод"}}

    if found:
        with pytest.raises(QuestError):
            parse_quest(data)
    else:
        assert parse_quest(data).cast.guest == "Йод"


def test_cast_name_of_only_invisible_characters_is_rejected() -> None:
    data = definition()
    data |= {"cast": {"guest": "\u00ad\u0301"}}

    with pytest.raises(QuestError, match="must hold a Latin or Russian letter or a digit"):
        parse_quest(data)


def test_cast_name_is_allowed_in_the_encrypted_part() -> None:
    data: dict[str, Any] = definition(after=[scene_table(lines=[{"text": HIDDEN}])])
    data |= {"cast": {"guest": NAME}}
    data["puzzle"].append({"title": NAME, "text": NAME, "answer": "два"})
    data["final"]["text"] = NAME

    assert parse_quest(data).cast.guest == NAME


def test_cast_name_equal_to_a_key_of_the_page_format_is_allowed() -> None:
    # "guest" and "hall" are words of the JSON form, not text of the definition.
    data = definition(before=[scene_table(cast=["guest"], lines=[{"who": "guest", "text": "а"}])])
    data |= {"cast": {"guest": "guest", "dog": "hall", "detective": "puzzle"}}

    assert parse_quest(data).cast.dog == "hall"


# Placement and name plates.


def decrypted(run_app: RunApp, page: Page, *answers: str) -> list[dict[str, Any]]:
    attempts = [answers[:count] for count in range(1, len(answers) + 1)]
    results: list[dict[str, Any]] = run_app(
        "decrypt", script=page.script, payload=page.payload, attempts=attempts
    )
    return results


def test_scenes_are_placed_by_stage(run_app: RunApp, page: Page) -> None:
    first = page.payload["first"]
    second, final = decrypted(run_app, page, "раз", "два")

    assert first["scenes"] == [
        {
            "place": "outside",
            "cast": ["detective", "dog"],
            "lines": [
                {"text": "Ночь."},
                # A public scene takes no name of the cast by itself.
                {"text": "Идём.", "who": "detective", "name": "Детектив"},
                {"text": "Гав!", "who": "dog", "name": "Щенок"},
            ],
        }
    ]
    assert [(s["place"], s["lines"][0]["text"]) for s in second["scenes"]] == [
        ("hall", "После 1"),
        ("lobby", "Привет."),
    ]
    assert second["scenes"][1]["lines"] == [{"text": "Привет.", "who": "guest", "name": "Ёлкин"}]
    assert [(s["place"], s["lines"][0]["text"]) for s in final["scenes"]] == [("office", "После 2")]


def test_encrypted_scenes_take_neutral_names_without_a_cast_name(run_app: RunApp) -> None:
    lines = tuple(Line("а", hero) for hero in HEROES)
    quest = Quest(
        "Квест",
        (Puzzle("Дверь", "Где?", "раз", after=(Scene("hall", HEROES, lines),)),),
        FinalMessage("Финал", "Конец"),
        Cast(dog="Пряник"),
    )

    (final,) = decrypted(run_app, build(quest), "раз")

    names = [line["name"] for line in final["scenes"][0]["lines"]]
    assert names == ["Детектив", "Гость", "Пряник"]


def test_page_shows_no_encrypted_scene_and_no_cast_name() -> None:
    html = render_page(QUEST, iterations=FAST_ITERATIONS)

    for value in ("После 1", "После 2", "Привет.", "Метелица", "Ёлкин"):
        assert value not in html


def test_quest_without_scenes_has_no_scene_member(run_app: RunApp) -> None:
    quest = Quest("Квест", (Puzzle("Дверь", "Где?", "раз"),), FinalMessage("Финал", "Конец"))
    page = build(quest)
    result = drive(run_app, page, *FIRST)

    (final,) = decrypted(run_app, page, "раз")

    assert "scenes" not in page.payload["first"]
    assert "scenes" not in final
    assert [state["scene"] for state in result["states"]] == [None, None, None]
    assert stored_value(result, page) == {"answers": ["раз"]}


def test_browser_names_the_places_and_the_heroes_of_the_build(page: Page) -> None:
    for name, values in (("PLACES", PLACES), ("HEROES", HEROES)):
        (found,) = re.findall(rf"^const {name} = (\[.*\]);$", page.script, re.MULTILINE)
        assert tuple(json.loads(found)) == values
    ids = {element.attrs.get("id") for element in page.elements}
    symbols = {element.attrs["id"] for element in page.elements if element.tag == "symbol"}
    assert {f"place-{place}" for place in PLACES} | {f"hero-{hero}" for hero in HEROES} <= ids
    assert {f"bg-{place}" for place in PLACES} | {f"art-{hero}" for hero in HEROES} <= symbols


# The page.


@pytest.mark.parametrize("advance", [NEXT, TAP])
def test_scenes_advance_to_the_puzzle(run_app: RunApp, page: Page, advance: Action) -> None:
    result = drive(run_app, page, advance, advance, advance)

    start, second, third, puzzle = result["states"]
    assert start["scene"] == {
        "places": ["outside"],
        "heroes": ["detective", "dog"],
        # The narrator dims nobody.
        "dimmed": [],
        "name": None,
        "text": "Ночь.",
        "card": False,
    }
    assert second["scene"] == start["scene"] | {
        "dimmed": ["dog"],
        "name": "Детектив",
        "text": "Идём.",
    }
    assert third["scene"] == start["scene"] | {
        "dimmed": ["detective"],
        "name": "Щенок",
        "text": "Гав!",
    }
    assert (puzzle["scene"], puzzle["title"], puzzle["step"]) == (None, "Дверь 1", "Загадка 1 из 2")
    # The focus stays on the button through the scenes and moves to the title after them.
    assert [state["focused"] for state in result["states"]] == [
        None, "Дальше", "Дальше", "stage-title",
    ]  # fmt: skip
    for state in (start, second, third):
        assert state["buttons"] == ["Дальше"]
        assert (state["step"], state["spokenSteps"], state["message"]) == ("", [], "")
        assert (state["fieldVisible"], state["mascot"], state["hint"]) == (False, None, None)
    assert puzzle["mascot"] == ""
    assert result["storage"][storage_key(page)] == '{"answers":[],"seen":0}'


def test_whole_quest_plays_each_scene_once(run_app: RunApp, page: Page) -> None:
    actions = (NEXT, NEXT, NEXT, WAIT, *FIRST, NEXT, TAP, WAIT, *SECOND, NEXT)

    result = drive(run_app, page, *actions)

    assert [words(state) for state in result["states"] if state["scene"]] == [
        "Ночь.", "Идём.", "Гав!",
        "После 1", "Привет.",
        "После 2",
    ]  # fmt: skip
    after_first = result["states"][6]
    assert after_first["focused"] == "Дальше"
    assert after_first["buttons"] == ["Дальше", "Начать заново"]
    assert after_first["scene"]["places"] == ["hall"]
    assert after_first["scene"]["heroes"] == ["detective"]
    final = result["states"][-1]
    assert (final["title"], final["scene"], final["focused"]) == ("Финал", None, "stage-title")
    assert stored_value(result, page) == {"answers": ["раз", "два"], "seen": 2}


@pytest.mark.parametrize(
    ("values", "line"),
    [
        # In the middle of the first scenes and of the next ones: they start again.
        ({"answers": []}, "Ночь."),
        ({"answers": ["раз"], "seen": 0}, "После 1"),
        ({"answers": ["раз", "два"], "seen": 1}, "После 2"),
        # Progress of the page before the scenes.
        ({"answers": ["раз"]}, "После 1"),
        # Finished scenes stay finished.
        ({"answers": [], "seen": 0}, None),
        ({"answers": ["раз"], "seen": 1}, None),
        ({"answers": ["раз", "два"], "seen": 2}, None),
        # Values that this page did not write.
        ({"answers": ["раз"], "seen": "1"}, "После 1"),
        ({"answers": ["раз"], "seen": 1.5}, "После 1"),
        ({"answers": ["раз"], "seen": -1}, "После 1"),
        ({"answers": ["раз"], "seen": 3}, "После 1"),
        ({"answers": ["раз"], "seen": 2}, "После 1"),
        # An answer that does not open: the count of it is not from this quest.
        ({"answers": ["мимо"], "seen": 1}, "Ночь."),
    ],
)
def test_reload(run_app: RunApp, page: Page, values: dict[str, Any], line: str | None) -> None:
    (state,) = drive(run_app, page, storage=saved(page, **values))["states"]

    assert words(state) == line
    assert state["focused"] is None
    assert state["message"] == ""


def test_reload_in_the_middle_starts_the_scenes_again(run_app: RunApp, page: Page) -> None:
    before = drive(run_app, page, NEXT, NEXT, NEXT, WAIT, *FIRST, NEXT)

    (state,) = drive(run_app, page, storage=before["storage"])["states"]

    assert words(before["states"][-1]) == "Привет."
    assert words(state) == "После 1"


def test_restart_plays_the_scenes_again(run_app: RunApp, page: Page) -> None:
    storage = saved(page, answers=["раз"])

    result = drive(run_app, page, *RESTART, NEXT, NEXT, NEXT, WAIT, *FIRST, storage=storage)

    restarted = result["states"][2]
    assert (words(restarted), restarted["focused"]) == ("Ночь.", "Дальше")
    assert restarted["buttons"] == ["Дальше"]
    assert words(result["states"][-1]) == "После 1"
    assert stored_value(result, page) == {"answers": ["раз"], "seen": 0}


def test_restart_during_the_scenes(run_app: RunApp, page: Page) -> None:
    storage = saved(page, answers=["раз"])

    result = drive(run_app, page, NEXT, *RESTART, storage=storage)

    assert words(result["states"][-1]) == "Ночь."
    assert storage_key(page) not in result["storage"]


def test_scenes_work_without_storage(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, NEXT, NEXT, NEXT, WAIT, *FIRST, storage="blocked")

    assert words(result["states"][-1]) == "После 1"


TRIP = Trip(
    2031, ("Перу", "Япония"), ("Горы", "Пляж"), "Снежинск", ("Лиса",), "Записка", "В дорогу."
)
TRIP_QUEST = Quest(
    "Квест",
    (Puzzle("Дверь", "Где?", "раз", after=(scene("Пора."),)),),
    FinalMessage("Финал", "Конец", trip=TRIP),
)
CHOICE = {"country": "Перу", "month": 7, "style": "Пляж"}
CHOOSE = (("click", "Перу"), NEXT, ("click", "Июль"), NEXT, ("click", "Пляж"),
          ("click", "Оформить"))  # fmt: skip


@pytest.fixture(scope="module")
def trip_page() -> Page:
    return build(TRIP_QUEST)


def test_scenes_come_before_the_trip_intro(run_app: RunApp, trip_page: Page) -> None:
    change = ("click", "Изменить выбор")

    result = drive(run_app, trip_page, *FIRST, NEXT, WAIT, NEXT, *CHOOSE, change)

    states = result["states"]
    assert (words(states[2]), states[2]["passText"]) == ("Пора.", None)
    assert (states[3]["title"], states[3]["scene"]) == ("Записка", None)
    certificate, change = states[-2:]
    assert certificate["choice"] is not None
    assert (change["title"], change["scene"]) == ("Куда летим?", None)
    assert stored_value(result, trip_page) == {"answers": ["раз"], "trip": CHOICE, "seen": 1}


def test_reload_during_the_questions_skips_the_seen_scenes(
    run_app: RunApp, trip_page: Page
) -> None:
    storage = saved(trip_page, answers=["раз"], seen=1)

    (state,) = drive(run_app, trip_page, storage=storage)["states"]

    assert (state["title"], state["scene"]) == ("Записка", None)


def test_saved_choice_without_seen_survives_the_scenes(run_app: RunApp, trip_page: Page) -> None:
    storage = saved(trip_page, answers=["раз"], trip=CHOICE)

    result = drive(run_app, trip_page, NEXT, storage=storage)

    start, certificate = result["states"]
    assert (words(start), start["passText"], start["printHelp"]) == ("Пора.", None, None)
    assert certificate["choice"] is not None
    assert stored_value(result, trip_page) == {"answers": ["раз"], "trip": CHOICE, "seen": 1}


BAD_SCENE: dict[str, Any] = {"place": "hall", "cast": ["dog"], "lines": [{"text": "а"}]}


_BAD_LINES: tuple[object, ...] = ([], [None], [{}], [{"text": 1}], "а", None)


@pytest.mark.parametrize(
    "scenes",
    [
        None, 1, "а", {}, [], [None], [{}],
        *([BAD_SCENE | {"place": place}] for place in ("roof", None)),
        *([BAD_SCENE | {"cast": cast}] for cast in ([], ["cat"], "dog", None)),
        *([BAD_SCENE | {"lines": lines}] for lines in _BAD_LINES),
    ],
    ids=repr,
)  # fmt: skip
def test_unexpected_scenes_show_the_puzzle(
    run_app: RunApp, monkeypatch: pytest.MonkeyPatch, scenes: object
) -> None:
    # The loader rejects these values, so replace the member just before the encryption.
    monkeypatch.setattr("casefile.site.scenes_to_json", lambda _: {"scenes": scenes})
    page = build(Quest("Квест", QUEST.puzzles[:1], QUEST.final))

    (state,) = drive(run_app, page)["states"]

    assert (state["scene"], state["title"], state["message"]) == (None, "Дверь 1", "")


def test_markup_in_a_scene_stays_text(run_app: RunApp) -> None:
    markup = "<img src=x onerror=y>"
    before = (Scene("hall", ("dog",), (Line(markup, "dog", markup),)),)
    quest = Quest("Квест", (Puzzle("Дверь", "Где?", "раз", before=before),), QUEST.final)

    (state,) = drive(run_app, build(quest))["states"]

    assert (state["scene"]["name"], state["scene"]["text"]) == (markup, markup)


# The example and the look.


def test_example_has_its_scenes(run_app: RunApp) -> None:
    quest = load_quest(EXAMPLE)
    page = build(quest)

    stages = decrypted(run_app, page, *(puzzle.answer for puzzle in quest.puzzles))

    assert len(page.payload["first"]["scenes"]) == 2
    assert [len(stage["scenes"]) for stage in stages] == [1, 1, 1, 1, 1, 2]
    assert set(quest.cast.names()) == set(HEROES)


def test_scene_screen_markup(page: Page) -> None:
    art = page.find("div", id="scene-art")
    live = page.find("div", id="scene-words")
    style = page.find("style").text

    assert art.attrs["aria-hidden"] == "true"
    assert (live.attrs["aria-live"], live.attrs["aria-atomic"]) == ("polite", "true")
    assert "hidden" in page.find("section", id="scene").attrs
    _, printed = style.split("@media print {")
    assert re.search(r"#scene,[^{}]*{\s*display: none;", printed)


def rule(page: Page, selector: str) -> str:
    style = page.find("style").text
    (body,) = re.findall(rf"^{re.escape(selector)} {{([^}}]*)}}", style, re.MULTILINE)
    return str(body)


def test_dimmed_heroes_are_darker_and_solid(page: Page) -> None:
    dim = rule(page, ".dim")

    assert re.search(r"filter: brightness\(0?\.\d+\);", dim)
    assert "opacity" not in dim
    assert "url(" not in dim


def test_name_plate_and_button_share_a_row_of_fixed_height(page: Page) -> None:
    plate = page.find("div", id="scene-plate")
    name = page.find("p", id="scene-name")
    live = page.find("div", id="scene-words")

    # The plate holds the name, so it keeps its height when the narrator hides the name.
    assert name.parent is not None and page.elements[name.parent] is plate
    assert plate.parent is not None and page.elements[plate.parent] is live
    assert "height: 3rem;" in rule(page, "#scene-plate")
    button = rule(page, ".scene-next")
    for declaration in ("position: absolute;", "top: 0.75rem;", "height: 3rem;"):
        assert declaration in button
    assert "padding: 0.75rem" in rule(page, "#scene-say")
    assert "min-height" not in page.find("style").text.split("#scene-say {")[1].split("@page")[0]


def test_picture_height_is_limited_by_the_viewport(page: Page) -> None:
    art = rule(page, "#scene-art")

    assert "width: 100%;" in art
    # The dynamic unit comes second, so a browser without it keeps the first value.
    assert art.index("max-height: 46vh;") < art.index("max-height: 46dvh;")
    # The heroes keep their shape and their place at the bottom in a low picture.
    assert "aspect-ratio: 18 / 19;" in rule(page, ".actors")
    assert "max-width: 100%;" in rule(page, ".actors")


def test_page_holds_no_old_drawing_id() -> None:
    html = render_page(load_quest(EXAMPLE), iterations=FAST_ITERATIONS)

    for letter in "amn":
        assert f"hero-{letter}" not in html


def test_button_is_described_by_the_words_of_the_scene(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, NEXT, TAP)

    # Each focus of this button also has to prevent a scroll, or the harness fails.
    assert [state["focused"] for state in result["states"]] == [None, "Дальше", "Дальше"]
    assert [state["nextDescription"] for state in result["states"]] == [
        None, "scene-words", "scene-words",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("values", "actions"),
    [
        # The scenes in front of a puzzle that is not the first one, and before the end.
        ({"answers": ["раз"], "seen": 0}, (NEXT, NEXT)),
        ({"answers": ["раз", "два"], "seen": 1}, (NEXT,)),
    ],
)
def test_second_tap_after_the_last_scene_asks_no_restart(
    run_app: RunApp, page: Page, values: dict[str, Any], actions: tuple[Action, ...]
) -> None:
    ask = ("click", "Начать заново")

    result = drive(run_app, page, *actions, ask, ("wait",), ask, storage=saved(page, **values))

    *_, left, early, waited, asked = result["states"]
    assert left["scene"] is None
    assert early == left | {"focused": early["focused"]}
    assert "Да, стереть" not in waited["buttons"]
    assert "Да, стереть" in asked["buttons"]


def test_new_backgrounds_stay_small_and_flat() -> None:
    html = render_page(QUEST, iterations=FAST_ITERATIONS)

    for place in ("outside", "office", "hall"):
        (symbol,) = re.findall(rf'<symbol id="bg-{place}".*?</symbol>', html, re.DOTALL)
        assert len(symbol.encode()) <= 1536
        assert "Gradient" not in symbol
        assert "<text" not in symbol


# The input guard after the last scene.

SUBMIT, BUTTON = ("submit",), ("click", "Проверить")


@pytest.mark.parametrize(
    "second",
    [
        BUTTON,
        SUBMIT,
        ("type", "раз"),
        ("click", "Начать заново"),
    ],
    ids=["tap on the check button", "enter key", "typing", "tap on the restart button"],
)
def test_card_ignores_input_right_after_the_last_scene(
    run_app: RunApp, page: Page, second: Action
) -> None:
    storage = saved(page, answers=["раз"], seen=0)

    result = drive(run_app, page, NEXT, NEXT, second, storage=storage)

    *_, left, after = result["states"]
    assert (left["scene"], left["guarded"]) == (None, True)
    # No "wrong" for the empty answer and no restart question.
    assert after == left
    assert stored_value(result, page) == {"answers": ["раз"], "seen": 1}


def test_tap_and_typing_work_after_the_guard_time(run_app: RunApp, page: Page) -> None:
    storage = saved(page, answers=["раз"], seen=0)

    empty = drive(run_app, page, NEXT, NEXT, WAIT, BUTTON, storage=storage)["states"]
    answered = drive(run_app, page, NEXT, NEXT, WAIT, *SECOND, storage=storage)["states"]

    assert not empty[-2]["guarded"]
    assert empty[-1]["message"] == "Неверно"
    assert answered[-2]["input"] == "два"
    assert words(answered[-1]) == "После 2"


def test_card_takes_input_without_scenes(run_app: RunApp, page: Page) -> None:
    (state,) = drive(run_app, page, storage=saved(page, answers=["раз"], seen=1))["states"]

    assert (state["scene"], state["guarded"]) == (None, False)


def test_second_tap_does_not_skip_the_trip_story(run_app: RunApp, trip_page: Page) -> None:
    result = drive(run_app, trip_page, *FIRST, NEXT, NEXT)

    *_, story, after = result["states"]
    assert (story["title"], story["guarded"]) == ("Записка", True)
    assert after == story


def test_trip_story_button_works_after_the_guard_time(run_app: RunApp, trip_page: Page) -> None:
    states = drive(run_app, trip_page, *FIRST, NEXT, WAIT, NEXT)["states"]

    assert states[-1]["title"] == "Куда летим?"


def test_guard_stops_keys_and_clicks_in_the_capture_phase(page: Page) -> None:
    assert 'for (const type of ["click", "keydown", "keyup"])' in page.script
    style = render_page(QUEST, iterations=FAST_ITERATIONS)
    # Taps do not reach an input or a slider either.
    assert re.search(r"^main\.guarded {\s*pointer-events: none;", style, re.MULTILINE)
