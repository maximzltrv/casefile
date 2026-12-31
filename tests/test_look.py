# ruff: noqa: RUF001 - Cyrillic test data
"""The heading, the drawings, the progress and the reactions of the mascot."""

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
    for name in ("mascot", "reaction", "paws", "finale"):
        assert example.find("div", id=name).attrs["aria-hidden"] == "true"
    for element in example.elements:
        if any(outer.tag == "svg" for outer in ancestors(example, element)):
            assert not {"tabindex", "role", "aria-label"} & element.attrs.keys()
            assert element.tag not in {"a", "button", "title", "text", "image", "animate"}


def test_page_has_only_its_own_buttons(example: Page) -> None:
    buttons = [e.attrs["id"] for e in example.elements if e.tag == "button"]

    assert buttons == [
        "submit", "hint-button", "print-button", "change-button",
        "restart-button", "restart-yes", "restart-no",
    ]  # fmt: skip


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
    assert len(html.encode()) < 140 * 1024


# The heading above the card.


def test_quest_name_is_the_heading_above_the_card(run_app: RunApp) -> None:
    title = "Очень длинное название " * 10
    quest = quest_of("text")
    page = build(Quest(title, quest.puzzles, FinalMessage("Финал", "Конец")))

    (heading,) = (element for element in page.elements if element.tag == "h1")
    card = page.find("article", id="card")
    assert heading.attrs["id"] == "quest-title"
    assert not any(outer is card for outer in ancestors(page, heading))
    order = [element.attrs.get("id") for element in page.elements]
    assert order.index("quest-title") < order.index("card")
    assert run_app("play", **page.as_request(), inputs=[])[0]["questTitle"] == title


def test_mascot_has_its_own_place_beside_the_heading(example: Page) -> None:
    # Two items of one row that wraps, so the mascot never covers the quest name.
    heading = example.find("h1", id="quest-title")
    mascot = example.find("div", id="mascot")
    style = example.find("style").text

    assert heading.parent is not None
    assert heading.parent == mascot.parent
    assert example.elements[heading.parent].attrs["class"] == "masthead"
    assert re.search(r"^\.masthead {\s*display: flex;\s*flex-wrap: wrap;", style, re.MULTILINE)
    (place,) = re.findall(r"^#mascot {(.*?)}", style, re.MULTILINE | re.DOTALL)
    assert "position: relative;" in place
    assert not re.search(r"\b(top|right|bottom|left|inset|transform):", place)
    # The mascot sinks less than the padding of the card, so it covers no text there.
    (sink,) = re.findall(r"margin: 0 [\d.]+rem -([\d.]+)rem auto;", place)
    (padding,) = re.findall(r"^#card {[^}]*padding: ([\d.]+)rem", style, re.MULTILINE)
    assert float(sink) < float(padding)


def test_page_holds_no_part_of_the_program_window(html: str, example: Page) -> None:
    classes = {name for e in example.elements for name in (e.attrs.get("class") or "").split()}
    ids = {element.attrs.get("id") for element in example.elements}

    removed = {"title-bar", "window-buttons", "window-body", "status-bar", "counter", "sparkle"}
    assert not removed & (classes | ids)
    assert not [element for element in example.elements if element.tag == "footer"]
    style = example.find("style").text
    for name in ("title-bar", "window", "status-bar", "sparkle", "footer", "--gel"):
        assert name not in style
    for font in ("Verdana", "Tahoma", "Trebuchet"):
        assert font not in style
    for text in ("посетитель", "000001", "800×600"):
        assert text not in html


def test_every_class_of_the_style_sheet_is_in_use(example: Page) -> None:
    style = re.sub(r"/\*.*?\*/", "", example.find("style").text, flags=re.DOTALL)
    selectors = " ".join(re.findall(r"([^{}]+){", style))
    names = set(re.findall(r"\.([a-z][\w-]*)", selectors))
    used = {name for e in example.elements for name in (e.attrs.get("class") or "").split()}

    # The script sets the other classes; it makes `mark-1` and `mark-2` from a number.
    unused = {name for name in names - used if not re.search(rf"\b{name}\b", example.script)}
    assert unused == {"mark-1", "mark-2"}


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
    assert later == wrong | {"mascot": "", "reaction": ""}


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


# The small face beside the result.


def test_small_face_is_beside_the_result(example: Page) -> None:
    face = example.find("div", id="reaction")
    message = example.find("p", id="message")

    # Not inside the message: the script replaces the content of that element.
    assert face.parent is not None
    assert face.parent == message.parent
    row = example.elements[face.parent]
    assert not any("aria-hidden" in outer.attrs for outer in ancestors(example, row))
    faces = {
        element.attrs["href"]
        for element in example.elements
        if element.tag == "use" and face in ancestors(example, element)
    }
    assert {"#face-happy", "#face-puzzled"} <= faces


def test_small_face_shows_only_a_reaction_and_keeps_its_place(example: Page) -> None:
    # `visibility` keeps the space, so nothing moves when the face appears.
    style = example.find("style").text

    assert re.search(r"^#reaction {[^}]*visibility: hidden;", style, re.MULTILINE)
    assert re.search(
        r"^#reaction\.happy,\n#reaction\.puzzled {\s*visibility: visible;\s*}", style, re.MULTILINE
    )
    assert not re.search(r"^#reaction[^{]*{[^}]*display: none", style, re.MULTILINE)
    # Two lines of the text; the length is the fallback for a browser without `lh`.
    assert re.search(
        r"^\.result {[^}]*min-height: 3\.375rem;\s*min-height: 2lh;", style, re.MULTILINE
    )


