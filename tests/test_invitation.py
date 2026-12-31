# ruff: noqa: RUF001 - Cyrillic test data
"""The envelope puzzle, the invitation, its print version and long quest names."""

import json
import re
from collections.abc import Callable
from dataclasses import replace
from importlib.resources import files
from typing import Any

import pytest

from casefile.content import content_to_json
from casefile.crypto import normalize_answer
from casefile.loader import parse_quest
from casefile.model import STAMPS, EnvelopeWidget, FinalMessage, Puzzle, Quest
from casefile.site import render_page
from support import FAST_ITERATIONS, Element, Page, parse_page, storage_key

RunApp = Callable[..., Any]
Action = tuple[str, ...]

PHRASE = "якорь мармелад телескоп овраг"
LABEL, SIGNATURE = "Особая метка", "Подпись снегиря"
MARKUP = '<img src=x onerror="x">'
FULL = FinalMessage("Финал", "Секретный текст", LABEL, SIGNATURE, "heart")
BARE = FinalMessage("Финал", "Секретный текст")
HELP = "Окно печати не открылось? Сделайте снимок экрана или откройте ссылку в Safari или Chrome."
SOLVE = (("type", " Якорь, МАРМЕЛАД телескоп овраг!"), ("submit",))
PRINT = ("click", "Сохранить PDF")
RESTART = (("click", "Начать заново"), ("click", "Да, стереть"))


def envelope_quest(final: FinalMessage = FULL, title: str = "Квест") -> Quest:
    return Quest(title, (Puzzle("Конверт", "Где он?", PHRASE, widget=EnvelopeWidget()),), final)


def build(quest: Quest) -> Page:
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


@pytest.fixture(scope="module")
def page() -> Page:
    return build(envelope_quest())


@pytest.fixture(scope="module")
def style(page: Page) -> str:
    return re.sub(r"/\*.*?\*/", "", page.find("style").text, flags=re.DOTALL)


@pytest.fixture(scope="module")
def print_style(style: str) -> str:
    (found,) = re.findall(r"^@media print {\n(.*?)^}", style, re.MULTILINE | re.DOTALL)
    return str(found)


def drive(run_app: RunApp, page: Page, *actions: Action, **options: object) -> dict[str, Any]:
    result: dict[str, Any] = run_app("drive", **page.as_request(), actions=actions, **options)
    return result


def finished(run_app: RunApp, page: Page, *actions: Action, **options: object) -> dict[str, Any]:
    """Load the page with the saved answer and perform the actions on the invitation."""
    storage = {storage_key(page): json.dumps({"answers": [PHRASE]})}
    return drive(run_app, page, *actions, storage=storage, **options)


# The JSON form.


def test_json_form_of_the_final_message() -> None:
    assert content_to_json(FULL) == {
        "kind": "final",
        "title": "Финал",
        "text": "Секретный текст",
        "label": LABEL,
        "signature": SIGNATURE,
        "stamp": "heart",
    }
    assert content_to_json(BARE) == {
        "kind": "final",
        "title": "Финал",
        "text": "Секретный текст",
        "stamp": "star",
    }


def test_json_form_of_the_envelope_puzzle() -> None:
    assert content_to_json(envelope_quest().puzzles[0]) == {
        "kind": "puzzle",
        "title": "Конверт",
        "text": "Где он?",
        "widget": {"kind": "envelope"},
    }


def test_browser_decrypts_the_envelope_puzzle_and_the_invitation(run_app: RunApp) -> None:
    definition = {
        "title": "Квест",
        "puzzle": [
            {"title": "Дверь", "text": "Открытый текст", "answer": "ключ"},
            {"title": "Конверт", "text": "Где он?", "kind": "envelope", "answer": PHRASE},
        ],
        "final": {
            "title": "Финал",
            "text": "Секретный текст",
            "label": LABEL,
            "signature": SIGNATURE,
            "stamp": "plane",
        },
    }
    page = build(parse_quest(definition))

    envelope, final, wrong = run_app(
        "decrypt",
        script=page.script,
        payload=page.payload,
        attempts=[["ключ"], ["ключ", PHRASE], ["ключ", "якорь мармелад овраг телескоп"]],
    )

    assert envelope == {
        "kind": "puzzle",
        "title": "Конверт",
        "text": "Где он?",
        "widget": {"kind": "envelope"},
    }
    assert final == {
        "kind": "final",
        "title": "Финал",
        "text": "Секретный текст",
        "label": LABEL,
        "signature": SIGNATURE,
        "stamp": "plane",
    }
    assert wrong is None


