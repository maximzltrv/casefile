# ruff: noqa: RUF001 - Cyrillic test data
"""The questions about the trip, the choice on the invitation and the boarding passes."""

import json
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from casefile.content import content_to_json
from casefile.crypto import normalize_answer
from casefile.loader import load_quest
from casefile.model import FinalMessage, Puzzle, Quest, Trip
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Page, parse_page, storage_key
from test_invitation import without_ciphertext

RunApp = Callable[..., Any]
Action = tuple[str, ...]

TRIP = Trip(2031, ("Перу", "Япония"), ("Горы и тропы", "Пляж"), "Снежинск", ("Снеговик", "Лиса"))
TRIP_JSON = json.loads(json.dumps(content_to_json(FinalMessage("t", "t", trip=TRIP))["trip"]))
CHOICE = {"country": "Япония", "month": 7, "style": "Пляж"}
MARKUP = "<img src=x onerror=y>"
DISCLAIMER = "Сувенирный билет. Не является проездным документом."
QUESTIONS = ("Куда летим?", "Когда?", "Как отдыхаем?")

NEXT, BACK, DONE = ("click", "Дальше"), ("click", "Назад"), ("click", "Оформить")
OWN, CHANGE = ("click", "Свой вариант"), ("click", "Изменить выбор")
SOLVE = (("type", "ключ"), ("submit",))
CHOOSE = (("click", "Япония"), NEXT, ("click", "Июль"), NEXT, ("click", "Пляж"), DONE)
RESTART = (("click", "Начать заново"), ("click", "Да, стереть"))


def quest_with(trip: Trip | None) -> Quest:
    final = FinalMessage("Финал", "Секретный текст", "Метка", "Подпись", "plane", trip)
    return Quest("Квест", (Puzzle("Дверь", "Где он?", "ключ"),), final)


def build(quest: Quest) -> Page:
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


@pytest.fixture(scope="module")
def page() -> Page:
    return build(quest_with(TRIP))


def drive(run_app: RunApp, page: Page, *actions: Action, **options: object) -> dict[str, Any]:
    result: dict[str, Any] = run_app("drive", **page.as_request(), actions=actions, **options)
    return result


def saved(page: Page, **values: object) -> dict[str, str]:
    """Return the storage of a player who solved the puzzle."""
    text = json.dumps({"answers": ["ключ"], **values}, ensure_ascii=False, separators=(",", ":"))
    return {storage_key(page): text}


def assert_first_question(state: dict[str, Any]) -> None:
    assert (state["title"], state["step"]) == (QUESTIONS[0], "Вопрос 1 из 3")
    assert (state["cardState"], state["finale"], state["mascot"]) == ("", False, "")
    assert (state["finalLabel"], state["signature"], state["choice"]) == (None, None, None)
    assert (state["passText"], state["printHelp"]) == (None, None)
    assert (state["message"], state["busy"]) == ("", [False, False])
    assert not {"Сохранить PDF", "Изменить выбор", "Назад"} & set(state["buttons"])


def assert_result(state: dict[str, Any], country: str, date: str, style: str) -> None:
    assert (state["title"], state["cardState"], state["finale"]) == ("Финал", "invitation", True)
    assert (state["finalLabel"], state["signature"]) == ("Метка", "Подпись")
    assert (state["stamps"], state["step"], state["mascot"]) == (["stamp-plane"], "", None)
    assert (state["text"], state["widget"]) == ("Секретный текст", [])
    assert state["choice"] == [["Страна", country], ["Когда", date], ["Формат", style]]
    assert state["passes"] == [
        [
            ["Пассажир", passenger],
            ["Откуда", "Снежинск"],
            ["Куда", country],
            ["Дата", f"{date}, дата открытая"],
            ["Класс", style],
            ["Рейс", "НГ 2031"],
            ["Место", seat],
        ]
        for passenger, seat in (("Снеговик", "1A"), ("Лиса", "1B"))
    ]
    assert state["passText"].count(DISCLAIMER) == state["passText"].count("Сиба Эйр") == 2
    assert {"Сохранить PDF", "Изменить выбор"} <= set(state["buttons"])


