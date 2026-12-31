# ruff: noqa: RUF001 - Cyrillic test data
"""The story scenes under input, stored progress and taps that nobody planned."""

import base64
import copy
import hashlib
import json
import re
from collections.abc import Callable
from typing import Any

import pytest

from casefile.loader import QuestError, load_quest, parse_quest
from casefile.model import FinalMessage, Line, Puzzle, Quest, Scene, Trip
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Page, parse_page, storage_key

RunApp = Callable[..., Any]
Action = tuple[str, ...]

NEXT, TAP, SUBMIT = ("click", "Дальше"), ("tap",), ("submit",)
WAIT = ("wait",)
ANSWERS = ("раз", "два", "три")


def scenes(*texts: str) -> tuple[Scene, ...]:
    return tuple(Scene("hall", ("dog",), (Line(text, "dog"),)) for text in texts)


def three_puzzles(**final: Any) -> Quest:
    """Return a quest whose scene texts name their place: b1 is before puzzle 1."""
    return Quest(
        "Квест",
        tuple(
            Puzzle(
                f"Дверь {number}",
                "Где?",
                answer,
                before=scenes(f"b{number}.1", f"b{number}.2"),
                after=scenes(f"a{number}.1", f"a{number}.2"),
            )
            for number, answer in enumerate(ANSWERS, start=1)
        ),
        FinalMessage("Финал", "Конец", **final),
    )


def build(quest: Quest) -> Page:
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


@pytest.fixture(scope="module")
def page() -> Page:
    return build(three_puzzles())


def drive(run_app: RunApp, page: Page, *actions: Action, **options: object) -> dict[str, Any]:
    result: dict[str, Any] = run_app("drive", **page.as_request(), actions=actions, **options)
    return result


def stored(page: Page, **values: object) -> dict[str, str]:
    return {storage_key(page): json.dumps(values, ensure_ascii=False)}


def shown(state: dict[str, Any]) -> str:
    """Return the text of the scene, or the title of the card without a scene."""
    return str(state["scene"]["text"] if state["scene"] else state["title"])


def decrypted(run_app: RunApp, page: Page, answers: tuple[str, ...]) -> list[dict[str, Any]]:
    attempts = [answers[:count] for count in range(1, len(answers) + 1)]
    results: list[dict[str, Any]] = run_app(
        "decrypt", script=page.script, payload=page.payload, attempts=attempts
    )
    return results


# Placement.


def scene_texts(content: dict[str, Any]) -> list[str]:
    return [line["text"] for scene in content["scenes"] for line in scene["lines"]]


def test_each_scene_is_in_exactly_one_stage(run_app: RunApp, page: Page) -> None:
    contents = [page.payload["first"], *decrypted(run_app, page, ANSWERS)]

    assert [scene_texts(content) for content in contents] == [
        ["b1.1", "b1.2"],
        ["a1.1", "a1.2", "b2.1", "b2.2"],
        ["a2.1", "a2.2", "b3.1", "b3.2"],
        ["a3.1", "a3.2"],
    ]


def test_clear_part_holds_only_the_opening_scenes(page: Page) -> None:
    # Outside the ciphertext, which can hold any letters.
    public = {name: value for name, value in page.payload.items() if name != "stages"}

    assert re.findall(r"\b[ab]\d\.\d", json.dumps(public)) == ["b1.1", "b1.2"]
    assert all(set(stage) == {"salt", "nonce", "ct"} for stage in page.payload["stages"])


def test_quest_with_one_puzzle_plays_its_scenes_on_both_sides(run_app: RunApp) -> None:
    puzzle = Puzzle("Дверь", "Где?", "раз", before=scenes("до"), after=scenes("после"))
    single = build(Quest("Квест", (puzzle,), FinalMessage("Финал", "Конец")))

    result = drive(run_app, single, NEXT, WAIT, ("type", "раз"), SUBMIT, NEXT)

    states = [shown(state) for state in result["states"]]
    assert states == ["до", "Дверь", "Дверь", "Дверь", "после", "Финал"]


# Saved progress.


