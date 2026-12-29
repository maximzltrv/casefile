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

### Answers

An answer in the quest definition can hold Latin letters, Russian letters,
digits 0-9 and spaces. One word cannot mix Latin and Cyrillic letters. The
build rejects any other answer.

The player has more freedom. The page ignores case and extra spaces. It treats
punctuation as spaces, and `ё` and `е` as the same letter.

### What the page protects

- The title of the quest and the first puzzle are readable in the page source.
- The other puzzles and the final message are encrypted with keys derived from
  the answers.
- Anyone with the page can try answers offline, one stage at a time. Stage 1
  confirms the first answer alone. With that answer known, stage 2 confirms the
  second answer alone, and so on. Later answers do not make up for a weak one,
  so make every answer hard to guess on its own.
- The page shows the number of puzzles. It shows the size of the encrypted
  content only in steps of 1024 bytes.
- The quest definition holds the answers in clear text. Do not publish it.

## Development

The project uses Poetry and a `src` layout. It needs Python 3.11 or later.

```bash
poetry install
poetry run pytest
poetry run ruff check .
poetry run mypy
```