# The JSON form and what is public.


def test_browser_decrypts_the_trip_of_the_example(run_app: RunApp) -> None:
    quest = load_quest(EXAMPLE)
    assert quest.final.trip
    assert quest.final.trip.intro
    page = build(quest)

    (final,) = run_app(
        "decrypt",
        script=page.script,
        payload=page.payload,
        attempts=[[puzzle.answer for puzzle in quest.puzzles]],
    )

    assert final["trip"] == {
        "year": 2027,
        "countries": ["Исландия", "Япония", "Перу", "Новая Зеландия"],
        "styles": ["Горы и тропы", "Пляж и книга"],
        "origin": "Снежинск-на-Часах",
        "passengers": ["Снеговик", "Лиса"],
        "intro_title": quest.final.trip.intro_title,
        "intro": quest.final.trip.intro,
    }
    assert "trip" not in content_to_json(FinalMessage("t", "t"))


def test_trip_is_only_in_the_ciphertext() -> None:
    public, plain = (
        without_ciphertext(render_page(quest_with(trip), iterations=FAST_ITERATIONS))
        for trip in (INTRO_TRIP, None)
    )

    assert public == plain
    normalized = normalize_answer(public)
    values = (TRIP.origin, *TRIP.countries, *TRIP.styles, *TRIP.passengers, INTRO_TITLE, INTRO)
    for value in values:
        assert normalize_answer(value) not in normalized


# The functions without a document.


def test_names_of_the_months(run_app: RunApp, page: Page) -> None:
    calls = [["formatMonth", month, 2031] for month in range(1, 13)]

    assert run_app("call", script=page.script, calls=calls) == [
        f"{month} 2031"
        for month in (
            "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
            "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
        )
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("  Остров \t мечты ", "Остров мечты"),
        ("7", "7"),
        ("a" * 30, "a" * 30),
        ("😀" * 29 + "a", "😀" * 29 + "a"),
        ("a" * 31, None),
        ("", None),
        ("  ", None),
        ("?! 😀", None),
        (None, None),
        (7, None),
        (["Перу"], None),
    ],
)
def test_own_variant(run_app: RunApp, page: Page, text: object, expected: str | None) -> None:
    assert run_app("call", script=page.script, calls=[["cleanVariant", text, 30]]) == [expected]


VALID_CHOICES: list[dict[str, object]] = [
    CHOICE,
    CHOICE | {"month": 1},
    CHOICE | {"month": 12},
    CHOICE | {"country": "я" * 30, "style": "я" * 40},
]
_BAD_TEXTS: tuple[object, ...] = (
    None, 1, "", " ", "!", " Перу", "а  б", "а\nб", "я" * 41, ["Япония"], {},
)  # fmt: skip
INVALID_CHOICES: list[object] = [
    None, 1, "Перу", [], {},
    *(CHOICE | {"month": month} for month in (0, 13, 1.5, "7", None, [7])),
    *(
        CHOICE | {key: value}
        for key in ("country", "style")
        for value in _BAD_TEXTS
    ),
    CHOICE | {"country": "я" * 31},
]  # fmt: skip


def test_stored_choice_is_validated(run_app: RunApp, page: Page) -> None:
    def parse(values: list[Any]) -> list[Any]:
        calls = [["parseChoice", value, TRIP_JSON] for value in values]
        results: list[Any] = run_app("call", script=page.script, calls=calls)
        return results

    assert parse(VALID_CHOICES) == VALID_CHOICES
    assert parse(INVALID_CHOICES) == [None] * len(INVALID_CHOICES)
    # Only the three known values pass.
    assert parse([CHOICE | {"extra": MARKUP}]) == [CHOICE]


def test_option_of_the_quest_is_valid_as_written(run_app: RunApp, page: Page) -> None:
    # The rules for an own variant do not apply to an option.
    trip = TRIP_JSON | {"countries": ["🏝", " Перу "]}
    choices = [CHOICE | {"country": country} for country in trip["countries"]]

    calls = [["parseChoice", choice, trip] for choice in choices]
    assert run_app("call", script=page.script, calls=calls) == choices


