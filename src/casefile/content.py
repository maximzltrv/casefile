"""The JSON form of what the player sees at one step of the quest.

The public first puzzle and the encrypted stages use the same form.
"""

from dataclasses import asdict

from casefile.model import FinalMessage, Puzzle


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