@pytest.mark.parametrize(
    ("values", "text"),
    [
        # The last answer does not open. The scenes of the stage that opens were finished
        # (seen 1) or the number belongs to answers that do not count (seen 2).
        ({"answers": ["раз", "мимо"], "seen": 1}, "Дверь 2"),
        ({"answers": ["раз", "мимо"], "seen": 2}, "a1.1"),
        # A page that is one stage behind plays only the scenes of the present stage.
        ({"answers": ["раз", "два"], "seen": 0}, "a2.1"),
        ({"answers": ["раз", "два"], "seen": 1}, "a2.1"),
        ({"answers": ["раз"], "seen": True}, "a1.1"),
        ({"answers": ["раз"], "seen": None}, "a1.1"),
        ({"answers": ["раз"], "seen": [1]}, "a1.1"),
        ({"answers": ["раз"], "seen": {"valueOf": 1}}, "a1.1"),
        ({"answers": ["раз"], "seen": 10**30}, "a1.1"),
        # Without answers the number has nothing to belong to.
        ({"seen": 2}, "b1.1"),
        ({"answers": "раз", "seen": 1}, "b1.1"),
    ],
)
def test_stored_number_never_skips_unseen_scenes(
    run_app: RunApp, page: Page, values: dict[str, Any], text: str
) -> None:
    (state,) = drive(run_app, page, storage=stored(page, **values))["states"]

    assert shown(state) == text


def test_reload_after_the_scenes_and_before_the_answer(run_app: RunApp, page: Page) -> None:
    before = drive(run_app, page, *[NEXT] * 4, storage=stored(page, answers=["раз"]))

    (state,) = drive(run_app, page, storage=before["storage"])["states"]

    assert (shown(before["states"][-1]), shown(state)) == ("Дверь 2", "Дверь 2")


def test_wrong_answer_plays_no_scene(run_app: RunApp, page: Page) -> None:
    storage = stored(page, answers=[], seen=0)

    result = drive(run_app, page, ("type", "мимо"), SUBMIT, storage=storage)

    state = result["states"][-1]
    assert (shown(state), state["message"]) == ("Дверь 1", "Неверно")
    assert result["storage"] == storage


def test_stage_without_scenes_between_two_with_scenes(run_app: RunApp) -> None:
    quest = Quest(
        "Квест",
        (
            Puzzle("Дверь 1", "Где?", "раз", before=scenes("начало")),
            Puzzle("Дверь 2", "Где?", "два", after=scenes("конец")),
        ),
        FinalMessage("Финал", "Конец"),
    )
    sparse = build(quest)
    first, second = ("type", "раз"), ("type", "два")

    played = drive(run_app, sparse, NEXT, WAIT, first, SUBMIT, second, SUBMIT, NEXT)
    reloaded = drive(run_app, sparse, storage=stored(sparse, answers=["раз"], seen=0))

    assert [shown(state) for state in played["states"]] == [
        "начало", "Дверь 1", "Дверь 1", "Дверь 1", "Дверь 2", "Дверь 2", "конец", "Финал",
    ]  # fmt: skip
    assert shown(reloaded["states"][0]) == "Дверь 2"


# Restart and taps during a scene.


def test_open_restart_question_does_not_outlive_the_scenes(run_app: RunApp, page: Page) -> None:
    storage = stored(page, answers=["раз"], seen=0)

    result = drive(run_app, page, ("click", "Начать заново"), TAP, TAP, TAP, TAP, storage=storage)

    during, after = result["states"][-2:]
    assert "Да, стереть" in during["buttons"]
    assert shown(after) == "Дверь 2"
    assert "Да, стереть" not in after["buttons"]
    assert "Начать заново" in after["buttons"]


def test_refused_restart_keeps_the_scene(run_app: RunApp, page: Page) -> None:
    storage = stored(page, answers=["раз"], seen=0)
    probe = drive(run_app, page, ("click", "Начать заново"), storage=storage)
    (refuse,) = [
        name
        for name in probe["states"][-1]["buttons"]
        if name not in ("Дальше", "Да, стереть", "Начать заново")
    ]

    result = drive(
        run_app, page, NEXT, ("click", "Начать заново"), ("click", refuse), storage=storage
    )

    assert shown(result["states"][-1]) == "a1.2"
    assert result["storage"] == storage


