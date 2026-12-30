from casefile.model import EnvelopeWidget, FinalMessage, Trip
from support import QUEST


def test_repr_holds_no_quest_content() -> None:
    titles = [QUEST.title, *(puzzle.title for puzzle in QUEST.puzzles), QUEST.final.title]

    for item in (QUEST, *QUEST.puzzles, QUEST.final):
        assert not any(title in repr(item) for title in titles)


def test_repr_of_the_final_message_holds_no_optional_key() -> None:
    final = FinalMessage("t", "t", label="Метка", signature="Подпись", stamp="heart")

    assert not any(text in repr(final) for text in ("Метка", "Подпись", "heart", "="))
    assert "=" not in repr(EnvelopeWidget())
    trip = Trip(2027, ("Перу", "Япония"), ("Горы", "Пляж"), "Снежинск", ("Лиса",))
    assert not any(text in repr(trip) for text in ("2027", "Перу", "Горы", "Снежинск", "="))
