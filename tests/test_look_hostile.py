"""Limits of the decoration: what it must never load, cover, hide or change."""

import re
from collections.abc import Callable
from typing import Any

import pytest

from casefile.loader import load_quest
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Element, Page, parse_page, storage_key
from test_look import EMPTY, FILLED, RESTART, RIGHT, WAIT, WRONG, ancestors, drive
from test_widgets import SUBMIT, build, quest_of, stored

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
            # The base64 of a hash in the policy can hold "//" by chance. Another
            # test compares the whole policy.
            if element.attrs.get("http-equiv") != "Content-Security-Policy":
                assert "//" not in (value or ""), (element.tag, name)


def test_browser_never_repaints_the_page_for_a_dark_theme(example: Page) -> None:
    # Without `only` a forced dark theme makes the bell labels unreadable.
    assert re.search(r"color-scheme: only light;", rule(example, ":root"))
    assert example.find("style").text.count("color-scheme:") == 1


def test_bell_label_lies_on_one_tone(example: Page) -> None:
    gradient = re.search(r"background: linear-gradient\((.*)\);", rule(example, ".bell"))

    assert gradient
    stops = re.findall(r"(#\w+) (\d+)%", gradient[1])
    # The label is one line in the middle of the bell.
    ((first, start), (last, end)) = stops
    assert first == last
    assert int(start) <= 25
    assert int(end) >= 75


def test_glow_stays_behind_the_mascot(example: Page) -> None:
    # The ring and the glow leave the card for the layer of `main`. A z-index of the
    # card would keep them above the mascot.
    assert "z-index: -1;" in rule(example, "#card::before,\n#card::after")
    # A ring drawn by the card itself would cut the chin of the mascot.
    assert rule(example, "#card.solved").strip() == "box-shadow: none;"
    assert "isolation: isolate;" in rule(example, "main")
    assert not re.search(r"z-index|isolation|transform|opacity|filter", rule(example, "#card"))


def test_sky_reaches_the_end_of_the_page(example: Page) -> None:
    # A bottom margin of the last element would collapse through the body.
    assert re.search(r"min-height: 100vh;", rule(example, "body"))
    assert re.search(r"margin: 0 auto;", rule(example, "main"))
    assert re.search(r"padding: 0\.5rem 0\.75rem 2rem;", rule(example, "main"))
    (body,) = (index for index, e in enumerate(example.elements) if e.tag == "body")
    children = [e.tag for e in example.elements if e.parent == body and e.tag != "script"]
    assert children[-1] == "main"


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
    for selector in (".snow", "#card::before,\n#card::after"):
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


# The small face and the step, final gate.


def test_style_sheet_cannot_load_a_resource(example: Page) -> None:
    # Function names have no fixed case, and image-set() takes an address without url().
    style = example.find("style").text.lower()

    assert not re.search(r"\b(url|src|image|image-set|cross-fade)\(|@import|@font-face|//", style)


def test_both_faces_agree_at_every_moment(run_app: RunApp, page: Page) -> None:
    empty = (("type", ""), SUBMIT)

    result = drive(
        run_app, page, *empty, *WRONG, *WRONG, WAIT, *WRONG, *RIGHT, *empty, *RESTART, *RIGHT * 3
    )

    moments = [*result["states"], *result["decrypting"], *result["successes"]]
    assert {state["reaction"] for state in moments} == {None, "", "puzzled", "happy"}
    for state in moments:
        # The final message hides the mascot and the row of the small face.
        assert state["reaction"] == state["mascot"]


def test_style_sheet_draws_the_face_of_the_state(example: Page) -> None:
    style = example.find("style").text

    assert re.search(
        r"^\.happy \.face-happy,\n\.puzzled \.face-puzzled {\s*display: inline;", style, re.M
    )
    hidden = re.search(r"([^{}]*){\s*display: none;\s*}", style)
    assert hidden
    assert {selector.strip() for selector in hidden[1].split(",")} == {
        ".face-happy", ".face-puzzled", ".happy .face-calm", ".puzzled .face-calm",
    }  # fmt: skip


def test_style_sheet_hides_no_text(example: Page) -> None:
    # The fake page knows only the `hidden` attribute, so a rule could hide the step
    # or the result and no other test would fail.
    for selector in ("#step", "#message", ".result", ".heading", ".progress", ".masthead", "h1"):
        assert not re.search(r"display: none|visibility|opacity|clip", rule(example, selector))


def test_small_face_fits_its_row(example: Page) -> None:
    # With large text the face gives way to the word beside it.
    assert re.search(r"flex: 0 1 ", rule(example, "#reaction"))
    # The jump follows the size of the drawing: a fixed length throws the small face
    # over the check button.
    hop = re.search(
        r"@keyframes hop {\s*50% {\s*transform: translateY\(-(\d+)%\);", example.find("style").text
    )
    assert hop
    assert int(hop[1]) <= 10


def test_step_comes_into_view_with_the_title(example: Page) -> None:
    # The focus scrolls only to the title, and the step is above it.
    margin = re.search(
        r"^h2 {[^}]*scroll-margin-top: ([\d.]+)rem;", example.find("style").text, re.M
    )

    assert margin
    assert float(margin[1]) >= 2


# The result row, final gate.


def test_no_rule_shows_a_hidden_element(example: Page) -> None:
    # The fake page knows only the attribute. In a browser a rule with `display`
    # shows the element again, as the row of the result, which is a flex box.
    style = example.find("style").text

    assert "display: none !important;" in rule(example, "[hidden]")
    assert len(re.findall(r"display:[^;}]*!important", style)) == 1


def test_progress_text_is_visible_during_the_restore(run_app: RunApp, page: Page) -> None:
    storage = {storage_key(page): stored(*["полная луна"] * 3)}

    result = drive(run_app, page, storage=storage)

    # Also before the final message, which hides the row of this text.
    (waiting,) = result["decrypting"]
    assert (waiting["message"], waiting["resultRow"]) == ("Восстанавливаем прогресс…", True)
