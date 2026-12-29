# casefile

`casefile` builds a static puzzle quest. The player solves the puzzles in a
browser. The quest content stays encrypted until the player enters the
correct answers.

The build runs on your machine. The output is a set of static files that any
static host can serve.

## Status

The build command and the encryption work. The page design is minimal.

## Usage

Describe the quest in a TOML file. `examples/quest.toml` shows the format.
Then build the page:

```bash
poetry run casefile build examples/quest.toml --out site
```

The command writes one file, `site/index.html`. The default output directory
is `docs`. Open the file in a browser or upload it to a static host. The host
must use HTTPS, because browsers disable the Web Crypto API on plain HTTP.

The title of the quest and the first puzzle are readable in the page source.
The other puzzles and the final message are encrypted with keys derived from
the answers. The encryption is as strong as the answers: anyone with the file
can try answers offline. Do not publish the quest definition, because it holds
the answers in clear text.

## Development

The project uses Poetry and a `src` layout. It needs Python 3.11 or later.

```bash
poetry install
poetry run pytest
poetry run ruff check .
poetry run mypy
```