# The questions.


def test_three_questions_lead_to_the_invitation(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, *SOLVE, *CHOOSE)

    _, _, first, country, second, month, third, style, final = result["states"]
    assert_first_question(first)
    assert first["focused"] == "stage-title"
    assert [s["title"] for s in (first, second, third)] == [*QUESTIONS]
    assert [s["step"] for s in (second, third)] == ["Вопрос 2 из 3", "Вопрос 3 из 3"]
    for question, answered, name in (
        (first, country, "Дальше"), (second, month, "Дальше"), (third, style, "Оформить"),
    ):  # fmt: skip
        assert question["pressed"] == []
        assert f"{name} (disabled)" in question["buttons"]
        assert name in answered["buttons"]
        assert "Сохранить PDF" not in answered["buttons"]
        assert (question["fieldVisible"], question["resultRow"]) == (False, False)
    assert [s["pressed"] for s in (country, month, style)] == [["Япония"], ["Июль"], ["Пляж"]]
    assert "2031" in second["widget"]
    assert_result(final, "Япония", "Июль 2031", "Пляж")
    assert final["focused"] == "stage-title"
    assert result["storage"] == saved(page, trip=CHOICE)


def test_back_keeps_the_choices(run_app: RunApp, page: Page) -> None:
    actions = (*SOLVE, *CHOOSE[:-1], BACK, BACK, NEXT, NEXT, DONE)

    states = drive(run_app, page, *actions)["states"]

    month, country, month_again, style, final = states[-5:]
    assert [s["title"] for s in (month, country)] == [QUESTIONS[1], QUESTIONS[0]]
    assert [s["pressed"] for s in (month, country, month_again, style)] == [
        ["Июль"], ["Япония"], ["Июль"], ["Пляж"],
    ]  # fmt: skip
    assert country["focused"] == "stage-title"
    assert_result(final, "Япония", "Июль 2031", "Пляж")


def test_own_variants(run_app: RunApp, page: Page) -> None:
    result = drive(
        run_app,
        page,
        *(OWN, ("own", "!?"), ("own", "я" * 31), ("own", "  Остров   мечты "), NEXT, BACK, NEXT),
        *(("click", "Май"), NEXT, OWN, ("own", MARKUP), DONE),
        storage=saved(page),
    )

    start, opened, signs, long, typed, _, back, *_ = result["states"]
    assert (start["own"], opened["own"]) == ([], [""])
    assert opened["pressed"] == ["Свой вариант"]
    for state in (opened, signs, long):
        assert "Дальше (disabled)" in state["buttons"]
    assert "Дальше" in typed["buttons"]
    assert (back["pressed"], back["own"]) == (["Свой вариант"], ["  Остров   мечты "])
    # Markup stays text.
    final = result["states"][-1]
    assert_result(final, "Остров мечты", "Май 2031", MARKUP)
    assert "img" not in final["passTags"]
    choice = {"country": "Остров мечты", "month": 5, "style": MARKUP}
    assert result["storage"] == saved(page, trip=choice)


def test_option_closes_the_own_field(run_app: RunApp, page: Page) -> None:
    actions = (OWN, ("own", "Остров"), ("click", "Перу"), OWN)

    states = drive(run_app, page, *actions, storage=saved(page))["states"]

    assert [s["own"] for s in states] == [[], [""], ["Остров"], [], ["Остров"]]


def test_enter_in_the_own_field_goes_on(run_app: RunApp, page: Page) -> None:
    actions = (OWN, ("key", "Enter"), ("own", "Остров"), ("key", "а"), ("key", "Enter"))

    states = drive(run_app, page, *actions, storage=saved(page))["states"]

    # An empty field blocks the key like the button.
    titles = [QUESTIONS[0]] * 5 + [QUESTIONS[1]]
    assert [state["title"] for state in states] == titles


def test_limits_of_the_field_are_the_limits_of_the_code(page: Page) -> None:
    limits = dict(re.findall(r"const (COUNTRY|STYLE)_LIMIT = (\d+);", page.script))

    assert limits == {"COUNTRY": "30", "STYLE": "40"}
    assert "maxlength: String(limit)," in page.script