# What is public.


def without_ciphertext(html: str) -> str:
    """Return the page without the base64 values, which are random in every build."""
    for stage in parse_page(html).payload["stages"]:
        assert stage.keys() == {"salt", "nonce", "ct"}
        for value in stage.values():
            html = html.replace(value, "")
    return html


def test_public_part_holds_nothing_of_the_invitation() -> None:
    public = without_ciphertext(render_page(envelope_quest(), iterations=FAST_ITERATIONS))

    for text in (LABEL, SIGNATURE, FULL.title, FULL.text, PHRASE, *PHRASE.split()):
        assert text not in public
        assert normalize_answer(text) not in normalize_answer(public)
    payload = json.dumps(parse_page(public).payload, ensure_ascii=False)
    for name in ("label", "signature", "stamp", *STAMPS):
        assert name not in payload
    # The template names every drawing. The build adds no name to it.
    templates = "".join(
        (files("casefile") / "templates" / name).read_text(encoding="utf-8")
        for name in ("index.html", "style.css", "app.js")
    )
    for name in STAMPS:
        assert public.count(name) == templates.count(name) > 0


def test_pages_for_different_stamps_differ_only_in_the_ciphertext() -> None:
    pages = [
        render_page(envelope_quest(replace(FULL, stamp=stamp)), iterations=FAST_ITERATIONS)
        for stamp in STAMPS
    ]

    assert len({without_ciphertext(html) for html in pages}) == 1
    assert len({len(html) for html in pages}) == 1


# The envelope puzzle on the page.


def test_envelope_shows_a_drawing_above_the_answer_field(run_app: RunApp, page: Page) -> None:
    (start,) = drive(run_app, page)["states"]

    assert start["fieldVisible"]
    assert start["widget"] == []
    assert start["widgetTags"][0] == "svg"
    # The drawing has no control.
    assert start["buttons"] == ["Проверить"]
    assert not {"button", "input", "a"} & set(start["widgetTags"])
    assert page.find("label", **{"for": "answer"}).text == "Ответ"
    order = [element.attrs.get("id") for element in page.elements]
    assert order.index("widget") < order.index("answer-field")


def test_template_of_the_envelope_is_hidden_and_holds_no_id(page: Page) -> None:
    box = page.find("div", id="envelope")
    index = page.elements.index(box)

    assert {"hidden", "aria-hidden"} <= box.attrs.keys()
    (drawing,) = (element for element in page.elements if element.parent == index)
    assert (drawing.tag, drawing.attrs["aria-hidden"]) == ("svg", "true")
    # The script copies the drawing, and two equal ids are an error.
    inside = [index]
    for number, element in enumerate(page.elements):
        if element.parent in inside:
            inside.append(number)
            assert "id" not in element.attrs


def test_envelope_accepts_the_phrase_after_a_wrong_answer(run_app: RunApp, page: Page) -> None:
    result = drive(run_app, page, ("type", "якорь мармелад телескоп"), ("submit",), *SOLVE)

    _, _, wrong, _, final = result["states"]
    assert (wrong["title"], wrong["message"], wrong["mascot"]) == ("Конверт", "Неверно", "puzzled")
    assert wrong["widgetTags"][0] == "svg"
    assert (final["title"], final["widgetTags"]) == ("Финал", [])
    # The store keeps this answer like every other one.
    assert result["storage"] == {
        storage_key(page): json.dumps(
            {"answers": [PHRASE]}, separators=(",", ":"), ensure_ascii=False
        )
    }
    assert finished(run_app, page)["states"][0]["title"] == "Финал"


# The invitation on the page.


