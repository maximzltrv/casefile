"""Quest definition as immutable data.

The classes keep the default object ``repr``: a generated one would put quest
text and answers into logs, assertion output and debugger dumps.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, repr=False)
class Puzzle:
    """One puzzle and the answer that solves it."""

    title: str
    text: str
    answer: str


@dataclass(frozen=True, slots=True, repr=False)
class FinalMessage:
    """The message that the player reaches after the last puzzle."""

    title: str
    text: str


@dataclass(frozen=True, slots=True, repr=False)
class Quest:
    """A complete quest: at least one puzzle, then the final message."""

    title: str
    puzzles: tuple[Puzzle, ...]
    final: FinalMessage
