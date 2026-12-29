# casefile

`casefile` builds a static puzzle quest. The player solves the puzzles in a
browser. The quest content stays encrypted until the player enters the
correct answers.

The build runs on your machine. The output is a set of static files that any
static host can serve.

## Status

The build command, the encryption and six kinds of puzzles work. The final
message is plain text on the page.

## Usage

Describe the quest in a TOML file. `examples/quest.toml` shows the format.
Then build the page:

```bash
poetry run casefile build examples/quest.toml --out site
```

The command writes one file, `site/index.html`. The default output directory
is `docs`. Open the file in a browser or upload it to a static host. The host
must use HTTPS, because browsers disable the Web Crypto API on plain HTTP.

### Puzzle kinds

A `[[puzzle]]` table has a `title`, a `text` and these optional fields:

- `kind`: one of the kinds below. The default is `text`.
- `hint`: the player opens it with a button.

Each kind except `text` needs a table with its parameters, for example
`[puzzle.cipher]`.

| Kind | The player | Parameters | `answer` |
|------|------------|------------|----------|
| `text` | types the answer | none | required |
| `cipher` | finds the shift that decodes a message, then types the answer | `message`, `shift` | required |
| `logic` | makes notes in a grid, then types the answer | `rows`, `columns`, `clues` | required |
| `lock` | turns dials with symbols | `symbols`, `combination` | derived |
| `melody` | plays notes on eight bells | `notes`, `labels` (optional) | derived |
| `order` | moves items to the right places | `items` | derived |

If the answer is derived, the build makes it from the parameters and rejects an
`answer` field.

**`cipher`**

- `message`: the clear text. The page holds only the encrypted text. Russian and
  Latin letters shift within their own alphabets (33 and 26 letters). Other
  characters, digits included, stay readable.
- `shift`: an integer, but not a multiple of the alphabet size. If the message
  has Russian and Latin letters, the shift must be from 1 to 32.

**`logic`**

- `rows`, `columns`: 2 to 6 different labels each, at most 24 characters long.
- `clues`: one or more strings. The page shows them as a numbered list.

**`lock`**

- `symbols`: 3 to 8 tables. `glyph` is what the dial shows, best one emoji (at
  most 12 characters). `name` is one word of Latin or Russian letters; screen
  readers announce it. Glyphs and names must be different.
- `combination`: 3 to 6 names from `symbols`, one per dial. Every dial starts at
  the first symbol, so do not use that symbol for the whole combination.

**`melody`**

- `notes`: 3 to 16 notes from `до ре ми фа соль ля си до2`.
- `labels`: 8 strings for the bells, from the lowest note to the highest, at most
  8 characters long. The default is `1` to `8`.

The page tells the player how many notes to play. A phone can be silent, so the
puzzle text must be enough to find the notes without sound.

**`order`**

- `items`: 3 to 8 different strings in the correct order. Each build shuffles
  them again.

### Answers

An answer in the quest definition can hold Latin letters, Russian letters,
digits 0-9 and spaces. One word cannot mix Latin and Cyrillic letters. The
build rejects any other answer.

The player has more freedom. The page ignores case and extra spaces. It treats
punctuation as spaces, and `ё` and `е` as the same letter.

### Saved progress

The page stores the accepted answers in the `localStorage` of the browser, on the
player's device and in readable form. After a reload the quest continues from the
first unsolved puzzle. A rebuilt quest starts from the beginning, because the
store belongs to one build. The "Начать заново" button deletes the stored
answers of the current build. If the browser blocks the storage, the progress
lasts until the page closes.

### What the page protects

- The title of the quest and the first puzzle are readable in the page source.
  This includes the hint and what the widget shows, but not `message`, `shift`,
  `combination`, `notes` or the correct order.
- The other puzzles and the final message are encrypted with keys derived from
  the answers.
- Anyone with the page can try answers offline, one stage at a time. Stage 1
  confirms the first answer alone. With that answer known, stage 2 confirms the
  second answer alone, and so on. Later answers do not make up for a weak one,
  so make every answer hard to guess on its own.
- The answers of `lock`, `melody` and `order` protect little. A lock with 3 dials
  and 5 symbols has only 125 combinations, and 4 items have only 24 orders. A
  decoded message or a grid often gives its answer away as well. If the final
  message must stay private, add at least one `text` puzzle with a strong answer,
  for example a phrase of several random words that the page does not mention.
  Everything before that puzzle stays easy to open.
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