def test_invitation_shows_every_line(run_app: RunApp, page: Page) -> None:
    start, _, final, *_, restarted = drive(run_app, page, *SOLVE, *RESTART)["states"]

    assert final["cardState"] == "invitation"
    assert (final["finalLabel"], final["title"]) == (LABEL, "Финал")
    assert (final["text"], final["signature"]) == ("Секретный текст", SIGNATURE)
    assert final["stamps"] == ["stamp-heart"]
    assert (final["finale"], final["paws"], final["resultRow"]) == (True, ["paw filled"], False)
    assert final["focused"] == "stage-title"
    for state in (start, restarted):
        assert (state["finalLabel"], state["signature"], state["stamps"]) == (None, None, [])
        assert (state["cardState"], state["printHelp"]) == ("", None)
        assert "Сохранить PDF" not in state["buttons"]


def test_lines_of_the_invitation_are_in_reading_order(page: Page) -> None:
    order = [element.attrs.get("id") for element in page.elements]
    names = ["quest-title", "card", "final-label", "stage-title", "stage-text", "signature"]
    names += ["finale", "stamps", "print-button", "print-help", "restart"]

    assert sorted(names, key=order.index) == names


@pytest.mark.parametrize(
    ("final", "label", "signature"),
    [
        (BARE, None, None),
        (replace(BARE, label=LABEL), LABEL, None),
        (replace(BARE, signature=SIGNATURE), None, SIGNATURE),
    ],
)
def test_absent_line_leaves_no_row(
    run_app: RunApp, final: FinalMessage, label: str | None, signature: str | None
) -> None:
    (state,) = finished(run_app, build(envelope_quest(final)))["states"]

    assert (state["finalLabel"], state["signature"]) == (label, signature)
    assert state["stamps"] == ["stamp-star"]


@pytest.mark.parametrize("stamp", STAMPS)
def test_invitation_shows_the_chosen_stamp(run_app: RunApp, stamp: str) -> None:
    page = build(envelope_quest(replace(FULL, stamp=stamp)))

    assert finished(run_app, page)["states"][0]["stamps"] == [f"stamp-{stamp}"]


@pytest.mark.parametrize(
    "fields",
    [
        {},
        *(
            {"stamp": stamp}
            for stamp in ("moon", "", None, 7, True, {}, {"toString": None}, [], ["star"])
        ),
    ],
    ids=repr,
)
def test_unexpected_stamp_shows_no_drawing(
    run_app: RunApp, monkeypatch: pytest.MonkeyPatch, fields: dict[str, object]
) -> None:
    # The loader rejects these values, so replace the content just before the encryption.
    content = {"kind": "final", "title": "Финал", "text": "Секретный текст"} | fields
    monkeypatch.setattr("casefile.crypto.content_to_json", lambda _: content)
    page = build(envelope_quest())

    played = drive(run_app, page, *SOLVE)["states"][-1]
    (restored,) = finished(run_app, page)["states"]

    for state in (played, restored):
        assert (state["title"], state["text"]) == ("Финал", "Секретный текст")
        assert (state["cardState"], state["finale"], state["stamps"]) == ("invitation", True, [])
        # An exception during a check shows a message or leaves the page busy.
        assert (state["message"], state["busy"]) == ("", [False, False])
        assert "Сохранить PDF" in state["buttons"]


def test_page_holds_every_stamp_and_shows_none(page: Page) -> None:
    stamps = page.find("div", id="stamps")
    boxes = [e for e in page.elements if e.parent == page.elements.index(stamps)]

    assert [box.attrs["id"] for box in boxes] == [f"stamp-{name}" for name in STAMPS]
    assert all("hidden" in box.attrs for box in boxes)

    def pictures(box: Element) -> list[str | None]:
        drawing = page.elements.index(box) + 1
        return [e.attrs["href"] for e in page.elements if e.parent == drawing]

    for box, name in zip(boxes, STAMPS, strict=True):
        assert pictures(box) == ["#stamp-paper", f"#picture-{name}"]


def test_markup_in_the_invitation_stays_text(run_app: RunApp) -> None:
    page = build(envelope_quest(FinalMessage(MARKUP, MARKUP, MARKUP, MARKUP)))

    (state,) = finished(run_app, page)["states"]

    lines = [state[name] for name in ("finalLabel", "title", "text", "signature")]
    assert lines == [MARKUP] * 4


