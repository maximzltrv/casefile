from support import QUEST


def test_repr_holds_no_quest_content() -> None:
    titles = [QUEST.title, *(puzzle.title for puzzle in QUEST.puzzles), QUEST.final.title]

    for item in (QUEST, *QUEST.puzzles, QUEST.final):
        assert not any(title in repr(item) for title in titles)
