"""Quest definition as immutable data.

The classes keep the default object ``repr``: a generated one would put quest
text and answers into logs, assertion output and debugger dumps.

A widget holds only what the player may see. Secret parameters (a cipher key, a
combination) never enter the model; only ``Puzzle.answer`` is secret.
"""

from dataclasses import dataclass
from typing import ClassVar

# ``templates/index.html`` holds one drawing for each name.
STAMPS = ("star", "heart", "plane")
# The template also holds one drawing for each place and each hero of a scene.
PLACES = ("outside", "lobby", "office", "hall")
HEROES = ("detective", "guest", "dog")


@dataclass(frozen=True, slots=True, repr=False)
class CipherWidget:
    """An encrypted message and its tool: a shift control or a field for the key word."""

    kind: ClassVar[str] = "cipher"
    ciphertext: str
    keyed: bool = False


@dataclass(frozen=True, slots=True, repr=False)
class LogicWidget:
    """A deduction grid for the notes of the player."""

    kind: ClassVar[str] = "logic"
    rows: tuple[str, ...]
    columns: tuple[str, ...]
    clues: tuple[str, ...]


@dataclass(frozen=True, slots=True, repr=False)
class LockSymbol:
    """One position of a dial: the visible glyph and the word in the answer."""

    glyph: str
    name: str


@dataclass(frozen=True, slots=True, repr=False)
class LockWidget:
    """A combination lock whose dials all hold the same symbols."""

    kind: ClassVar[str] = "lock"
    symbols: tuple[LockSymbol, ...]
    dials: int


@dataclass(frozen=True, slots=True, repr=False)
class MelodyWidget:
    """Eight bells and the number of notes to play."""

    kind: ClassVar[str] = "melody"
    labels: tuple[str, ...]
    length: int


@dataclass(frozen=True, slots=True, repr=False)
class OrderWidget:
    """Items in the shuffled order in which the player first sees them."""

    kind: ClassVar[str] = "order"
    items: tuple[str, ...]


@dataclass(frozen=True, slots=True, repr=False)
class EnvelopeWidget:
    """A drawing of the envelope that holds the answer on paper."""

    kind: ClassVar[str] = "envelope"


Widget = CipherWidget | LogicWidget | LockWidget | MelodyWidget | OrderWidget | EnvelopeWidget


@dataclass(frozen=True, slots=True, repr=False)
class Line:
    """One line of a scene. ``who`` is one of ``HEROES``, or ``None`` for the narrator.

    ``name`` replaces the name plate for this line.
    """

    text: str
    who: str | None = None
    name: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class Scene:
    """A picture of one of ``PLACES`` with the heroes of ``cast`` and the lines on it."""

    place: str
    cast: tuple[str, ...]
    lines: tuple[Line, ...]


@dataclass(frozen=True, slots=True, repr=False)
class Cast:
    """The display names of the heroes."""

    detective: str | None = None
    guest: str | None = None
    dog: str | None = None

    def names(self) -> dict[str, str]:
        """Return the names that the definition gives, by hero."""
        return {hero: name for hero in HEROES if (name := getattr(self, hero)) is not None}


@dataclass(frozen=True, slots=True, repr=False)
class Puzzle:
    """One puzzle and the answer that solves it.

    A puzzle without a widget is a plain question with an answer field. The scenes of
    ``before`` play in front of the puzzle and those of ``after`` behind its answer.
    """

    title: str
    text: str
    answer: str
    hint: str | None = None
    widget: Widget | None = None
    before: tuple[Scene, ...] = ()
    after: tuple[Scene, ...] = ()


@dataclass(frozen=True, slots=True, repr=False)
class Trip:
    """The options of a trip that the player chooses before the invitation opens.

    The page adds the months of ``year`` and a field for an own variant. It shows one
    souvenir boarding pass from ``origin`` for each of the ``passengers``. The story
    screen with ``intro_title`` and ``intro`` comes before the first question; both are
    present or both are absent.
    """

    year: int
    countries: tuple[str, ...]
    styles: tuple[str, ...]
    origin: str
    passengers: tuple[str, ...]
    intro_title: str | None = None
    intro: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class FinalMessage:
    """The invitation that the player reaches after the last puzzle.

    ``label`` is a short line above the title and ``signature`` a line under the
    text. ``stamp`` names one of the drawings in ``STAMPS``. With a ``trip`` the player
    first chooses the country, the month and the style.
    """

    title: str
    text: str
    label: str | None = None
    signature: str | None = None
    stamp: str = "star"
    trip: Trip | None = None


@dataclass(frozen=True, slots=True, repr=False)
class Quest:
    """A complete quest: at least one puzzle, then the final message."""

    title: str
    puzzles: tuple[Puzzle, ...]
    final: FinalMessage
    cast: Cast = Cast()