# The story screen before the questions.


INTRO_TITLE, INTRO = "Письмо от сыщика", "Дело закрыто.\n\nОсталась дорога."
INTRO_TRIP = replace(TRIP, intro_title=INTRO_TITLE, intro=INTRO)


@pytest.fixture(scope="module")
def intro_page() -> Page:
    return build(quest_with(INTRO_TRIP))


def assert_intro(state: dict[str, Any]) -> None:
    assert (state["title"], state["text"], state["step"]) == (INTRO_TITLE, INTRO, "")
    assert (state["cardState"], state["finale"], state["mascot"]) == ("", False, "")
    assert (state["finalLabel"], state["signature"], state["choice"]) == (None, None, None)
    assert (state["passText"], state["printHelp"], state["widget"]) == (None, None, ["Дальше"])
    assert (state["fieldVisible"], state["resultRow"]) == (False, False)
    assert state["buttons"] == ["Дальше", "Начать заново"]


def test_intro_comes_before_the_questions(run_app: RunApp, intro_page: Page) -> None:
    result = drive(run_app, intro_page, *SOLVE, NEXT, *CHOOSE)

    intro, first, *_, final = result["states"][2:]
    assert_intro(intro)
    assert (first["title"], first["step"]) == (QUESTIONS[0], "Вопрос 1 из 3")
    assert [intro["focused"], first["focused"]] == ["stage-title"] * 2
    assert "Назад" in first["buttons"]
    assert_result(final, "Япония", "Июль 2031", "Пляж")
    assert result["storage"] == saved(intro_page, trip=CHOICE)


def test_back_from_the_first_question_returns_to_the_intro(
    run_app: RunApp, intro_page: Page
) -> None:
    actions = (NEXT, ("click", "Перу"), BACK, NEXT)

    states = drive(run_app, intro_page, *actions, storage=saved(intro_page))["states"]

    assert_intro(states[-2])
    assert states[-2]["focused"] == "stage-title"
    assert (states[-1]["title"], states[-1]["pressed"]) == (QUESTIONS[0], ["Перу"])


@pytest.mark.parametrize("actions", [(), (NEXT, *CHOOSE[:-1])])
def test_reload_before_the_first_choice_starts_at_the_intro(
    run_app: RunApp, intro_page: Page, actions: tuple[Action, ...]
) -> None:
    before = drive(run_app, intro_page, *SOLVE, *actions)

    (reloaded,) = drive(run_app, intro_page, storage=before["storage"])["states"]

    assert_intro(reloaded)


def test_change_skips_the_intro(run_app: RunApp, intro_page: Page) -> None:
    storage = saved(intro_page, trip=CHOICE)

    result = drive(run_app, intro_page, CHANGE, BACK, storage=storage)

    final, first, intro = result["states"]
    assert_result(final, "Япония", "Июль 2031", "Пляж")
    assert (first["title"], first["pressed"]) == (QUESTIONS[0], ["Япония"])
    assert_intro(intro)
    assert result["storage"] == storage


def test_restart_on_the_intro(run_app: RunApp, intro_page: Page) -> None:
    result = drive(run_app, intro_page, *RESTART, storage=saved(intro_page))

    assert (result["states"][-1]["title"], result["states"][-1]["widget"]) == ("Дверь", [])
    assert result["storage"] == {}


def test_markup_in_the_intro_stays_text(run_app: RunApp) -> None:
    page = build(quest_with(replace(TRIP, intro_title=MARKUP, intro=MARKUP)))

    state = drive(run_app, page, *SOLVE)["states"][-1]

    assert (state["title"], state["text"]) == (MARKUP, MARKUP)


def test_json_holds_the_intro_only_when_present() -> None:
    trips = [content_to_json(FinalMessage("т", "т", trip=t))["trip"] for t in (TRIP, INTRO_TRIP)]

    plain, with_intro = json.loads(json.dumps(trips))
    assert plain.keys() == {"year", "countries", "styles", "origin", "passengers"}
    assert with_intro == plain | {"intro_title": INTRO_TITLE, "intro": INTRO}


