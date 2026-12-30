# ruff: noqa: RUF001 - Cyrillic test data
"""The program window, the drawings and the reactions of the mascot."""

import re
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from casefile.loader import load_quest
from casefile.model import FinalMessage, Quest
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Element, Page, parse_page, storage_key
from test_widgets import SOLUTIONS, SUBMIT, build, quest_of, stored

RunApp = Callable[..., Any]
Action = tuple[str, ...]

EMPTY, FILLED = "paw", "paw filled"
WRONG = (("type", "мимо"), SUBMIT)
RIGHT = (("type", "полная луна"), SUBMIT)
WAIT = ("wait",)
RESTART = (("click", "Начать заново"), ("click", "Да, стереть"))


@pytest.fixture(scope="module")
def html() -> str:
    return render_page(load_quest(EXAMPLE), iterations=FAST_ITERATIONS)


@pytest.fixture(scope="module")
def example(html: str) -> Page:
    return parse_page(html)


@pytest.fixture(scope="module")
def page() -> Page:
    return build(quest_of("text", "text", "text"))


def drive(run_app: RunApp, page: Page, *actions: Action, **options: object) -> dict[str, Any]:
    result: dict[str, Any] = run_app("drive", **page.as_request(), actions=actions, **options)
    return result


def ancestors(page: Page, element: Element) -> Iterator[Element]:
    """Yield the element and everything around it."""
    yield element
    while element.parent is not None:
        element = page.elements[element.parent]
        yield element


# The drawings.


def test_drawings_are_hidden_from_assistive_technology(example: Page) -> None:
    drawings = [element for element in example.elements if element.tag == "svg"]

    assert len(drawings) > 5
    for drawing in drawings:
        assert drawing.attrs["aria-hidden"] == "true"
        assert drawing.attrs["focusable"] == "false"
    for name in ("mascot", "paws", "finale"):
        assert example.find("div", id=name).attrs["aria-hidden"] == "true"
    for element in example.elements:
        if any(outer.tag == "svg" for outer in ancestors(example, element)):
            assert not {"tabindex", "role", "aria-label"} & element.attrs.keys()
            assert element.tag not in {"a", "button", "title", "text", "image", "animate"}


def test_window_buttons_are_only_a_drawing(example: Page) -> None:
    drawing = example.find("svg", **{"class": "window-buttons"})

    assert drawing.attrs["aria-hidden"] == "true"
    assert not {"button", "a"} & {outer.tag for outer in ancestors(example, drawing)}
    buttons = [e.attrs["id"] for e in example.elements if e.tag == "button"]
    assert buttons == ["submit", "hint-button", "restart-button", "restart-yes", "restart-no"]


def test_page_needs_no_namespace_no_address_and_no_inline_style(html: str, example: Page) -> None:
    assert "xmlns" not in html
    assert "createElementNS" not in html
    assert not re.search(r"https?://", html, re.IGNORECASE)
    for element in example.elements:
        assert not [name for name in element.attrs if name == "style" or name.startswith("on")]


def test_ids_are_unique(example: Page) -> None:
    ids = [element.attrs["id"] for element in example.elements if "id" in element.attrs]

    assert len(ids) == len(set(ids))


def test_example_page_stays_small(html: str) -> None:
    # The iteration count has more digits in a real build; that is all.
    assert len(html.encode()) < 80 * 1024


# The window and the footer.


def test_title_bar_holds_the_page_heading(run_app: RunApp) -> None:
    title = "Очень длинное название " * 10
    quest = quest_of("text")
    page = build(Quest(title, quest.puzzles, FinalMessage("Финал", "Конец")))

    (heading,) = (element for element in page.elements if element.tag == "h1")
    assert any(e.attrs.get("class") == "title-bar" for e in ancestors(page, heading))
    assert run_app("play", **page.as_request(), inputs=[])[0]["questTitle"] == title


def test_footer_is_static(example: Page) -> None:
    assert example.find("span", **{"class": "counter"}).text == "000001"
    assert "counter" not in example.script
    (joke,) = (e.text for e in example.elements if e.text.startswith("Сайт лучше всего смотреть"))
    assert "800×600" in joke


def test_animations_change_only_transform_and_opacity(example: Page) -> None:
    style = example.find("style").text
    keyframes = re.findall(r"@keyframes [\w-]+ {(.*?)\n}", style, re.DOTALL)

    assert len(keyframes) == style.count("@keyframes") > 0
    changed = {name for block in keyframes for name in re.findall(r"([\w-]+):", block)}
    assert changed == {"transform", "opacity"}
    # Everything animated has keyframes, so there is no transition of another property.
    assert re.findall(r"transition: [^;]*;", style) == ["transition: none !important;"]