@pytest.mark.parametrize("answer", ["", "мимо"])
def test_small_face_is_puzzled_after_a_wrong_answer(
    run_app: RunApp, page: Page, answer: str
) -> None:
    attempt = (("type", answer), SUBMIT)

    result = drive(run_app, page, *attempt, *attempt, WAIT)

    # A repeated answer keeps the face until its own timer ends.
    assert [state["reaction"] for state in result["states"]] == [
        "", "", "puzzled", "puzzled", "puzzled", "",
    ]  # fmt: skip
    assert {state["reaction"] for state in result["decrypting"]} <= {""}
    assert result["states"][-1]["message"] == "Неверно"


def test_small_face_is_happy_after_the_right_answer(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, *WRONG, *RIGHT, WAIT)

    (success,) = result["successes"]
    assert (success["message"], success["reaction"]) == ("Верно!", "happy")
    # The next puzzle starts without a reaction.
    assert [state["reaction"] for state in result["states"][-2:]] == ["", ""]


def test_small_face_ignores_what_is_not_a_wrong_answer(run_app: RunApp, page: Page) -> None:
    melody = drive(run_app, build(quest_of("melody")), SUBMIT)
    # The failure comes while the face still shows the reaction to an empty answer.
    failure = drive(run_app, page, ("type", ""), SUBMIT, *WRONG, brokenDecrypt=True)

    assert failure["states"][-2]["reaction"] == "puzzled"
    for state in (melody["states"][-1], failure["states"][-1]):
        assert (state["messageState"], state["reaction"]) == ("wrong", "")


def test_restart_calms_the_small_face(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, *RIGHT, *WRONG, *RESTART, WAIT)

    assert [state["reaction"] for state in result["states"][-4:]] == ["puzzled", "puzzled", "", ""]


def test_small_face_leaves_with_the_last_puzzle(run_app: RunApp) -> None:
    result = drive(run_app, build(quest_of("text")), *RIGHT)

    assert (result["states"][-1]["title"], result["states"][-1]["reaction"]) == ("Финал", None)


@pytest.mark.parametrize("solved", [0, 1])
def test_result_row_leaves_only_the_final_message(
    run_app: RunApp, page: Page, solved: int
) -> None:
    storage = {storage_key(page): stored(*["полная луна"] * solved)}

    result = drive(run_app, page, *RIGHT * (3 - solved), *RESTART, storage=storage)

    # The row keeps its height on a puzzle, so it stays there also while it is empty.
    puzzles = result["states"][: 1 + 2 * (3 - solved) - 1]
    final = result["states"][len(puzzles)]
    assert all(state["resultRow"] for state in [*puzzles, *result["successes"]])
    assert (final["title"], final["resultRow"]) == ("Финал", False)
    assert result["states"][-1]["resultRow"]


def test_result_row_is_hidden_after_a_reload_of_a_finished_quest(
    run_app: RunApp, page: Page
) -> None:
    storage = {storage_key(page): stored(*["полная луна"] * 3)}

    result = drive(run_app, page, storage=storage)

    (start,) = result["states"]
    assert (start["title"], start["resultRow"]) == ("Финал", False)


# The step.


def test_step_is_above_the_title_and_describes_it(example: Page) -> None:
    title = example.find("h2", id="stage-title")
    step = example.find("p", id="step")

    assert title.attrs["aria-describedby"] == "step"
    order = [element.attrs.get("id") for element in example.elements]
    assert order.index("quest-title") < order.index("step") < order.index("stage-title")
    card = example.find("article", id="card")
    assert any(outer is card for outer in ancestors(example, step))


@pytest.mark.parametrize("solved", [0, 1, 2, 3])
def test_step_is_exposed_once(run_app: RunApp, page: Page, solved: int) -> None:
    storage = {storage_key(page): stored(*["полная луна"] * solved)}

    result = drive(run_app, page, *RIGHT * (3 - solved), storage=storage)

    steps = list(dict.fromkeys(tuple(state["spokenSteps"]) for state in result["states"]))
    assert steps == [*((f"Загадка {n} из 3",) for n in range(solved + 1, 4)), ()]
    for state in result["states"]:
        assert state["spokenSteps"] == [state["titleDescription"]] * bool(state["step"])


# The paws.


def test_paws_are_beside_the_step(example: Page) -> None:
    step = example.find("p", id="step")
    paws = example.find("div", id="paws")

    assert step.parent is not None
    assert step.parent == paws.parent
    assert example.elements[step.parent].attrs == {"class": "progress"}
    # Nothing is between the text and the paws, and the title comes after both.
    order = [element.attrs.get("id") for element in example.elements]
    assert order.index("paws") == order.index("step") + 1
    assert order.index("paws") < order.index("stage-title")


def test_many_paws_wrap_inside_the_card(example: Page) -> None:
    style = example.find("style").text

    for selector in (r"\.progress", "#paws"):
        assert re.search(rf"^{selector} {{[^}}]*flex-wrap: wrap;", style, re.MULTILINE)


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
