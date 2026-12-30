"""Limits of the decoration: what it must never load, cover, hide or change."""

import re
from collections.abc import Callable
from typing import Any

import pytest

from casefile.loader import load_quest
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Element, Page, parse_page
from test_look import EMPTY, FILLED, RESTART, RIGHT, WAIT, WRONG, ancestors, drive
from test_widgets import SUBMIT, build, quest_of

RunApp = Callable[..., Any]


@pytest.fixture(scope="module")
def example() -> Page:
    return parse_page(render_page(load_quest(EXAMPLE), iterations=FAST_ITERATIONS))


@pytest.fixture(scope="module")
def page() -> Page:
    return build(quest_of("text", "text", "text"))


def is_hidden(page: Page, element: Element) -> bool:
    return any(outer.attrs.get("aria-hidden") == "true" for outer in ancestors(page, element))


def rule(page: Page, selector: str) -> str:
    found = re.search(rf"^{re.escape(selector)} {{(.*?)}}", page.find("style").text, re.M | re.S)
    assert found, selector
    return found[1]


def test_no_attribute_can_load_a_resource(example: Page) -> None:
    # SVG presentation attributes take url(...) too: fill, filter, mask, clip-path.
    loaders = {"img", "image", "iframe", "object", "embed", "video", "audio", "feimage", "source"}

    assert not loaders & {element.tag for element in example.elements}
    for element in example.elements:
        if any(outer.tag == "svg" for outer in ancestors(example, element)):
            # The parser gives tag names in lower case. `set` and `animate...` can
            # change a reference while the page is open.
            assert element.tag not in {"foreignobject", "script", "set"}
            assert not element.tag.startswith("animate")
        for name, value in element.attrs.items():
            assert "url(" not in (value or "").lower(), (element.tag, name)
            assert not (value or "").strip().startswith("//"), (element.tag, name)


def test_every_drawn_reference_has_its_symbol(example: Page) -> None:
    # A wrong id draws nothing and gives no error.
    symbols = {e.attrs["id"] for e in example.elements if e.tag == "symbol"}
    uses = [e.attrs["href"] for e in example.elements if e.tag == "use"]

    assert uses
    assert set(uses) <= {f"#{symbol}" for symbol in symbols}


def test_copied_paw_holds_no_id(example: Page) -> None:
    paws = example.find("div", id="paws")

    copied = [
        element
        for element in example.elements
        if element is not paws and any(outer is paws for outer in ancestors(example, element))
    ]
    assert copied
    assert not [element for element in copied if "id" in element.attrs]


def test_text_state_stays_available_to_assistive_technology(example: Page) -> None:
    for tag, name in (
        ("h1", "quest-title"),
        ("h2", "stage-title"),
        ("p", "step"),
        ("p", "message"),
    ):
        assert not is_hidden(example, example.find(tag, id=name))
    headings = [e.tag for e in example.elements if re.fullmatch(r"h[1-6]", e.tag)]
    assert headings == ["h1", "h2"]
    live = [e.attrs["id"] for e in example.elements if {"role", "aria-live"} & e.attrs.keys()]
    assert live == ["message", "restart-confirm"]


def test_decoration_takes_no_taps(example: Page) -> None:
    # These two boxes lie over the page or over the card.
    for selector in (".snow", "#card::after"):
        assert re.search(r"pointer-events: none;", rule(example, selector))


def test_tilt_never_outlives_a_technical_failure(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, ("type", ""), SUBMIT, *WRONG, WAIT, brokenDecrypt=True)

    assert [state["mascot"] for state in result["states"]] == ["", "", "puzzled", "puzzled", "", ""]


def test_reactions_and_paws_work_without_storage(run_app: RunApp, page: Page) -> None:
    result = drive(
        run_app, page, *RIGHT, *WRONG, *RIGHT, *RESTART, brokenStorage=["getItem", "setItem"]
    )

    assert [state["mascot"] for state in result["successes"]] == ["happy", "happy"]
    paws = [state["paws"].count(FILLED) for state in result["states"]]
    assert paws == [0, 0, 1, 1, 1, 1, 2, 2, 0]
    assert result["states"][-1]["paws"] == [EMPTY] * 3


def test_second_game_repeats_the_whole_decoration(run_app: RunApp) -> None:
    single = build(quest_of("text"))

    result = drive(run_app, single, *RIGHT, *RESTART, *WRONG, *RIGHT)

    start, _, final, _, again, _, wrong, _, second = result["states"]
    # The restart moves the focus to the title; everything else is as at the start.
    assert again == start | {"focused": "stage-title"}
    assert (wrong["mascot"], wrong["finale"], wrong["paws"]) == ("puzzled", False, [EMPTY])
    assert second == final
    assert [(s["mascot"], s["cardState"]) for s in result["successes"]] == [("happy", "solved")] * 2
