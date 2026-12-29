# casefile

`casefile` builds a static puzzle quest. The player solves the puzzles in a
browser. The quest content stays encrypted until the player enters the
correct answers.

The build runs on your machine. The output is a set of static files that any
static host can serve.

## Status

The repository holds the project skeleton only. The build command does not
exist yet.

## Development

The project uses Poetry and a `src` layout. It needs Python 3.10 or later.

```bash
poetry install
poetry run pytest
poetry run ruff check .
poetry run mypy
```