def test_restart_after_seen_scenes_plays_all_of_them_again(run_app: RunApp, page: Page) -> None:
    # The page read a high number from the store. A restart must forget it too.
    storage = stored(page, answers=ANSWERS, seen=3)
    restart = (("click", "Начать заново"), ("click", "Да, стереть"))

    result = drive(
        run_app, page, *restart, NEXT, NEXT, WAIT, ("type", "раз"), SUBMIT, storage=storage
    )

    start, _, restarted, *_, second = result["states"]
    assert (shown(start), shown(restarted), shown(second)) == ("Финал", "b1.1", "a1.1")


def test_nothing_of_the_card_takes_the_focus_behind_a_scene(run_app: RunApp, page: Page) -> None:
    storage = stored(page, answers=["раз"], seen=0)

    result = drive(run_app, page, NEXT, NEXT, storage=storage)

    for state in result["states"]:
        assert state["buttons"] == ["Дальше", "Начать заново"]
        assert (state["fieldVisible"], state["widget"], state["resultRow"]) == (False, [], False)


# The final stage with a trip.

TRIP = {
    "year": 2031,
    "countries": ("Перу", "Япония"),
    "styles": ("Горы", "Пляж"),
    "origin": "Снежинск",
    "passengers": ("Лиса",),
}
CHOICE = {"country": "Перу", "month": 7, "style": "Пляж"}


@pytest.mark.parametrize(
    ("intro", "following"),
    [
        ({}, "Куда летим?"),
        ({"intro_title": "Записка", "intro": "В дорогу."}, "Записка"),
    ],
)
def test_final_scenes_lead_to_the_trip(
    run_app: RunApp, intro: dict[str, str], following: str
) -> None:
    trip_page = build(three_puzzles(trip=Trip(**TRIP, **intro)))  # type: ignore[arg-type]
    storage = stored(trip_page, answers=ANSWERS, seen=2)

    result = drive(run_app, trip_page, NEXT, NEXT, storage=storage)

    assert [shown(state) for state in result["states"]] == ["a3.1", "a3.2", following]
    assert all(state["printHelp"] is None for state in result["states"])


def test_restart_during_the_final_scenes_forgets_the_choice(run_app: RunApp) -> None:
    trip_page = build(three_puzzles(trip=Trip(**TRIP)))  # type: ignore[arg-type]
    storage = stored(trip_page, answers=ANSWERS, trip=CHOICE)
    restart = (("click", "Начать заново"), ("click", "Да, стереть"))

    result = drive(run_app, trip_page, NEXT, *restart, NEXT, NEXT, storage=storage)

    start, *_, restarted, _, card = result["states"]
    assert (shown(start), shown(restarted), shown(card)) == ("a3.1", "b1.1", "Дверь 1")
    assert json.loads(result["storage"][storage_key(trip_page)]) == {"answers": [], "seen": 0}


# The definition.

SECRET = "ТайнаяФраза"


def definition() -> dict[str, Any]:
    scene = {
        "place": "hall",
        "cast": ["detective", "dog"],
        "lines": [{"who": "dog", "text": "Тихо.", "name": "Щенок"}],
    }
    puzzle = {"title": "Дверь", "text": "Где?", "answer": "ключ"}
    return {
        "title": "Квест",
        "puzzle": [
            # A deep copy would keep one scene for both keys.
            puzzle | {"before": [copy.deepcopy(scene)], "after": [copy.deepcopy(scene)]}
            for _ in "ab"
        ],
        "final": {"title": "Финал", "text": "Конец"},
        "cast": {"dog": "Пряник"},
    }


def break_scene(name: str, scene: dict[str, Any]) -> None:
    line = scene["lines"][0]
    changes: dict[str, Callable[[], object]] = {
        "place": lambda: scene.update(place=SECRET),
        "hero": lambda: scene["cast"].append(SECRET),
        "lines": lambda: scene.update(lines=SECRET),
        "line": lambda: scene["lines"].append(SECRET),
        "scene key": lambda: scene.update({SECRET: SECRET}),
        "line key": lambda: line.update({SECRET: SECRET}),
        "who": lambda: line.update(who=SECRET),
        "text": lambda: line.update(text=SECRET * 20),
        "name": lambda: line.update(name=SECRET * 2),
        "text type": lambda: line.update(text=[SECRET]),
    }
    changes[name]()