# The result and the saved choice.


@pytest.mark.parametrize("choice", VALID_CHOICES)
def test_reload_shows_the_invitation(
    run_app: RunApp, page: Page, choice: dict[str, object]
) -> None:
    storage = saved(page, trip=choice)

    result = drive(run_app, page, storage=storage)

    (state,) = result["states"]
    assert state["title"] == "Финал"
    assert len(state["passes"]) == 2
    assert result["storage"] == storage


@pytest.mark.parametrize("choice", [*INVALID_CHOICES, {"country": MARKUP, "month": 7}], ids=repr)
def test_bad_stored_choice_starts_the_questions(
    run_app: RunApp, page: Page, choice: object
) -> None:
    states = drive(run_app, page, *CHOOSE, storage=saved(page, trip=choice))["states"]

    assert_first_question(states[0])
    assert states[0]["pressed"] == []
    assert_result(states[-1], "Япония", "Июль 2031", "Пляж")


def test_store_without_a_trip_starts_the_questions(run_app: RunApp, page: Page) -> None:
    (state,) = drive(run_app, page, storage=saved(page))["states"]

    assert_first_question(state)


def test_change_opens_the_questions_with_the_present_choice(run_app: RunApp, page: Page) -> None:
    choice = {"country": "Остров", "month": 12, "style": "Горы и тропы"}
    actions = (CHANGE, NEXT, NEXT, DONE)

    result = drive(run_app, page, *actions, storage=saved(page, trip=choice))

    before, country, month, style, after = result["states"]
    assert_first_question(country)
    assert country["focused"] == "stage-title"
    assert (country["pressed"], country["own"]) == (["Свой вариант"], ["Остров"])
    assert (month["pressed"], style["pressed"]) == (["Декабрь"], ["Горы и тропы"])
    assert after == before | {"focused": "stage-title"}
    assert result["storage"] == saved(page, trip=choice)


def test_reload_during_a_change_shows_the_old_choice(run_app: RunApp, page: Page) -> None:
    actions = (CHANGE, ("click", "Перу"), NEXT, ("click", "Май"), NEXT)
    changing = drive(run_app, page, *actions, storage=saved(page, trip=CHOICE))
    assert changing["states"][-1]["title"] == QUESTIONS[2]

    (reloaded,) = drive(run_app, page, storage=changing["storage"])["states"]

    assert_result(reloaded, "Япония", "Июль 2031", "Пляж")


def test_restart_erases_the_choice(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, *RESTART, *SOLVE, storage=saved(page, trip=CHOICE))

    restarted, again = result["states"][2], result["states"][-1]
    assert restarted["title"] == "Дверь"
    assert (restarted["choice"], restarted["passText"], restarted["passTags"]) == (None, None, [])
    assert_first_question(again)
    assert again["pressed"] == []
    assert result["storage"] == saved(page)


def test_restart_during_the_questions(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, *CHOOSE[:3], *RESTART, storage=saved(page))

    state = result["states"][-1]
    assert (state["title"], state["step"], state["widget"]) == ("Дверь", "Загадка 1 из 1", [])
    assert state["fieldVisible"]
    assert result["storage"] == {}


@pytest.mark.parametrize("storage", ["missing", "blocked", "full"])
def test_trip_works_without_storage(run_app: RunApp, page: Page, storage: str) -> None:
    actions = (*SOLVE, *CHOOSE, CHANGE, NEXT, NEXT, DONE)

    states = drive(run_app, page, *actions, storage=storage)["states"]

    assert_result(states[-1], "Япония", "Июль 2031", "Пляж")


@pytest.mark.parametrize("stored_trip", [None, CHOICE])
def test_quest_without_a_trip_asks_nothing(run_app: RunApp, stored_trip: object) -> None:
    page = build(quest_with(None))

    played = drive(run_app, page, *SOLVE)["states"][-1]
    (restored,) = drive(run_app, page, storage=saved(page, trip=stored_trip))["states"]

    for state in (played, restored):
        assert (state["title"], state["choice"], state["passText"]) == ("Финал", None, None)
        assert "Сохранить PDF" in state["buttons"]
        assert "Изменить выбор" not in state["buttons"]


