import hashlib
import re
from base64 import b64decode, b64encode

import pytest

from casefile.crypto import normalize_answer
from casefile.site import render_page
from support import FAST_ITERATIONS, QUEST, Page, parse_page


@pytest.fixture(scope="module")
def html() -> str:
    return render_page(QUEST, iterations=FAST_ITERATIONS)


@pytest.fixture(scope="module")
def page(html: str) -> Page:
    return parse_page(html)


def csp_hash(source: str) -> str:
    return f"'sha256-{b64encode(hashlib.sha256(source.encode()).digest()).decode()}'"


def test_payload(page: Page) -> None:
    payload = page.payload
    stages = payload.pop("stages")

    assert payload == {
        "version": 1,
        "kdf": {"name": "PBKDF2", "hash": "SHA-256", "iterations": FAST_ITERATIONS},
        "title": QUEST.title,
        "first": {
            "kind": "puzzle",
            "title": QUEST.puzzles[0].title,
            "text": QUEST.puzzles[0].text,
        },
    }
    assert len(stages) == 3
    for stage in stages:
        assert stage.keys() == {"salt", "nonce", "ct"}
        assert len(b64decode(stage["salt"], validate=True)) == 16
        assert len(b64decode(stage["nonce"], validate=True)) == 12
        assert b64decode(stage["ct"], validate=True)


def test_default_iteration_count_reaches_the_payload() -> None:
    assert parse_page(render_page(QUEST)).payload["kdf"]["iterations"] == 600_000


def test_embedded_json_is_escaped(page: Page) -> None:
    source = page.find("script", id="payload").text

    assert not set("<>&\u2028\u2029") & set(source)
    assert r"\u003c/script\u003e\u003cb\u003e\u0026\u2028\u2029$style" in source


def test_page_holds_no_answer_and_no_locked_text(html: str) -> None:
    locked = [
        *(text for puzzle in QUEST.puzzles[1:] for text in (puzzle.title, puzzle.text)),
        QUEST.final.title,
        QUEST.final.text,
        *(puzzle.answer for puzzle in QUEST.puzzles),
    ]
    normalized_page = normalize_answer(html)

    # Non-ASCII text stays readable in the page, so a plain search is enough.
    assert QUEST.title in html
    assert "\\u04" not in html
    for text in locked:
        assert text not in html
        assert normalize_answer(text) not in normalized_page


def test_content_security_policy_matches_the_inline_blocks(page: Page) -> None:
    policy = page.find("meta", **{"http-equiv": "Content-Security-Policy"}).attrs["content"]

    assert policy == (
        "default-src 'none'"
        f"; script-src {csp_hash(page.script)}"
        f"; style-src {csp_hash(page.find('style').text)}"
        "; img-src data:"
        "; base-uri 'none'; form-action 'none'"
    )
    tags = [element.tag for element in page.elements]
    assert tags.index("meta") + 1 < min(tags.index("style"), tags.index("script"))


def test_no_meta_can_navigate_away(page: Page) -> None:
    # A refresh leaves the page, and the Content-Security-Policy does not stop it.
    values = [
        (element.tag, (element.attrs["http-equiv"] or "").lower())
        for element in page.elements
        if "http-equiv" in element.attrs
    ]

    assert values == [("meta", "content-security-policy")]


def test_page_metadata(page: Page) -> None:
    assert page.find("html").attrs["lang"] == "ru"
    assert page.find("meta", name="robots").attrs["content"] == "noindex, nofollow"
    assert page.find("meta", name="referrer").attrs["content"] == "no-referrer"
    assert page.find("meta", name="viewport").attrs["content"] == (
        "width=device-width, initial-scale=1"
    )


def test_page_loads_no_resource(page: Page) -> None:
    names = {
        "src", "href", "xlink:href", "action", "srcset", "data",
        "poster", "formaction", "background", "ping",
    }  # fmt: skip
    references = [
        (element.tag, value)
        for element in page.elements
        for name, value in element.attrs.items()
        if name in names
    ]
    symbols = {f"#{element.attrs['id']}" for element in page.elements if element.tag == "symbol"}

    # A drawing refers to a symbol of the same page.
    assert {value for tag, value in references if tag == "use"} == symbols
    assert [value for tag, value in references if tag != "use"] == ["data:,"]
    assert not re.search(r"url\(|@import", page.find("style").text)


def test_browser_does_not_restore_the_form(page: Page) -> None:
    assert page.find("form", id="answer-form").attrs["autocomplete"] == "off"


def test_quest_text_keeps_its_spacing_and_wraps(page: Page) -> None:
    rules = dict(re.findall(r"^(\S+) {([^}]*)}", page.find("style").text, re.MULTILINE))

    assert "overflow-wrap: anywhere;" in rules["body"]
    assert "white-space: pre-wrap;" in rules["#stage-text"]


def test_answer_field_cannot_reach_a_url(page: Page) -> None:
    assert "name" not in page.find("input", id="answer").attrs


@pytest.mark.parametrize(
    "forbidden",
    [
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "fetch",
        "XMLHttpRequest",
        "sendBeacon",
        "WebSocket",
        "import(",
        "sessionStorage",
        "indexedDB",
        "cookie",
        "history",
        "console",
        "<!--",
    ],
)
def test_script_avoids(page: Page, forbidden: str) -> None:
    assert forbidden not in page.script


def test_script_only_reads_the_path_of_the_url(page: Page) -> None:
    # As a function argument. An assignment would open another page.
    assert re.findall(r".location.*", page.script) == ["(location.pathname), digest);"]


def test_script_reaches_the_storage_in_one_place_only(page: Page) -> None:
    assert page.script.count("globalThis.localStorage") == 1
    assert not re.search(r"(?<!globalThis\.)localStorage[.\[]", page.script)


def test_reduced_motion_stops_every_animation(page: Page) -> None:
    style = page.find("style").text
    normal, reduced = style.split("@media (prefers-reduced-motion: reduce)")

    assert "animation: " in normal
    assert "!important" not in "".join(re.findall(r"(?:animation|transition)[^;]*;", normal))
    assert re.search(r"\.snow {\s*display: none;", reduced)
    # The rule covers every element, so a new animation cannot escape it.
    assert re.search(
        r"\*,\s*\*::before,\s*\*::after {"
        r"\s*animation: none !important;\s*transition: none !important;\s*}",
        reduced,
    )


def test_every_control_is_large_enough_for_touch(page: Page) -> None:
    style = page.find("style").text
    rules = dict(re.findall(r"^(\S+) {([^}]*)}", style, re.MULTILINE))

    # 2.75rem are 44 CSS pixels at the default font size.
    assert "min-width: 2.75rem;" in rules["button"]
    assert "min-height: 2.75rem;" in rules["button"]
    assert "min-height: 2.75rem;" in rules["#answer"]
    assert "height: 2.75rem;" in re.findall(r"^\.shift input {([^}]*)}", style, re.MULTILINE)[0]
