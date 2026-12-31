"""The JSON form of what the player sees at one step of the quest.

The public first puzzle and the encrypted stages use the same form.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict
from types import MappingProxyType

from casefile.model import FinalMessage, Line, Puzzle, Scene

# The name plates without a name from the definition.
NEUTRAL_NAMES: Mapping[str, str] = MappingProxyType(
    {"detective": "Детектив", "guest": "Гость", "dog": "Пёс"}
)


def content_to_json(content: Puzzle | FinalMessage) -> dict[str, object]:
    """Return the JSON object for a puzzle, without its answer, or the final message."""
    data: dict[str, object] = {
        "kind": "puzzle" if isinstance(content, Puzzle) else "final",
        "title": content.title,
        "text": content.text,
    }
    if isinstance(content, Puzzle):
        if content.hint is not None:
            data["hint"] = content.hint
        if content.widget is not None:
            # The page reads an absent flag as false.
            fields = {
                name: value for name, value in asdict(content.widget).items() if value is not False
            }
            data["widget"] = {"kind": content.widget.kind, **fields}
        return data
    if content.label is not None:
        data["label"] = content.label
    if content.signature is not None:
        data["signature"] = content.signature
    data["stamp"] = content.stamp
    if content.trip is not None:
        data["trip"] = {
            name: value for name, value in asdict(content.trip).items() if value is not None
        }
    return data


def scenes_to_json(
    scenes: Sequence[Scene], names: Mapping[str, str] = NEUTRAL_NAMES
) -> dict[str, object]:
    """Return the members that the scenes add to the JSON object of the content.

    The scenes play before the page shows the content. ``names`` gives the name plate
    of each hero. Without scenes the content gets no member.
    """
    if not scenes:
        return {}
    return {"scenes": [_scene_to_json(scene, names) for scene in scenes]}


def _scene_to_json(scene: Scene, names: Mapping[str, str]) -> dict[str, object]:
    return {
        "place": scene.place,
        "cast": list(scene.cast),
        "lines": [_line_to_json(line, names) for line in scene.lines],
    }


def _line_to_json(line: Line, names: Mapping[str, str]) -> dict[str, str]:
    data = {"text": line.text}
    name = line.name
    if line.who is not None:
        data["who"] = line.who
        name = name or names.get(line.who)
    if name is not None:
        data["name"] = name
    return data
