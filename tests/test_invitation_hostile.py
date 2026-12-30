"""Limits of the invitation: what paper must show and what the screen must never hide."""

import re

import pytest

from casefile.loader import load_quest
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, parse_page

PRINT_BLOCK = re.compile(r"^@media print {\n.*?^}\n", re.MULTILINE | re.DOTALL)
MM_PER_PT = 25.4 / 72
MM_PER_PX = 25.4 / 96


@pytest.fixture(scope="module")
def style() -> str:
    page = parse_page(render_page(load_quest(EXAMPLE), iterations=FAST_ITERATIONS))
    return re.sub(r"/\*.*?\*/", "", page.find("style").text, flags=re.DOTALL)


@pytest.fixture(scope="module")
def print_style(style: str) -> str:
    (found,) = PRINT_BLOCK.findall(style)
    return str(found)


def number(pattern: str, text: str) -> float:
    found = re.search(pattern, text)
    assert found, pattern
    return float(found[1])


def test_printed_card_has_its_declared_proportion(style: str, print_style: str) -> None:
    # `aspect-ratio` applies to the box of `box-sizing`. In a content box the side padding
    # makes the card shorter than declared, and a blank band stays at the end of the page.
    (card,) = re.findall(r"^  #card\.invitation {(.*?)}", print_style, re.MULTILINE | re.DOTALL)
    ratio = number(r"aspect-ratio: 1 / ([\d.]+);", card)
    rem = number(r"\bhtml {\s*font-size: (\d+)pt;", print_style) * MM_PER_PT
    border = 2 * number(r"\n#card\.invitation {[^}]*?border: (\d+)px", style) * MM_PER_PX
    height = 2 * number(r"padding: ([\d.]+)rem [\d.]+rem;", card) * rem + border
    side = 2 * number(r"padding: [\d.]+rem ([\d.]+)rem;", card) * rem + border
    width = 210 - 2 * number(r"padding: \d+mm (\d+)mm 0;", print_style)

    if "box-sizing: border-box;" in card:
        printed = width * ratio
    else:
        printed = (width - side) * ratio + height

    assert printed / width == pytest.approx(ratio, abs=0.02)


def test_screen_hides_nothing_that_only_paper_hides(style: str) -> None:
    # The fake page knows only the `hidden` attribute, so a rule that hides a section on
    # the screen would fail no other test.
    screen = PRINT_BLOCK.sub("", style)
    hidden = {
        selector.strip()
        for selectors in re.findall(r"([^{}]*){[^{}]*display: none", screen)
        for selector in selectors.split(",")
    }

    assert not hidden & {".garland", ".masthead", ".progress", "#keep", "#restart"}


def test_paper_shows_nothing_that_the_screen_hides(print_style: str) -> None:
    # A player can print a puzzle: a closed hint must stay closed on paper.
    assert set(re.findall(r"(?<!-)(?:display|visibility|content): [^;]*;", print_style)) == {
        "display: none;"
    }


@pytest.mark.parametrize(
    ("selector", "declarations"),
    [
        # Two gold frames.
        (
            "#card.invitation",
            ["border: 4px solid var(--gold)", "outline: 1px solid var(--old-gold)"],
        ),
        # Small capitals in a colour that is readable on the paper.
        ("#final-label", ["color: var(--muted)", "text-transform: uppercase"]),
        # The bright gold has a contrast of 1.4:1 on the paper.
        (".invitation h2", ["color: var(--old-gold)", "text-align: center"]),
        ("#print-help.failed", ["color: var(--gold)"]),
    ],
)
def test_invitation_uses_its_colours(style: str, selector: str, declarations: list[str]) -> None:
    # The contrast test reads the palette, so it does not see which colour a line takes.
    (rule,) = re.findall(rf"^{re.escape(selector)} {{(.*?)}}", style, re.MULTILINE | re.DOTALL)

    for declaration in declarations:
        assert f"  {declaration};\n" in rule


def test_paws_are_between_the_title_and_the_text(style: str) -> None:
    # The document order is step, label, title, text: only these rules move the paws.
    assert re.search(r"^\.invitation > \* {\s*order: 1;\s*}", style, re.MULTILINE)
    assert re.search(
        r"^\.invitation > #final-label,\n\.invitation > h2 {\s*order: 0;\s*}", style, re.MULTILINE
    )


def test_older_safari_prints_in_colour(print_style: str) -> None:
    assert re.search(r"\bhtml {[^}]*-webkit-print-color-adjust: exact;", print_style)
