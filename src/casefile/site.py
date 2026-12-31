"""Render the quest as one self-contained HTML page."""

import json
from base64 import b64encode
from hashlib import sha256
from importlib.resources import files
from string import Template

from casefile.content import content_to_json, scenes_to_json
from casefile.crypto import FORMAT_VERSION, PBKDF2_ITERATIONS, encrypt_quest
from casefile.model import Quest

# "<", ">" and "&" cannot end the script element or open a comment in it;
# U+2028 and U+2029 are line terminators in older JavaScript parsers.
_JSON_ESCAPES = str.maketrans({char: f"\\u{ord(char):04x}" for char in "<>&\u2028\u2029"})


def render_page(quest: Quest, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Return the complete ``index.html`` for a quest.

    Every call encrypts again with fresh salts and nonces, so two pages for
    the same quest differ. Pass a lower ``iterations`` only in tests.
    """
    style = _read_template("style.css")
    script = _read_template("app.js")
    policy = "; ".join(
        (
            "default-src 'none'",
            f"script-src {_csp_hash(script)}",
            f"style-src {_csp_hash(style)}",
            # For the empty icon link, which stops the /favicon.ico request.
            "img-src data:",
            # These two do not fall back to default-src.
            "base-uri 'none'",
            "form-action 'none'",
        )
    )
    return Template(_read_template("index.html")).substitute(
        policy=policy,
        style=style,
        payload=_embed_json(_build_payload(quest, iterations)),
        script=script,
    )


def _build_payload(quest: Quest, iterations: int) -> dict[str, object]:
    return {
        "version": FORMAT_VERSION,
        "kdf": {"name": "PBKDF2", "hash": "SHA-256", "iterations": iterations},
        "title": quest.title,
        # Public: the scenes here carry no name of the cast.
        "first": content_to_json(quest.puzzles[0]) | scenes_to_json(quest.puzzles[0].before),
        "stages": [
            {
                "salt": b64encode(stage.salt).decode(),
                "nonce": b64encode(stage.nonce).decode(),
                "ct": b64encode(stage.ciphertext).decode(),
            }
            for stage in encrypt_quest(quest, iterations=iterations)
        ],
    }


def _embed_json(payload: dict[str, object]) -> str:
    return json.dumps(payload, ensure_ascii=False).translate(_JSON_ESCAPES)


def _csp_hash(source: str) -> str:
    return f"'sha256-{b64encode(sha256(source.encode()).digest()).decode()}'"


def _read_template(name: str) -> str:
    return (files("casefile") / "templates" / name).read_text(encoding="utf-8")
