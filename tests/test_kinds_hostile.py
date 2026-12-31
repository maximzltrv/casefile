# ruff: noqa: RUF001 - Cyrillic test data
"""Puzzle kinds from the TOML definition to the final message, and hostile input."""

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from casefile.crypto import normalize_answer
from casefile.kinds import NOTES
from casefile.loader import QuestError, load_quest, parse_quest
from casefile.model import LockWidget, OrderWidget, Puzzle, Quest, Scene
from casefile.site import render_page
from support import EXAMPLE, FAST_ITERATIONS, Page, parse_page, storage_key

RunApp = Callable[..., Any]
Action = tuple[str, ...]

RUN_CLI = "import sys; from casefile.cli import main; sys.exit(main())"
SUBMIT = ("submit",)
SECRET = "тайна"
FINAL = {"title": "Финал", "text": "Конец"}
WRONG_TEXT = [("type", "мимо")]


def definition(*puzzles: dict[str, Any]) -> dict[str, Any]:
    tables = [{"title": f"Загадка {n}", "text": "т"} | p for n, p in enumerate(puzzles, start=1)]
    return {"title": "Квест", "puzzle": tables, "final": FINAL}


def build(quest: Quest) -> Page:
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


def drive(run_app: RunApp, page: Page, *actions: Action, **options: object) -> dict[str, Any]:
    result: dict[str, Any] = run_app("drive", **page.as_request(), actions=actions, **options)
    return result


def solution(puzzle: Puzzle) -> list[Action]:
    """Return the actions of a player who knows the answer, from a fresh widget."""
    widget = puzzle.widget
    if isinstance(widget, LockWidget):
        names = [normalize_answer(symbol.name) for symbol in widget.symbols]
        turns = [names.index(name) for name in normalize_answer(puzzle.answer).split()]
        return [
            ("click", f"Диск {dial}: следующий символ")
            for dial, count in enumerate(turns, start=1)
            for _ in range(count)
        ]
    if isinstance(widget, OrderWidget):
        shown = list(widget.items)
        actions: list[Action] = []
        for place, number in enumerate(puzzle.answer.split()):
            item = widget.items[int(number) - 1]
            index = shown.index(item)
            actions += [("click", f"Выше: {item}")] * (index - place)
            shown.insert(place, shown.pop(index))
        return actions
    if puzzle.widget is not None and puzzle.widget.kind == "melody":
        return [("click", f"Колокольчик {NOTES.index(note) + 1}") for note in puzzle.answer.split()]
    return [("type", puzzle.answer)]


# The answer of the build and the answer of the widget.


def test_every_bell_enters_its_note(run_app: RunApp) -> None:
    quest = parse_quest(definition({"kind": "melody", "melody": {"notes": [*NOTES, *NOTES[::-1]]}}))

    result = drive(run_app, build(quest), *solution(quest.puzzles[0]), SUBMIT)

    assert result["states"][-1]["title"] == "Финал"


def test_lock_at_its_limits(run_app: RunApp) -> None:
    names = ["Ёж", "Щука", "ОКУНЬ", "Fox", "owl", "Йод", "ъ", "Я"]
    symbols = [{"glyph": str(number), "name": name} for number, name in enumerate(names)]
    lock = {"symbols": symbols, "combination": ["Я", "Ёж", "Fox", "ъ", "ОКУНЬ", "Йод"]}
    quest = parse_quest(definition({"kind": "lock", "lock": lock}))

    result = drive(run_app, build(quest), *solution(quest.puzzles[0]), SUBMIT)

    assert result["states"][-1]["title"] == "Финал"


@pytest.mark.parametrize("size", [3, 8])
def test_order_at_its_limits(run_app: RunApp, size: int) -> None:
    items = [f"Пункт {letter}" for letter in "абвгдежз"[:size]]
    quest = parse_quest(
        definition(*({"kind": "order", "order": {"items": items}} for _ in range(4)))
    )
    steps = [action for puzzle in quest.puzzles for action in (SUBMIT, *solution(puzzle), SUBMIT)]

    result = drive(run_app, build(quest), *steps)

    # The untouched list is always wrong, the sorted one always right.
    assert [state["message"] for state in result["states"]].count("Неверно") >= 4
    assert len(result["successes"]) == 4
    assert result["states"][-1]["title"] == "Финал"