# The mascot.


def test_mascot_tilts_its_head_after_a_wrong_answer(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, *WRONG, WAIT)

    start, _, wrong, later = result["states"]
    assert (start["mascot"], wrong["mascot"], later["mascot"]) == ("", "puzzled", "")
    # The state never blocks the controls, and its end changes nothing else.
    assert wrong["busy"] == [False, False]
    assert later == wrong | {"mascot": ""}


@pytest.mark.parametrize("answer", ["", " ?! "])
def test_mascot_tilts_its_head_after_an_empty_answer(
    run_app: RunApp, page: Page, answer: str
) -> None:
    result = drive(run_app, page, ("type", answer), SUBMIT, WAIT)

    assert [state["mascot"] for state in result["states"]] == ["", "", "puzzled", ""]


def test_mascot_is_calm_during_the_next_check(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, *WRONG, *WRONG, WAIT)

    assert [state["mascot"] for state in result["decrypting"]] == ["", ""]
    assert [state["mascot"] for state in result["states"]] == [
        "", "", "puzzled", "puzzled", "puzzled", "",
    ]  # fmt: skip


def test_mascot_is_happy_during_the_success_state(run_app: RunApp, page: Page) -> None:
    # The right answer comes before the tilt ends. Its timer must not stop the joy.
    result = drive(run_app, page, *WRONG, *RIGHT, WAIT)

    (success,) = result["successes"]
    assert (success["mascot"], success["cardState"]) == ("happy", "solved")
    assert [state["mascot"] for state in result["states"][-2:]] == ["", ""]


def test_mascot_ignores_what_is_not_a_wrong_answer(run_app: RunApp, page: Page) -> None:
    melody = drive(run_app, build(quest_of("melody")), SUBMIT)
    failure = drive(run_app, page, *WRONG, brokenDecrypt=True)

    for state in (melody["states"][-1], failure["states"][-1]):
        assert state["messageState"] == "wrong"
        assert state["mascot"] == ""


def test_restart_calms_the_mascot(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, *RIGHT, *WRONG, *RESTART, WAIT)

    assert [state["mascot"] for state in result["states"][-4:]] == ["puzzled", "puzzled", "", ""]


def test_final_message_shows_the_large_drawing(run_app: RunApp) -> None:
    result = drive(run_app, build(quest_of("text")), *RIGHT, *RESTART)

    (success,) = result["successes"]
    start, _, final, _, restarted = result["states"]
    # The large drawing must not give the end away before the final message.
    for state in (result["loading"], start, success, restarted):
        assert (state["finale"], state["mascot"] is None) == (False, False)
    assert final["title"] == "Финал"
    assert (final["finale"], final["mascot"]) == (True, None)


# The paws.


def test_paws_count_the_solved_puzzles(run_app: RunApp) -> None:
    page = build(quest_of(*SOLUTIONS))
    actions = [action for _, _, steps in SOLUTIONS.values() for action in (*steps, SUBMIT)]

    result = drive(run_app, page, *actions)

    def paws(solved: int) -> list[str]:
        return [FILLED] * solved + [EMPTY] * (len(SOLUTIONS) - solved)

    titles = [*(f"Загадка {kind}" for kind in SOLUTIONS), "Финал"]
    for state in result["states"]:
        assert state["paws"] == paws(titles.index(state["title"]))
    # The new paw is filled as soon as the answer is accepted.
    assert [state["paws"] for state in result["successes"]] == [paws(n) for n in range(1, 7)]


def test_wrong_answer_fills_no_paw(run_app: RunApp, page: Page) -> None:
    assert drive(run_app, page, *WRONG)["states"][-1]["paws"] == [EMPTY] * 3


@pytest.mark.parametrize("solved", [0, 1, 2, 3])
def test_paws_after_restored_progress_and_restart(run_app: RunApp, page: Page, solved: int) -> None:
    storage = {storage_key(page): stored(*["полная луна"] * solved)}

    result = drive(run_app, page, *(RESTART if solved else ()), storage=storage)

    assert result["states"][0]["paws"] == [FILLED] * solved + [EMPTY] * (3 - solved)
    assert result["states"][0]["finale"] == (solved == 3)
    assert result["states"][-1]["paws"] == [EMPTY] * 3


def test_single_puzzle_has_a_single_paw(run_app: RunApp) -> None:
    assert drive(run_app, build(quest_of("text")))["states"][0]["paws"] == [EMPTY]
