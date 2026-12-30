"""Awkward input in the questions about the trip and the limits at the page level."""

import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from casefile.model import FinalMessage, Puzzle, Quest, Trip
from casefile.site import render_page
from support import FAST_ITERATIONS, Page, parse_page, storage_key

RunApp = Callable[..., Any]
Action = tuple[str, ...]

TRIP = Trip(2031, ("Перу", "Япония"), ("Горы", "Пляж"), "Снежинск", ("Снеговик",))
OWN, NEXT, BACK = ("click", "Свой вариант"), ("click", "Дальше"), ("click", "Назад")
DONE, CHANGE = ("click", "Оформить"), ("click", "Изменить выбор")
ENTER = ("key", "Enter")
# From the first question to the third one.
TO_STYLE = (("click", "Перу"), NEXT, ("click", "Май"), NEXT)


@pytest.fixture(scope="module")
def page() -> Page:
    final = FinalMessage("Финал", "Секретный текст", trip=TRIP)
    quest = Quest("Квест", (Puzzle("Дверь", "Где он?", "ключ"),), final)
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


def ask(run_app: RunApp, page: Page, *actions: Action, **stored: object) -> dict[str, Any]:
    """Load the page of a player who solved the puzzle and perform the actions."""
    storage = {storage_key(page): json.dumps({"answers": ["ключ"], **stored})}
    result: dict[str, Any] = run_app("drive", **page.as_request(), actions=actions, storage=storage)
    return result


def saved_trip(result: dict[str, Any], page: Page) -> object:
    return json.loads(result["storage"][storage_key(page)]).get("trip")


@pytest.mark.parametrize(
    ("before", "limit", "button"), [((), 30, "Дальше"), (TO_STYLE, 40, "Оформить")]
)
def test_each_question_has_its_own_limit(
    run_app: RunApp, page: Page, before: tuple[Action, ...], limit: int, button: str
) -> None:
    # A script or an old browser can put more text into the field than `maxlength`.
    texts = ("я" * limit, "я" * (limit + 1), f"  {'я' * limit}  ")
    actions = (*before, OWN, *(("own", text) for text in texts))

    longest, too_long, padded = ask(run_app, page, *actions)["states"][-3:]

    assert longest["ownLimits"] == [str(limit)]
    assert f"Свой вариант, до {limit} символов" in longest["widget"]
    assert button in longest["buttons"]
    assert f"{button} (disabled)" in too_long["buttons"]
    assert button in padded["buttons"]


@pytest.mark.parametrize("text", ["", "   ", "...", "—!?", "🏝🏝", "\u200b"])
def test_enter_does_not_accept_a_variant_without_letters(
    run_app: RunApp, page: Page, text: str
) -> None:
    result = ask(run_app, page, *TO_STYLE, OWN, ("own", text), ENTER)

    state = result["states"][-1]
    assert state["title"] == "Как отдыхаем?"
    assert "Оформить (disabled)" in state["buttons"]
    assert saved_trip(result, page) is None


def test_enter_on_the_last_question_completes_the_choice(run_app: RunApp, page: Page) -> None:
    result = ask(run_app, page, *TO_STYLE, OWN, ("own", "Ёлки, чай и 2 книги"), ENTER)

    # The text is not an answer: its case, its `ё` and its punctuation stay.
    choice = {"country": "Перу", "month": 5, "style": "Ёлки, чай и 2 книги"}
    assert result["states"][-1]["title"] == "Финал"
    assert saved_trip(result, page) == choice


def test_option_replaces_a_typed_variant(run_app: RunApp, page: Page) -> None:
    actions = (OWN, ("own", "Остров"), NEXT, BACK, ("click", "Япония"), NEXT)

    result = ask(run_app, page, *actions, ("click", "Май"), NEXT, ("click", "Горы"), DONE)

    assert saved_trip(result, page) == {"country": "Япония", "month": 5, "style": "Горы"}


def test_typed_name_of_an_option_becomes_that_option(run_app: RunApp, page: Page) -> None:
    actions = (OWN, ("own", " Япония "), NEXT, ("click", "Май"), NEXT, ("click", "Горы"), DONE)

    state = ask(run_app, page, *actions, CHANGE)["states"][-1]

    assert (state["pressed"], state["own"]) == (["Япония"], [])


def test_second_choice_replaces_the_first_one(run_app: RunApp, page: Page) -> None:
    first = {"country": "Остров", "month": 12, "style": "Горы"}
    actions = (CHANGE, ("click", "Перу"), NEXT, ("click", "Январь"), NEXT, DONE)

    result = ask(run_app, page, *actions, trip=first)

    assert saved_trip(result, page) == {"country": "Перу", "month": 1, "style": "Горы"}
    (fields,) = result["states"][-1]["passes"]
    assert ["Куда", "Перу"] in fields
    assert ["Дата", "Январь 2031, дата открытая"] in fields


def test_field_for_an_own_variant_takes_the_focus(run_app: RunApp, page: Page) -> None:
    opened, option = ask(run_app, page, OWN, ("click", "Перу"))["states"][-2:]

    # The harness describes a field without an id by its (empty) text.
    assert opened["focused"] == ""
    assert option["focused"] == "Перу"


@pytest.fixture(scope="module")
def intro_page() -> Page:
    trip = replace(TRIP, intro_title="Записка", intro="Пора в дорогу.")
    quest = Quest("Квест", (Puzzle("Дверь", "Где он?", "ключ"),), FinalMessage("Ф", "т", trip=trip))
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


def test_change_that_stops_on_the_intro_keeps_the_old_choice(
    run_app: RunApp, intro_page: Page
) -> None:
    old = {"country": "Остров", "month": 12, "style": "Горы"}

    left = ask(run_app, intro_page, CHANGE, ("click", "Перу"), BACK, trip=old)
    assert left["states"][-1]["title"] == "Записка"
    request = intro_page.as_request()
    (reloaded,) = run_app("drive", **request, actions=(), storage=left["storage"])["states"]

    assert saved_trip(left, intro_page) == old
    assert (reloaded["title"], reloaded["choice"][0]) == ("Ф", ["Страна", "Остров"])


def test_change_through_the_intro_keeps_the_other_present_choices(
    run_app: RunApp, intro_page: Page
) -> None:
    old = {"country": "Остров", "month": 12, "style": "Озеро"}
    actions = (CHANGE, ("click", "Перу"), BACK, NEXT, NEXT, NEXT, DONE)

    result = ask(run_app, intro_page, *actions, trip=old)

    assert saved_trip(result, intro_page) == old | {"country": "Перу"}