# The example, step by step.


def test_example_survives_a_wrong_answer_and_a_reload_at_every_step(run_app: RunApp) -> None:
    quest = load_quest(EXAMPLE)
    page = build(quest)
    key = storage_key(page)
    wrong = {"melody": [("click", "Колокольчик 8")] * 5, "lock": [], "order": []}
    # The story screen of the trip comes before the final message.
    assert quest.final.trip
    titles = [puzzle.title for puzzle in quest.puzzles[1:]] + [quest.final.trip.intro_title]

    def through(*scenes: Scene) -> list[tuple[str, str]]:
        """Return the taps on "Дальше" that finish the scenes."""
        return [("click", "Дальше")] * sum(len(scene.lines) for scene in scenes)

    stored = drive(run_app, page, *through(*quest.puzzles[0].before))["storage"]
    stages = [(*one.after, *other.before) for one, other in pairwise(quest.puzzles)]
    stages.append(quest.puzzles[-1].after)

    for puzzle, following, scenes in zip(quest.puzzles, titles, stages, strict=True):
        kind = puzzle.widget.kind if puzzle.widget else "text"
        failed = drive(run_app, page, *wrong.get(kind, WRONG_TEXT), SUBMIT, storage=stored)
        assert failed["states"][0]["title"] == puzzle.title
        assert failed["states"][-1]["title"] == puzzle.title
        assert failed["states"][-1]["message"] == "Неверно"
        assert failed["storage"] == stored

        actions = (*solution(puzzle), SUBMIT, *through(*scenes))
        solved = drive(run_app, page, *actions, storage=stored)
        assert solved["states"][-1]["title"] == following
        stored = solved["storage"]

    assert json.loads(stored[key])["answers"] == [normalize_answer(p.answer) for p in quest.puzzles]


def test_melody_accepts_a_second_try_after_a_wrong_one(run_app: RunApp) -> None:
    quest = parse_quest(definition({"kind": "melody", "melody": {"notes": ["ми", "соль", "фа"]}}))
    wrong = [("click", "Колокольчик 1")] * 3

    result = drive(
        run_app,
        build(quest),
        *wrong,
        SUBMIT,
        ("click", "Сбросить"),
        *solution(quest.puzzles[0]),
        SUBMIT,
    )

    assert result["states"][4]["message"] == "Неверно"
    assert result["states"][-1]["title"] == "Финал"


# Hostile content and hostile stores.


def test_script_end_and_line_separators_in_parameters(run_app: RunApp) -> None:
    text = "</script><!--\u2028$payload"
    logic = {"rows": [text, "б"], "columns": [text, "в"], "clues": [text]}
    quest = parse_quest(
        definition({"kind": "logic", "logic": logic, "hint": text, "answer": "а" * 5000})
    )

    result = drive(
        run_app, build(quest), ("click", "Подсказка"), ("type", " " + "А" * 5000), SUBMIT
    )

    assert result["states"][0]["widget"].count(text) == 3
    assert result["states"][1]["hint"] == text
    assert result["states"][-1]["title"] == "Финал"


@pytest.mark.parametrize(
    "content",
    [
        "[" * 200_000,
        '{"__proto__":{"answers":["ответ"]}}',
        json.dumps({"answers": ["а"] * 100_000}),
        json.dumps({"answers": ["а" * 1_000_000]}),
        '{"answers":["ответ\\nответ"]}',
        '{"answers":[["ответ"]]}',
        '\ufeff{"answers":["ответ"]}',
    ],
    ids=["deep", "proto", "many", "long", "newline", "nested", "bom"],
)
def test_hostile_store_starts_clean(run_app: RunApp, content: str) -> None:
    page = build(parse_quest(definition({"answer": "ответ"}, {"answer": "второй"})))

    result = drive(run_app, page, ("type", "ответ"), SUBMIT, storage={storage_key(page): content})

    assert result["states"][0]["title"] == "Загадка 1"
    assert result["states"][-1]["title"] == "Загадка 2"
    assert len(result["decrypting"]) <= 2