_BAD_INTROS: tuple[object, ...] = (None, 1, " ", ["т"], {})


@pytest.mark.parametrize(
    "trip",
    [
        None, 1, "x", [], {},
        *(TRIP_JSON | {"year": year} for year in (None, "2031", 2031.5)),
        *(
            TRIP_JSON | {key: value}
            for key in ("countries", "styles", "passengers")
            for value in (None, "Перу", [], [1], [""], {"length": 1})
        ),
        *(TRIP_JSON | {"origin": origin} for origin in (None, " ", 1)),
        TRIP_JSON | {"passengers": ["а", "б", "в", "г"]},
        TRIP_JSON | {"intro_title": "т"},
        TRIP_JSON | {"intro": "т"},
        *(
            TRIP_JSON | {"intro_title": "т", "intro": "т"} | {key: value}
            for key in ("intro_title", "intro")
            for value in _BAD_INTROS
        ),
    ],
    ids=repr,
)  # fmt: skip
def test_unexpected_trip_in_the_stage_shows_the_plain_invitation(
    run_app: RunApp, monkeypatch: pytest.MonkeyPatch, trip: object
) -> None:
    # The loader rejects these values, so replace the content just before the encryption.
    content = {"kind": "final", "title": "Финал", "text": "т", "stamp": "star", "trip": trip}
    monkeypatch.setattr("casefile.crypto.content_to_json", lambda _: content)
    page = build(quest_with(TRIP))

    played = drive(run_app, page, *SOLVE)["states"][-1]
    (restored,) = drive(run_app, page, storage=saved(page, trip=CHOICE))["states"]

    for state in (played, restored):
        assert (state["title"], state["cardState"]) == ("Финал", "invitation")
        assert (state["choice"], state["passes"], state["message"]) == (None, [], "")


def test_markup_in_the_trip_stays_text(run_app: RunApp) -> None:
    trip = Trip(2031, (MARKUP, "б"), (MARKUP, "г"), MARKUP, (MARKUP,))
    actions = (("click", MARKUP), NEXT, ("click", "Май"), NEXT, ("click", MARKUP), DONE)

    states = drive(run_app, build(quest_with(trip)), *SOLVE, *actions)["states"]

    final = states[-1]
    # One passenger, one pass.
    (fields,) = final["passes"]
    assert [value for _, value in fields].count(MARKUP) == 4
    assert "img" not in final["passTags"]


# The drawing, the style and the paper.


def test_pass_shows_the_shiba_in_the_hat(run_app: RunApp, page: Page) -> None:
    box = page.elements.index(page.find("div", id="pass-drawing"))
    (drawing,) = (index for index, e in enumerate(page.elements) if e.parent == box)

    pictures = [e.attrs["href"] for e in page.elements if e.parent == drawing]
    assert pictures == ["#shiba-head", "#face-happy", "#santa-hat"]
    assert {"hidden", "aria-hidden"} <= page.elements[box].attrs.keys()
    (state,) = drive(run_app, page, storage=saved(page, trip=CHOICE))["states"]
    assert state["passTags"].count("svg") == 2


def test_choice_is_between_the_text_and_the_signature(page: Page) -> None:
    order = [element.attrs.get("id") for element in page.elements]
    names = ["stage-text", "choice", "signature", "finale", "passes", "print-button"]

    assert sorted(names, key=order.index) == names


def styles(page: Page) -> tuple[str, str]:
    """Return the style sheet and its print block."""
    style = re.sub(r"/\*.*?\*/", "", page.find("style").text, flags=re.DOTALL)
    (paper,) = re.findall(r"^@media print {\n(.*?)^}", style, re.MULTILINE | re.DOTALL)
    return style, str(paper)


def test_passes_are_on_their_own_page(page: Page) -> None:
    _, paper = styles(page)

    assert re.search(r"^  #passes {\s*break-before: page;\s*}", paper, re.MULTILINE)
    assert re.search(r"^  \.pass {[^}]*break-inside: avoid;", paper, re.MULTILINE)