# The print button.


def test_print_button_calls_print_once_per_press(run_app: RunApp, page: Page) -> None:
    result = finished(run_app, page, PRINT, PRINT)

    start, *after = result["states"]
    assert "Сохранить PDF" in start["buttons"]
    assert (start["printHelp"], start["printHelpState"]) == (HELP, "")
    assert len(result["prints"]) == 2
    # The invitation is on the page during the call, and the call changes nothing.
    assert result["prints"][0]["finalLabel"] == LABEL
    assert after == [start | {"focused": "print-button"}] * 2


def test_nothing_prints_without_a_press(run_app: RunApp, page: Page) -> None:
    assert drive(run_app, page, *SOLVE)["prints"] == []


@pytest.mark.parametrize("mode", ["missing", "broken"])
def test_failed_print_shows_the_help_line_as_the_result(
    run_app: RunApp, page: Page, mode: str
) -> None:
    result = finished(run_app, page, PRINT, PRINT, *RESTART, *SOLVE, print=mode)

    start, failed, again, *_, second = result["states"]
    assert failed == start | {"focused": "print-button", "printHelpState": "failed"}
    assert again == failed
    assert len(result["prints"]) == (2 if mode == "broken" else 0)
    # The page works on, and the next game starts without the failure.
    assert (second["title"], second["printHelpState"]) == ("Финал", "")


def test_successful_print_clears_the_failure(run_app: RunApp, page: Page) -> None:
    result = finished(run_app, page, PRINT, PRINT, print="flaky")

    _, failed, printed = result["states"]
    assert len(result["prints"]) == 2
    assert failed["printHelpState"] == "failed"
    assert printed == failed | {"printHelpState": ""}


def test_failure_is_announced_and_visible(page: Page, style: str) -> None:
    assert page.find("p", id="print-help").attrs["role"] == "status"
    assert re.search(r"^#print-help\.failed {[^}]*font-weight: 600;", style, re.MULTILINE)
    # Another text node: a live region ignores a change of the class.
    assert "printHelp.textContent = printHelp.textContent;" in page.script


# The style of the invitation.


def luminance(color: str) -> float:
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: str, second: str) -> float:
    dark, light = sorted((luminance(first), luminance(second)))
    return (light + 0.05) / (dark + 0.05)


def test_text_of_the_invitation_has_enough_contrast(style: str) -> None:
    colors = dict(re.findall(r"--([\w-]+): (#\w{6});", style))

    for name in ("old-gold", "muted", "ink"):
        assert contrast(colors[name], colors["paper"]) >= 4.5
    assert contrast(colors["ink"], colors["gold"]) >= 4.5
    # The help line lies on the sky, which is lightest at its lower end.
    for color in ("#eef3ff", colors["gold"]):
        assert contrast(color, "#1c3564") >= 4.5


def test_text_of_the_invitation_has_the_face_of_the_title(style: str, print_style: str) -> None:
    serif = 'Georgia, "Times New Roman", serif;'
    assert re.search(rf"^h1,\nh2 {{\s*font-family: {serif}", style, re.MULTILINE)
    assert re.search(
        rf"^\.invitation #stage-text {{\s*font: 1\.25rem/1\.5 {serif}\s*}}", style, re.MULTILINE
    )
    # The puzzles keep the system face, and paper changes the size only.
    (puzzle,) = re.findall(r"^#stage-text {(.*?)}", style, re.MULTILINE | re.DOTALL)
    assert "font" not in puzzle
    assert "font-family" not in print_style
    assert re.search(r"^#signature {[^}]*font: italic ", style, re.MULTILINE)


