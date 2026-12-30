"""Shared test data and helpers."""

import hashlib
import json
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from casefile.model import FinalMessage, Puzzle, Quest

EXAMPLE = Path(__file__).parent.parent / "examples" / "quest.toml"
FAST_ITERATIONS = 10
_VOID_TAGS = {"meta", "link", "input"}

QUEST = Quest(
    title="Синтетический квест",
    puzzles=(
        Puzzle("Первая дверь", "Открытый текст </script><b>&\u2028\u2029$style", "Синий  Ключ"),
        Puzzle("Вторая дверь", "Закрытый текст\nв две строки", "Ёлка 42"),
        Puzzle("Третья дверь", "Ещё один <закрытый> текст", "полная луна"),
    ),
    final=FinalMessage("Финал", "Секретное сообщение"),
)
# What a player can type: different case, spacing and spelling than the definition.
TYPED_ANSWERS = ("синий ключ", "ЕЛКА 42", " Полная, Луна ")
LOCKED_CONTENTS = [
    {"kind": "puzzle", "title": "Вторая дверь", "text": "Закрытый текст\nв две строки"},
    {"kind": "puzzle", "title": "Третья дверь", "text": "Ещё один <закрытый> текст"},
    {"kind": "final", "title": "Финал", "text": "Секретное сообщение", "stamp": "star"},
]


@dataclass
class Element:
    """One HTML element with its attributes and the text outside its children."""

    tag: str
    attrs: dict[str, str | None]
    text: str = ""
    parent: int | None = None


@dataclass
class Page:
    """The parts of a generated page that tests look at."""

    elements: list[Element] = field(default_factory=list)

    def find(self, tag: str, **attrs: str) -> Element:
        """Return the only element with this tag and these attributes."""
        (found,) = (
            element
            for element in self.elements
            if element.tag == tag and attrs.items() <= element.attrs.items()
        )
        return found

    @property
    def script(self) -> str:
        """The source of the one executable script."""
        (found,) = (e for e in self.elements if e.tag == "script" and "type" not in e.attrs)
        return found.text

    @property
    def payload(self) -> dict[str, Any]:
        """The embedded JSON payload."""
        payload: dict[str, Any] = json.loads(
            self.find("script", type="application/json", id="payload").text
        )
        return payload

    def as_request(self) -> dict[str, Any]:
        """Return the page in the form that ``app_harness.js`` loads."""
        return {
            "script": self.script,
            "elements": [
                [element.tag, element.attrs, element.text, element.parent]
                for element in self.elements
            ],
        }


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.page = Page()
        self._open: list[int] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        parent = self._open[-1] if self._open else None
        self.page.elements.append(Element(tag, dict(attrs), parent=parent))
        if tag not in _VOID_TAGS:
            self._open.append(len(self.page.elements) - 1)

    def handle_endtag(self, tag: str) -> None:
        assert self.page.elements[self._open.pop()].tag == tag

    def handle_data(self, data: str) -> None:
        # The indentation between the elements is not content.
        if self._open and data.strip():
            self.page.elements[self._open[-1]].text += data


def parse_page(html: str) -> Page:
    """Parse a generated page."""
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    return parser.page


def storage_key(page: Page, path: str = "/quest/") -> str:
    """Return the ``localStorage`` key of a page that a host serves at the path."""
    payload = page.find("script", id="payload").text
    return f"casefile:progress:{path}:{hashlib.sha256(payload.encode()).hexdigest()}"