def test_passes_on_paper_have_the_wide_layout(page: Page) -> None:
    # The width in rem depends on the text size of the browser, the paper must not.
    style, _ = styles(page)

    (query,) = re.findall(r"^@media ([^{]+) {\n  \.pass-body {", style, re.MULTILINE)
    assert [part.strip() for part in query.split(",")] == ["print", "(min-width: 36rem)"]


def test_gap_between_the_buttons_under_the_card(page: Page) -> None:
    style, _ = styles(page)
    box = page.elements.index(page.find("div", **{"class": "keep-buttons"}))

    buttons = [e.attrs["id"] for e in page.elements if e.parent == box]
    assert buttons == ["print-button", "change-button"]
    # 12 px, beside each other and one above the other.
    assert re.search(r"^\.keep-buttons {[^}]*\bgap: 0\.75rem;", style, re.MULTILINE)


def test_own_field_is_large_enough_for_touch(page: Page) -> None:
    style, _ = styles(page)

    assert re.search(r"^\.own input {[^}]*min-height: 2\.75rem;", style, re.MULTILINE)


def test_text_of_the_documented_length_leaves_room_for_the_choice(page: Page) -> None:
    # Another test proves that the longer text without a choice fits on the page, so the
    # block must not be higher than the lines that it replaces.
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    plain, with_trip = map(int, re.findall(r"at most (\d+)\s+printed\s+lines", readme))
    style, paper = styles(page)

    def numbers(pattern: str, text: str) -> tuple[float, ...]:
        found = re.search(pattern, text, re.MULTILINE)
        assert found, pattern
        return tuple(map(float, found.groups()))

    (rule,) = re.findall(r"^#choice {(.*?)}", style, re.MULTILINE | re.DOTALL)
    size, line = numbers(r"font: ([\d.]+)rem/([\d.]+) ", rule)
    (margin,) = numbers(r"margin: 0 0 ([\d.]+)rem;", rule)
    (padding,) = numbers(r"padding: ([\d.]+)rem 0;", rule)
    (border,) = numbers(r"border-width: (\d+)px 0;", rule)
    block = 3 * size * line + margin + 2 * padding + 2 * border / 16
    (text,) = re.findall(r"\.invitation #stage-text {(.*?)}", paper, re.DOTALL)
    (text_size,) = numbers(r"font-size: ([\d.]+)rem;", text)
    (text_line,) = numbers(r"line-height: ([\d.]+);", text)

    assert block <= (plain - with_trip) * text_size * text_line


def test_three_passengers_get_three_passes(run_app: RunApp) -> None:
    trip = replace(TRIP, passengers=("Снеговик", "Лиса", "Пёс"))
    quest = quest_with(trip)
    page = build(quest)

    (final,) = run_app("decrypt", script=page.script, payload=page.payload, attempts=[["ключ"]])
    state = drive(run_app, page, *SOLVE, *CHOOSE)["states"][-1]

    assert final["trip"]["passengers"] == ["Снеговик", "Лиса", "Пёс"]
    passes = [dict(fields) for fields in state["passes"]]
    assert [(p["Пассажир"], p["Место"]) for p in passes] == [
        ("Снеговик", "1A"),
        ("Лиса", "1B"),
        ("Пёс", "1C"),
    ]
    assert state["passText"].count(DISCLAIMER) == state["passText"].count("Сиба Эйр") == 3
    assert state["passTags"].count("svg") == 3


def test_print_keeps_each_pass_whole_and_compact() -> None:
    style = render_page(quest_with(TRIP), iterations=FAST_ITERATIONS)
    paper = style[style.index("@media print {") :]

    assert re.search(r"^  \.pass {\s*margin: 0 0 5mm;\s*break-inside: avoid;", paper, re.MULTILINE)
    # A narrow pass puts the stub under the main part and does not squeeze the text.
    assert re.search(r"^  \.pass-body {\s*flex-wrap: wrap;", paper, re.MULTILINE)
    assert re.search(r"^  \.pass-main {\s*flex-basis: 20rem;", paper, re.MULTILINE)