def test_paper_shows_only_the_card(page: Page, print_style: str) -> None:
    hidden = re.search(r"([^{}]*){\s*display: none;\s*}", print_style)
    assert hidden
    selectors = {selector.strip() for selector in hidden[1].split(",")}
    assert selectors == {
        ".snow", ".garland", ".masthead", ".progress", "#scene", "#keep", "#restart",
    }  # fmt: skip

    def is_hidden(element: Element) -> bool:
        names = {f".{name}" for name in (element.attrs.get("class") or "").split()}
        if selectors & (names | {f"#{element.attrs.get('id')}"}):
            return True
        return element.parent is not None and is_hidden(page.elements[element.parent])

    shown = {e.attrs["id"] for e in page.elements if "id" in e.attrs and not is_hidden(e)}
    invitation = {"card", "final-label", "stage-title", "stage-text", "signature", "finale"}
    assert invitation | {"stamps"} <= shown
    unwanted = {"quest-title", "mascot", "step", "paws", "print-button", "print-help"}
    assert not shown & (unwanted | {"restart", "restart-button", "restart-confirm"})


def test_paper_is_one_light_a4_page_in_colour(style: str, print_style: str) -> None:
    # A page margin would hold the address of the page.
    assert re.search(r"^@page {\s*size: A4 portrait;\s*margin: 0;\s*}", style, re.MULTILINE)
    assert re.search(r"^  body,\n  html {\s*background: #fff;", print_style, re.MULTILINE)
    # Without this a browser drops the background of the card.
    assert re.search(r"\bhtml {[^}]*\n\s+print-color-adjust: exact;", print_style)
    assert "break-inside: avoid;" in print_style
    # The text size of the phone must not push the card to a second page.
    assert re.search(r"\bhtml {\s*font-size: \d+pt;", print_style)
    assert "!important" not in print_style


def test_printed_card_is_in_the_middle_of_the_page(print_style: str) -> None:
    (card,) = re.findall(r"^  #card\.invitation {(.*?)}", print_style, re.MULTILINE | re.DOTALL)
    padding = re.search(r"\bmain {[^}]*padding: (\d+)mm (\d+)mm 0;", print_style)
    ratio = re.search(r"aspect-ratio: 1 / ([\d.]+);", card)
    assert padding
    assert ratio
    # Only then the proportion includes the padding and the border.
    assert "box-sizing: border-box;" in card

    def space_below(width: float, height: float) -> float:
        return height - int(padding[1]) - (width - 2 * int(padding[2])) * float(ratio[1])

    assert space_below(210, 297) == pytest.approx(int(padding[1]), abs=2)
    # A browser that ignores the page size lays the card out on a Letter page.
    assert space_below(215.9, 279.4) > 0


def test_long_text_continues_in_a_whole_frame_with_the_drawings(print_style: str) -> None:
    clone = r"-webkit-box-decoration-break: clone;\s*box-decoration-break: clone;"
    for selector in ("main", r"#card\.invitation"):
        assert re.search(rf"^  {selector} {{[^}}]*{clone}", print_style, re.MULTILINE)
    assert re.search(
        r"^  \.invitation #stage-text {[^}]*orphans: 3;\s*widows: 3;", print_style, re.MULTILINE
    )
    assert re.search(
        r"^  #signature,\n  #finale {\s*break-before: avoid;\s*break-inside: avoid;",
        print_style,
        re.MULTILINE,
    )


# Long quest names.


@pytest.mark.parametrize(
    ("title", "state"),
    [("Дело о новогоднем ключе", ""), ("я" * 36, ""), ("я" * 37, "long"), ("😀" * 36, "")],
)
def test_only_a_long_quest_name_gets_the_whole_row(run_app: RunApp, title: str, state: str) -> None:
    states = drive(run_app, build(envelope_quest(title=title)), *SOLVE)["states"]

    assert {s["questTitleState"] for s in states} == {state}


def test_long_quest_name_does_not_fit_beside_the_mascot_on_a_phone(style: str) -> None:
    long = re.search(r"^h1\.long {\s*flex-basis: (\d+)rem;\s*font-size: ([\d.]+)rem;", style, re.M)
    mascot = re.search(r"^#mascot {[^}]*width: ([\d.]+)rem;\s*margin: 0 ([\d.]+)rem", style, re.M)
    assert long
    assert mascot

    # `main` has a padding of 0.75rem on both sides.
    width = 375 / 16 - 1.5
    assert float(long[1]) + float(mascot[1]) + float(mascot[2]) > width
