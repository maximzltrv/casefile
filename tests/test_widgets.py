# ruff: noqa: RUF001 - Cyrillic test data
"""The widgets, the hint and the saved progress on the generated page."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from casefile.kinds import shift_letters
from casefile.model import (
    CipherWidget,
    FinalMessage,
    LockSymbol,
    LockWidget,
    LogicWidget,
    MelodyWidget,
    OrderWidget,
    Puzzle,
    Quest,
    Widget,
)
from casefile.site import render_page
from support import FAST_ITERATIONS, Page, parse_page, storage_key

RunApp = Callable[..., Any]
Action = tuple[str, ...]
State = dict[str, Any]

SUBMIT = ("submit",)
PRESS_SUBMIT = ("click", "Проверить")
MARKUP = '<img src=x onerror="x">'
HTTPS_MESSAGE = "Не удалось проверить ответ. Откройте страницу по HTTPS в современном браузере."

CIPHER = CipherWidget(shift_letters("Ищи под ёлкой!", 5))
LOGIC = LogicWidget(("Лиса", "Заяц"), ("Шарф", "Мёд", "Чай"), ("Улика 1", "Улика 2"))
LOCK = LockWidget(
    (LockSymbol("❄️", "Снег"), LockSymbol("⭐", "звезда"), LockSymbol("🎄", "Ёлка")), 3
)
MELODY = MelodyWidget(tuple("12345678"), 3)
ORDER = OrderWidget(("Бусы", "Ветка", "Ангел"))

# The answers and the actions that enter them from a fresh widget.
SOLUTIONS: dict[str, tuple[Widget | None, str, list[Action]]] = {
    "text": (None, "полная луна", [("type", "Полная луна!")]),
    "cipher": (CIPHER, "под елкой", [("slide", "5"), ("type", "под ёлкой")]),
    "logic": (LOGIC, "заяц", [("click", "Заяц, Мёд: пусто"), ("type", "заяц")]),
    "lock": (
        LOCK,
        "Ёлка Снег звезда",
        [
            ("click", "Диск 1: предыдущий символ"),
            ("click", "Диск 3: следующий символ"),
        ],
    ),
    "melody": (MELODY, "ре до2 ре", [("click", f"Колокольчик {bell}") for bell in "282"]),
    "order": (ORDER, "3 1 2", [("click", "Выше: Ангел"), ("click", "Выше: Ангел")]),
}


def quest_of(*kinds: str, hint: str | None = None) -> Quest:
    puzzles = []
    for kind in kinds:
        widget, answer, _ = SOLUTIONS[kind]
        puzzles.append(Puzzle(f"Загадка {kind}", f"Текст {kind}", answer, hint, widget))
    return Quest("Квест", tuple(puzzles), FinalMessage("Финал", "Конец"))


def build(quest: Quest) -> Page:
    return parse_page(render_page(quest, iterations=FAST_ITERATIONS))


@dataclass
class Session:
    """What one visit to the page leaves behind."""

    loading: State
    decrypting: list[State]
    states: list[State]
    successes: list[State]
    storage: dict[str, str]
    audio: dict[str, Any]
    prints: list[State]


@pytest.fixture(scope="session")
def drive(run_app: RunApp) -> Callable[..., Session]:
    """Load the page and perform the actions."""

    def run(page: Page, *actions: Action, **options: object) -> Session:
        return Session(**run_app("drive", **page.as_request(), actions=actions, **options))

    return run


Drive = Callable[..., Session]


def stored(*answers: str) -> str:
    return json.dumps({"answers": answers}, ensure_ascii=False, separators=(",", ":"))


# Every kind from a fresh state to the correct answer.


@pytest.mark.parametrize("kind", SOLUTIONS)
def test_solve_first_puzzle(drive: Drive, kind: str) -> None:
    _, _, actions = SOLUTIONS[kind]

    session = drive(build(quest_of(kind)), *actions, SUBMIT)

    assert session.states[0]["fieldVisible"] == (kind in {"text", "cipher", "logic"})
    assert session.states[-1]["title"] == "Финал"
    assert session.states[-1]["widget"] == []
    assert not session.states[-1]["fieldVisible"]


def test_solve_a_quest_with_every_kind(drive: Drive) -> None:
    actions = [action for _, _, steps in SOLUTIONS.values() for action in (*steps, SUBMIT)]

    session = drive(build(quest_of(*SOLUTIONS)), *actions)

    titles = list(dict.fromkeys(state["title"] for state in session.states))
    assert titles == [*(f"Загадка {kind}" for kind in SOLUTIONS), "Финал"]
    steps = list(dict.fromkeys(state["step"] for state in session.states))
    assert steps == [*(f"Загадка {number} из 6" for number in range(1, 7)), ""]
    # A field shows up only for the kinds that need it, and it starts empty.
    for state in session.states:
        assert state["fieldVisible"] == (state["title"].split()[-1] in {"text", "cipher", "logic"})
    changes = zip(session.states, session.states[1:], strict=False)
    assert {new["input"] for old, new in changes if new["title"] != old["title"]} == {""}


def test_wrong_widget_answer_keeps_the_widget(drive: Drive) -> None:
    *actions, last = SOLUTIONS["order"][2]

    session = drive(build(quest_of("order")), *actions, SUBMIT, last, SUBMIT)

    before, wrong = session.states[1], session.states[2]
    assert wrong["message"] == "Неверно"
    assert wrong["messageState"] == "wrong"
    assert wrong["widget"] == before["widget"]
    assert wrong["busy"] == [False, False]
    assert session.states[-1]["title"] == "Финал"


def test_success_state(drive: Drive) -> None:
    session = drive(build(quest_of("text", "lock")), ("type", "полная луна"), SUBMIT)

    (success,) = session.successes
    assert (success["message"], success["messageState"]) == ("Верно!", "right")
    assert success["cardState"] == "solved"
    assert success["title"] == "Загадка text"
    assert success["busy"] == [True, True]
    after = session.states[-1]
    assert (after["message"], after["messageState"], after["cardState"]) == ("", "", "")
    assert after["focused"] == "stage-title"
    assert after["title"] == "Загадка lock"


@pytest.mark.parametrize("name", ["submit", "answer"])
def test_wrong_text_answer_returns_the_focus(drive: Drive, name: str) -> None:
    submit = {"submit": PRESS_SUBMIT, "answer": SUBMIT}[name]

    session = drive(build(quest_of("text")), ("focus", name), ("type", "мимо"), submit)

    (checking,) = session.decrypting
    # Only a disabled control loses the focus; the read-only field keeps it.
    assert checking["focused"] == (None if name == "submit" else name)
    assert session.states[-1]["message"] == "Неверно"
    assert session.states[-1]["focused"] == name


@pytest.mark.parametrize("kind", ["lock", "melody", "order"])
def test_wrong_widget_answer_returns_the_focus(drive: Drive, kind: str) -> None:
    wrong = {"melody": [("click", "Колокольчик 1")] * 3}.get(kind, [])

    session = drive(build(quest_of(kind)), *wrong, PRESS_SUBMIT)

    assert session.decrypting[0]["focused"] is None
    assert session.states[-1]["message"] == "Неверно"
    assert session.states[-1]["focused"] == "submit"


def test_incomplete_melody_keeps_the_focus(drive: Drive) -> None:
    session = drive(build(quest_of("melody")), PRESS_SUBMIT)

    assert session.states[-1]["message"] == "Сначала сыграйте все ноты"
    assert session.states[-1]["focused"] == "submit"


def test_failed_check_returns_the_focus(drive: Drive) -> None:
    session = drive(build(quest_of("text")), ("type", "мимо"), PRESS_SUBMIT, brokenDecrypt=True)

    assert session.states[-1]["message"] == HTTPS_MESSAGE
    assert session.states[-1]["focused"] == "submit"


def test_focus_that_moves_during_a_check_stays(drive: Drive) -> None:
    session = drive(
        build(quest_of("text", hint="Совет")),
        ("type", "мимо"),
        PRESS_SUBMIT,
        clickWhileChecking="Подсказка",
    )

    assert session.states[-1]["message"] == "Неверно"
    assert session.states[-1]["focused"] == "hint-button"


# The widgets one by one.


def test_cipher_decodes_live(drive: Drive) -> None:
    lower, higher = ("click", "Уменьшить сдвиг"), ("click", "Увеличить сдвиг")

    session = drive(
        build(quest_of("cipher")), lower, higher, higher, ("slide", "5"), ("slide", "32")
    )

    def view(shift: int) -> list[str]:
        decoded = shift_letters(CIPHER.ciphertext, -shift)
        return ["Шифр", CIPHER.ciphertext, "−", "+", f"Сдвиг: {shift}", "Расшифровка", decoded]

    # The control wraps around at both ends.
    assert [sorted(state["widget"]) for state in session.states] == [
        sorted(view(shift)) for shift in (0, 32, 0, 1, 5, 32)
    ]
    assert "Ищи под ёлкой!" in session.states[4]["widget"]


def test_browser_decodes_what_the_build_encoded(run_app: RunApp, page: Page) -> None:
    russian, latin, both = "Съешь же ЁЛКУ, 5 раз!", "Quick brown FOX", "Шифр Zoo 😀"
    cases = [
        *((text, shift, 33) for text in (russian, both) for shift in range(1, 33)),
        *((latin, shift, 26) for shift in range(1, 26)),
        *((russian, shift, 33) for shift in (-1, 34, 1000)),
        *((latin, shift, 26) for shift in (-1, 27, 1000)),
    ]
    cases = [case for case in cases if not (case[0] == both and case[1] == 26)]
    # The control on the page has only the steps from 0 to the alphabet size.
    texts = [(shift_letters(text, shift), -(shift % size)) for text, shift, size in cases]

    results = run_app("shift", script=page.script, texts=texts)

    assert results == [[text, size] for text, _, size in cases]


def test_cipher_control_wraps_around_for_latin_text(drive: Drive) -> None:
    quest = quest_of("cipher")
    puzzle = Puzzle("t", "t", "b", widget=CipherWidget("Abc"))

    session = drive(build(Quest(quest.title, (puzzle,), quest.final)), ("click", "Уменьшить сдвиг"))

    assert "Сдвиг: 25" in session.states[-1]["widget"]


def test_logic_cell_cycles_through_its_marks(drive: Drive) -> None:
    cycle = [("click", f"Лиса, Чай: {mark}") for mark in ("пусто", "нет", "да")]

    session = drive(build(quest_of("logic")), *cycle)

    names = [f"{row}, {column}" for row in LOGIC.rows for column in LOGIC.columns]
    for state, mark in zip(session.states, ("пусто", "нет", "да", "пусто"), strict=True):
        cells = [button for button in state["buttons"] if ", " in button]
        assert cells == [f"{name}: {mark if name == 'Лиса, Чай' else 'пусто'}" for name in names]
    signs = [set(state["widget"]) & {"✕", "✓"} for state in session.states]
    assert signs == [set(), {"✕"}, {"✓"}, set()]
    assert {"Улика 1", "Улика 2", *LOGIC.rows, *LOGIC.columns} <= set(session.states[0]["widget"])


def test_lock_dials_turn_in_both_directions(drive: Drive) -> None:
    down, up = ("click", "Диск 2: следующий символ"), ("click", "Диск 2: предыдущий символ")

    session = drive(build(quest_of("lock")), down, down, down, up)

    names = [
        [text for text in state["widget"] if text in {"Снег", "звезда", "Ёлка"}]
        for state in session.states
    ]
    assert names == [["Снег", name, "Снег"] for name in ("Снег", "звезда", "Ёлка", "Снег", "Ёлка")]
    assert session.states[1]["widget"].count("⭐") == 1


def test_melody_counts_ignores_extra_notes_and_resets(drive: Drive) -> None:
    taps = [("click", f"Колокольчик {bell}") for bell in "2821"]

    session = drive(
        build(quest_of("melody")), SUBMIT, *taps, ("click", "Сбросить"), SUBMIT, *taps, SUBMIT
    )

    counts = [
        next(text for text in state["widget"] if text.startswith("Сыграно"))
        for state in session.states[:-1]
    ]
    expected = [0, 0, 1, 2, 3, 3, 0, 0, 1, 2, 3, 3]
    assert counts == [f"Сыграно нот: {count} из 3" for count in expected]
    for state in (session.states[1], session.states[7]):
        assert state["message"] == "Сначала сыграйте все ноты"
    assert len(session.decrypting) == 1
    assert session.states[-1]["title"] == "Финал"


@pytest.mark.parametrize("audio", ["standard", "prefixed", "refused"])
def test_melody_plays_the_tapped_bells(drive: Drive, audio: str) -> None:
    taps = [("click", f"Колокольчик {bell}") for bell in range(1, 9)]

    session = drive(build(quest_of("melody")), *taps, audio=audio)

    assert session.audio["contexts"] == 1
    # The first of two tones per tap is the note itself.
    scale = [261.63, 293.66, 329.63, 349.23, 392.0, 440.0, 493.88, 523.25]
    assert session.audio["frequencies"][::2] == pytest.approx(scale, abs=0.02)
    assert session.audio["resumed"] == (8 if audio == "refused" else 1)


def test_no_sound_before_the_first_tap(drive: Drive) -> None:
    session = drive(build(quest_of("melody")), ("click", "Сбросить"), audio="standard")

    assert session.audio["contexts"] == 0


@pytest.mark.parametrize("audio", ["missing", "broken", "refused"])
def test_melody_works_without_sound(drive: Drive, audio: str) -> None:
    session = drive(build(quest_of("melody")), *SOLUTIONS["melody"][2], SUBMIT, audio=audio)

    assert session.states[-1]["title"] == "Финал"


def test_order_moves_items_and_keeps_the_focus(drive: Drive) -> None:
    session = drive(
        build(quest_of("order")),
        ("click", "Ниже: Бусы"),
        ("click", "Ниже: Бусы"),
        ("click", "Выше: Бусы"),
        ("click", "Выше: Ангел"),
        ("click", "Выше: Бусы"),
    )

    orders = [[text for text in s["widget"] if text in ORDER.items] for s in session.states]
    assert orders == [
        ["Бусы", "Ветка", "Ангел"],
        ["Ветка", "Бусы", "Ангел"],
        ["Ветка", "Ангел", "Бусы"],
        ["Ветка", "Бусы", "Ангел"],
        ["Ветка", "Ангел", "Бусы"],
        ["Ветка", "Бусы", "Ангел"],
    ]
    # The last place disables the used button, so the other one gets the focus.
    assert [state["focused"] for state in session.states] == [
        None,
        "Ниже: Бусы",
        "Выше: Бусы",
        "Выше: Бусы",
        "Выше: Ангел",
        "Выше: Бусы",
    ]
    assert "Место 3 из 3" in session.states[2]["widget"]
    for state, order in zip(session.states, orders, strict=True):
        disabled = [name for name in state["buttons"] if name.endswith(" (disabled)")]
        assert disabled == [f"Выше: {order[0]} (disabled)", f"Ниже: {order[-1]} (disabled)"]


def test_order_moves_to_the_first_place(drive: Drive) -> None:
    session = drive(build(quest_of("order")), ("click", "Выше: Ветка"))

    assert session.states[-1]["focused"] == "Ниже: Ветка"
    assert "Место 1 из 3" in session.states[-1]["widget"]


@pytest.mark.parametrize(
    "widget",
    [
        CipherWidget(MARKUP),
        LogicWidget((MARKUP, "а"), (MARKUP, "б"), (MARKUP,)),
        LockWidget((LockSymbol(MARKUP, "а"), LockSymbol("б", "б"), LockSymbol("в", "в")), 3),
        MelodyWidget((MARKUP,) * 8, 3),
        OrderWidget((MARKUP, "а", "б")),
    ],
)
def test_markup_in_parameters_stays_text(drive: Drive, widget: Widget) -> None:
    quest = Quest("t", (Puzzle("t", "t", "а", MARKUP, widget),), FinalMessage("t", "t"))

    session = drive(build(quest), ("click", "Подсказка"))

    assert MARKUP in session.states[0]["widget"]
    assert "img" not in session.states[0]["widgetTags"]
    assert session.states[1]["hint"] == MARKUP


# Hint.


def test_hint_opens_closes_and_resets(drive: Drive) -> None:
    toggle = ("click", "Подсказка")
    page = build(quest_of("text", "text", hint="Совет\nв две строки"))

    session = drive(page, toggle, toggle, toggle, ("type", "полная луна"), SUBMIT)

    hints = [state["hint"] for state in session.states]
    opened = "Совет\nв две строки"
    assert hints == [None, opened, None, opened, opened, None]
    assert [state["hintExpanded"] for state in session.states] == [
        "false" if hint is None else "true" for hint in hints
    ]
    assert "Подсказка" in session.states[-1]["buttons"]


def test_no_hint_button_without_a_hint(drive: Drive) -> None:
    with_hint, without_hint = quest_of("text", hint="Совет"), quest_of("text")
    quest = Quest("t", (*with_hint.puzzles, *without_hint.puzzles), with_hint.final)
    solve = (("type", "полная луна"), SUBMIT)

    session = drive(build(quest), *solve, *solve)

    shown = ["Подсказка" in session.states[index]["buttons"] for index in (0, 2, 4)]
    assert shown == [True, False, False]


# Saved progress.


@pytest.fixture(scope="module")
def page() -> Page:
    return build(quest_of("text", "lock", "order"))


SOLVE_TWO = (*SOLUTIONS["text"][2], SUBMIT, *SOLUTIONS["lock"][2], SUBMIT)
TWO_ANSWERS = ("полная луна", "елка снег звезда")


def test_accepted_answers_are_stored(drive: Drive, page: Page) -> None:
    session = drive(page, ("type", "мимо"), SUBMIT, *SOLVE_TWO)

    assert session.storage == {storage_key(page): stored(*TWO_ANSWERS)}


def test_wrong_answers_are_not_stored(drive: Drive, page: Page) -> None:
    assert drive(page, ("type", "мимо"), SUBMIT).storage == {}


@pytest.mark.parametrize(
    ("answers", "title", "step"),
    [
        (TWO_ANSWERS[:1], "Загадка lock", "Загадка 2 из 3"),
        (TWO_ANSWERS, "Загадка order", "Загадка 3 из 3"),
        ((*TWO_ANSWERS, "3 1 2"), "Финал", ""),
    ],
)
def test_progress_is_restored(
    drive: Drive, page: Page, answers: tuple[str, ...], title: str, step: str
) -> None:
    session = drive(page, storage={storage_key(page): stored(*answers)})

    # Nothing of the quest shows while the page checks the answers.
    assert session.loading["busy"] == [True, True]
    (waiting,) = session.decrypting
    assert waiting["message"] == "Восстанавливаем прогресс…"
    assert (waiting["title"], waiting["formHidden"]) == ("", True)
    (state,) = session.states
    assert (state["title"], state["step"], state["message"]) == (title, step, "")
    assert state["busy"] == [False, False]
    assert "Начать заново" in state["buttons"]
    assert state["focused"] is None


def test_restored_quest_continues_and_stores_the_next_answer(drive: Drive, page: Page) -> None:
    key = storage_key(page)

    session = drive(page, *SOLUTIONS["order"][2], SUBMIT, storage={key: stored(*TWO_ANSWERS)})

    assert session.states[-1]["title"] == "Финал"
    assert session.storage == {key: stored(*TWO_ANSWERS, "3 1 2")}


def test_restore_stops_before_the_first_wrong_answer(drive: Drive, page: Page) -> None:
    key = storage_key(page)

    session = drive(
        page,
        *SOLUTIONS["lock"][2],
        SUBMIT,
        storage={key: stored("полная луна", "мимо", "3 1 2")},
    )

    assert session.states[0]["title"] == "Загадка lock"
    assert session.storage == {key: stored(*TWO_ANSWERS)}


@pytest.mark.parametrize(
    "content",
    [
        "",
        "{",
        "null",
        "1",
        "[]",
        "{}",
        '{"answers":null}',
        '{"answers":"полная луна"}',
        '{"answers":{"length":1,"0":"полная луна"}}',
        '{"answers":[]}',
        '{"answers":[1]}',
        '{"answers":[""]}',
        '{"answers":["Полная Луна"]}',
        '{"answers":["полная луна",null]}',
        stored(*TWO_ANSWERS, "3 1 2", "ещё"),
        stored(*TWO_ANSWERS, "3 1 2", "4"),
    ],
)
def test_damaged_store_starts_clean(drive: Drive, page: Page, content: str) -> None:
    key = storage_key(page)

    session = drive(page, *SOLUTIONS["text"][2], SUBMIT, storage={key: content})

    start, after = session.states[0], session.states[-1]
    assert (start["title"], start["message"]) == ("Загадка text", "")
    assert "Начать заново" not in start["buttons"]
    assert after["title"] == "Загадка lock"
    assert session.storage == {key: stored("полная луна")}
    # Only the submission decrypts: the page rejects the store without a key derivation.
    assert len(session.decrypting) == 1


def test_wrong_stored_answers_start_clean(drive: Drive, page: Page) -> None:
    session = drive(page, storage={storage_key(page): stored("мимо", "мимо")})

    assert len(session.decrypting) == 2
    assert session.states[0]["title"] == "Загадка text"
    assert "Начать заново" not in session.states[0]["buttons"]


# Entries that this page must not touch: other pages, among them some below this
# page and one whose path starts with the same characters, and other programs.
OTHER_PATHS = ("/", "/quest", "/quest2/", "/quest/2/", "/quest/:2/")
FOREIGN = {
    f"casefile:progress:{rest}": stored(*TWO_ANSWERS)
    for rest in ("", "old", *(f"{path}:old" for path in OTHER_PATHS))
} | {"other": "value", "/quest/": "value", "x:casefile:progress:/quest/:old": "value"}


def old_builds(count: int = 3) -> dict[str, str]:
    pages = [build(quest_of("text", "lock", "order")) for _ in range(count)]
    return {storage_key(page): stored(*TWO_ANSWERS) for page in pages}


def test_stores_of_older_builds_are_ignored_and_removed(drive: Drive, page: Page) -> None:
    session = drive(page, storage=old_builds() | FOREIGN)

    assert session.states[0]["title"] == "Загадка text"
    assert session.storage == FOREIGN


def test_current_store_survives_the_removal_of_older_builds(drive: Drive, page: Page) -> None:
    current = {storage_key(page): stored(*TWO_ANSWERS)}

    session = drive(page, storage=old_builds(1) | current | old_builds(1) | FOREIGN)

    assert session.states[0]["title"] == "Загадка order"
    assert session.storage == current | FOREIGN


@pytest.mark.parametrize(
    ("path", "saved_as"),
    [
        ("/x/", "/x/"),
        ("/x/index.html", "/x/"),
        ("/index.html", "/"),
        ("/x/myindex.html", "/x/myindex.html"),
        ("/index.html/x", "/index.html/x"),
    ],
)
def test_store_belongs_to_the_path(drive: Drive, page: Page, path: str, saved_as: str) -> None:
    storage = {storage_key(page, "/y/"): stored(*TWO_ANSWERS)}

    session = drive(page, *SOLVE_TWO, storage=storage, path=path)

    assert session.states[0]["title"] == "Загадка text"
    assert session.storage == storage | {storage_key(page, saved_as): stored(*TWO_ANSWERS)}


@pytest.mark.parametrize("broken", ["length", "key", "removeItem"])
def test_failed_removal_does_not_break_the_page(drive: Drive, page: Page, broken: str) -> None:
    storage = {storage_key(page): stored(*TWO_ANSWERS)} | old_builds(1)
    restart = (("click", "Начать заново"), ("click", "Да, стереть"))

    session = drive(page, *restart, *SOLVE_TWO, storage=storage, brokenStorage=[broken])

    assert session.states[0]["title"] == "Загадка order"
    assert session.states[2]["title"] == "Загадка text"
    assert session.states[-1]["title"] == "Загадка order"
    assert session.storage == storage


@pytest.mark.parametrize("broken", ["length", "key"])
def test_restart_clears_the_current_store_without_enumeration(
    drive: Drive, page: Page, broken: str
) -> None:
    storage = {storage_key(page): stored(*TWO_ANSWERS)}
    restart = (("click", "Начать заново"), ("click", "Да, стереть"))

    assert drive(page, *restart, storage=storage, brokenStorage=[broken]).storage == {}


@pytest.mark.parametrize("storage", ["missing", "blocked", "full"])
def test_quest_works_from_memory_without_storage(drive: Drive, page: Page, storage: str) -> None:
    restart = (("click", "Начать заново"), ("click", "Да, стереть"))

    session = drive(page, *SOLVE_TWO, *restart, *SOLVE_TWO, storage=storage)

    assert session.states[len(SOLVE_TWO)]["title"] == "Загадка order"
    assert session.states[len(SOLVE_TWO) + 2]["title"] == "Загадка text"
    assert session.states[-1]["title"] == "Загадка order"
    assert session.storage == {}


@pytest.mark.parametrize("failure", ["withoutCrypto", "brokenDecrypt"])
def test_failed_restore_starts_the_quest(run_app: RunApp, page: Page, failure: str) -> None:
    states = run_app(
        "play",
        **page.as_request(),
        inputs=["полная луна"],
        storage={storage_key(page): stored("полная луна")},
        **{failure: True},
    )

    assert (states[0]["title"], states[0]["busy"]) == ("Загадка text", [False, False])
    assert states[-1]["message"] == HTTPS_MESSAGE


# Start again.


def test_restart_needs_a_confirmation(drive: Drive, page: Page) -> None:
    key = storage_key(page)
    storage = {key: stored(*TWO_ANSWERS), "other": "value"}
    ask, cancel = ("click", "Начать заново"), ("click", "Отмена")

    session = drive(page, ask, cancel, storage=storage)

    start, asked, cancelled = session.states
    assert "Начать заново" not in asked["buttons"]
    assert {"Да, стереть", "Отмена"} <= set(asked["buttons"])
    assert asked["focused"] == "restart-no"
    assert cancelled == start | {"focused": "restart-button"}
    assert session.storage == storage


def test_restart_clears_the_progress(drive: Drive, page: Page) -> None:
    key = storage_key(page)
    storage = {key: stored(*TWO_ANSWERS, "3 1 2"), "other": "value"}

    session = drive(page, ("click", "Начать заново"), ("click", "Да, стереть"), storage=storage)

    assert session.states[0]["title"] == "Финал"
    after = session.states[-1]
    assert (after["title"], after["step"]) == ("Загадка text", "Загадка 1 из 3")
    assert after["focused"] == "stage-title"
    assert after["fieldVisible"]
    assert not {"Начать заново", "Да, стереть", "Отмена"} & set(after["buttons"])
    assert session.storage == {"other": "value"}


def test_restart_removes_older_builds(drive: Drive, page: Page) -> None:
    old = old_builds()

    # Another tab can hold an older build and write its store after this page loaded.
    session = drive(
        page,
        ("store", json.dumps(old)),
        ("click", "Начать заново"),
        ("click", "Да, стереть"),
        storage={storage_key(page): stored(*TWO_ANSWERS)} | FOREIGN,
    )

    assert session.states[0]["title"] == "Загадка order"
    assert session.storage == FOREIGN


def test_restart_is_blocked_during_a_check(drive: Drive, page: Page) -> None:
    session = drive(
        page,
        *SOLUTIONS["lock"][2],
        ("click", "Начать заново"),
        SUBMIT,
        storage={storage_key(page): stored("полная луна")},
    )

    assert "Да, стереть (disabled)" in session.decrypting[-1]["buttons"]
    assert "Да, стереть (disabled)" in session.successes[-1]["buttons"]
    # The next puzzle closes the question.
    assert "Начать заново" in session.states[-1]["buttons"]