def test_cli_error_for_a_kind_with_ascii_streams(tmp_path: Path) -> None:
    source = tmp_path / "quest.toml"
    source.write_text(
        EXAMPLE.read_text(encoding="utf-8").replace('notes = ["ми"', f'notes = ["{SECRET}"'),
        encoding="utf-8",
    )
    out = tmp_path / "site"

    result = subprocess.run(
        [sys.executable, "-c", RUN_CLI, "build", str(source), "--out", str(out)],
        capture_output=True,
        env=os.environ | {"PYTHONIOENCODING": "ascii"},
        timeout=60,
    )

    error = result.stderr.decode("ascii")
    assert result.returncode == 1
    assert error.count("\n") == 1
    assert "puzzle 4, melody: 'notes' must be" in error
    assert SECRET not in error
    assert SECRET.encode("unicode_escape").decode() not in error
    assert not out.exists()


# The place of the saved progress.

OLD = '{"answers":["ответ"]}'


def progress_key(path: str, build_name: str = "0" * 64) -> str:
    return f"casefile:progress:{path}:{build_name}"


@pytest.mark.parametrize(
    ("path", "neighbors"),
    [
        ("/", ["/x/", "/index.html.bak/", "/:/"]),
        ("/x", ["/x/", "/x:y", "/x:y/", "/x::"]),
        ("/x:y/", ["/x", "/x:y", "/x:y/:"]),
        ("/index.html.bak/", ["/", "/index.html"]),
        ("/%D1%91%3A/", ["/ё:/", "/%D1%91%3A"]),
    ],
)
def test_removal_stays_within_the_path(run_app: RunApp, path: str, neighbors: list[str]) -> None:
    page = build(parse_quest(definition({"answer": "ответ"}, {"answer": "второй"})))
    current = {storage_key(page, path): OLD}
    others = {progress_key(neighbor): OLD for neighbor in neighbors}
    restart = (("click", "Начать заново"), ("click", "Да, стереть"))

    result = drive(run_app, page, storage=current | others | {progress_key(path): OLD}, path=path)
    assert result["states"][0]["title"] == "Загадка 2"
    assert result["storage"] == current | others

    result = drive(run_app, page, *restart, storage=current | others, path=path)
    assert result["storage"] == others


@pytest.mark.parametrize(
    "broken",
    [["getItem"], ["setItem"], ["length", "key", "getItem", "setItem", "removeItem"]],
    ids=["getItem", "setItem", "all"],
)
def test_quest_continues_from_memory_if_the_store_throws(
    run_app: RunApp, broken: list[str]
) -> None:
    page = build(parse_quest(definition({"answer": "ответ"}, {"answer": "второй"})))
    solve = [("type", "ответ"), SUBMIT]
    restart = [("click", "Начать заново"), ("click", "Да, стереть")]

    result = drive(run_app, page, *solve, *restart, *solve, brokenStorage=broken)

    titles = [state["title"] for state in result["states"]]
    assert titles[2::2] == ["Загадка 2", "Загадка 1", "Загадка 2"]


# Limits of the lock and the look that only the style sheet gives.


@pytest.mark.parametrize("dials", [3, 4, 5, 6])
def test_only_the_first_symbol_makes_an_open_lock(dials: int) -> None:
    symbols = [{"glyph": str(number), "name": name} for number, name in enumerate(["а", "б", "в"])]

    def parse(name: str) -> Quest:
        lock = {"symbols": symbols, "combination": [name] * dials}
        return parse_quest(definition({"kind": "lock", "lock": lock}))

    with pytest.raises(QuestError, match="must not hold only the first symbol"):
        parse("а")
    assert parse("б").puzzles[0].answer.split() == ["б"] * dials


def test_style_keeps_labels_whole_row_names_in_view_and_restart_buttons_apart() -> None:
    style = build(parse_quest(definition({"answer": "ответ"}))).find("style").text
    rules = dict(re.findall(r"^([^\s@/][^{}]*) {([^}]*)}", style, re.MULTILINE))

    # The body breaks long words anywhere; a glyph and a bell must not inherit that.
    assert "overflow-wrap: anywhere;" in rules["body"]
    assert "overflow-wrap: normal;" in rules[".glyph"]
    assert "overflow-wrap: normal;" in rules[".bell"]
    # Without its own background a sticky name mixes with the cells below it.
    assert "position: sticky;" in rules["tr > :first-child"]
    assert "background: var(--paper);" in rules["tr > :first-child"]
    assert "background: var(--red);" in rules["#restart #restart-yes"]
    assert "background: var(--night);" in rules["#restart button"]