@pytest.mark.parametrize("key", ["before", "after"])
@pytest.mark.parametrize(
    "change",
    ["place", "hero", "lines", "line", "scene key", "line key", "who", "text", "name", "text type"],
)
def test_scene_errors_name_the_place_and_quote_nothing(change: str, key: str) -> None:
    data = definition()
    break_scene(change, data["puzzle"][1][key][0])

    with pytest.raises(QuestError) as caught:
        parse_quest(data)

    message = str(caught.value)
    assert message.startswith(f"puzzle 2, '{key}' scene 1")
    assert SECRET not in message
    assert "Тихо" not in message


def set_count(data: dict[str, Any], what: str, count: int) -> None:
    puzzle = data["puzzle"][0]
    scene = puzzle["before"][0]
    if what in ("before", "after"):
        puzzle[what] = [scene] * count
    elif what == "lines":
        scene["lines"] = scene["lines"] * count
    elif what in ("text", "name"):
        # One character outside the basic plane counts as one.
        scene["lines"][0][what] = "🐕" * count
    else:
        data["cast"]["guest"] = "ж" * count


@pytest.mark.parametrize(
    ("what", "smallest", "largest"),
    [
        ("before", 0, 3),
        ("after", 0, 3),
        ("lines", 1, 6),
        ("text", 1, 200),
        ("name", 1, 20),
        ("display name", 1, 20),
    ],
)
def test_limits_on_both_sides(what: str, smallest: int, largest: int) -> None:
    for count in (smallest, largest):
        data = definition()
        set_count(data, what, count)
        parse_quest(data)
    for count in {smallest - 1, largest + 1} - {-1}:
        data = definition()
        set_count(data, what, count)
        with pytest.raises(QuestError):
            parse_quest(data)


@pytest.mark.parametrize(
    "text",
    [
        "Это ПРЯНИК.",
        "пряник",
        # Inside a longer word and beside punctuation.
        "Пряники",
        "«Пряник»-пёс",
    ],
)
@pytest.mark.parametrize("field", ["hint", "text", "line"])
def test_public_name_is_found_in_every_spelling_of_the_readme(text: str, field: str) -> None:
    data = definition()
    first = data["puzzle"][0]
    if field == "line":
        first["before"][0]["lines"][0]["text"] = text
    else:
        first[field] = text

    with pytest.raises(QuestError) as caught:
        parse_quest(data)

    assert "Пряник" not in str(caught.value)
    # The same text behind the first answer is private.
    private = definition()
    private["puzzle"][1]["text"] = text
    parse_quest(private)


# The page rules with every scene of the example in the page.


def test_page_with_scenes_keeps_the_page_rules() -> None:
    html = render_page(load_quest(EXAMPLE), iterations=FAST_ITERATIONS)
    page = parse_page(html)

    for banned in ("xmlns", "createElementNS", "innerHTML", "url(", "http:", "https:"):
        assert banned not in html
    assert not [element for element in page.elements if "style" in element.attrs]
    policy = page.find("meta", **{"http-equiv": "Content-Security-Policy"}).attrs["content"]
    assert policy
    for tag in ("script", "style"):
        bodies = re.findall(rf"<{tag}>(.*?)</{tag}>", html, re.DOTALL)
        assert bodies
        for body in bodies:
            digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
            assert f"'sha256-{digest}'" in policy


def test_each_drawing_that_the_scene_uses_exists_once() -> None:
    html = render_page(three_puzzles(), iterations=FAST_ITERATIONS)
    page = parse_page(html)
    symbols = [e.attrs["id"] for e in page.elements if e.tag == "symbol"]
    used = {str(e.attrs["href"])[1:] for e in page.elements if e.tag == "use"}

    assert len(symbols) == len(set(symbols))
    assert used <= set(symbols)
