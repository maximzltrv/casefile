# casefile

`casefile` builds a static puzzle quest. The player solves the puzzles in a
browser. The quest content stays encrypted until the player enters the
correct answers.

The build runs on your machine. The output is a set of static files that any
static host can serve.

## Status

The build command, the encryption, seven kinds of puzzles, the story scenes and the
final invitation work.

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

Each kind except `text` and `envelope` needs a table with its parameters, for example
`[puzzle.cipher]`.

| Kind | The player | Parameters | `answer` |
|------|------------|------------|----------|
| `text` | types the answer | none | required |
| `cipher` | finds the shift or the key word that decodes a message, then types the answer | `message`, `shift` or `key` | required |
| `logic` | makes notes in a grid, then types the answer | `rows`, `columns`, `clues` | required |
| `lock` | turns dials with symbols | `symbols`, `combination` | derived |
| `melody` | plays notes on eight bells | `notes`, `labels` (optional) | derived |
| `order` | moves items to the right places | `items` | derived |
| `envelope` | types a phrase that is not on the page | none | required |

If the answer is derived, the build makes it from the parameters and rejects an
`answer` field.

**`cipher`**

- `message`: the clear text. The page holds only the encrypted text. Russian and
  Latin letters shift within their own alphabets (33 and 26 letters). Other
  characters, digits included, stay readable.

Add exactly one of these parameters:

- `shift`: all letters move by the same number of steps, and the player turns a
  control. An integer, but not a multiple of the alphabet size. If the message
  has Russian and Latin letters, the shift must be from 1 to 32.
- `key`: each letter moves by the next letter of a key word, and the player types
  the word. One word of 3 to 16 letters, only Latin or only Russian. It cannot hold
  `ё` or consist of only the first letter of the alphabet. The message must hold a
  letter of the same alphabet. Letters of the other alphabet stay readable. The build
  rejects a key that does not change the message. If the key holds the first letter
  of the alphabet, the message letters that meet it stay unchanged.

The page does not show the key word or its length, so the text of the puzzle must
lead to the word. For example, the text mentions an object and says that its name is
the key. Use the form of the word that the player will type. The key field ignores
case and reads `ё` as `е`.

A cipher is a puzzle, not encryption. Write nothing private in the `message` of the
first puzzle, see [What the page protects](#what-the-page-protects).

**`logic`**

- `rows`, `columns`: 2 to 6 different labels each, at most 24 characters long.
- `clues`: one or more strings. The page shows them as a numbered list.

**`lock`**

- `symbols`: 3 to 8 tables. `glyph` is what the dial shows, best one emoji. A
  glyph with a letter or a digit can hold at most 3 characters, any other glyph
  at most 12. `name` is one word of Latin or Russian letters; screen readers
  announce it. Glyphs and names must be different.
- `combination`: 3 to 6 names from `symbols`, one per dial. Every dial starts at
  the first symbol, so the build rejects a combination of only that symbol.

The dials show the symbols in the written order. Do not list the symbols in the
order of the combination.

**`melody`**

- `notes`: 3 to 16 notes from `до ре ми фа соль ля си до2`.
- `labels`: 8 strings for the bells, from the lowest note to the highest, at most
  4 characters long. The default is `1` to `8`.

The page tells the player how many notes to play. A phone can be silent, so the
puzzle text must be enough to find the notes without sound.

**`order`**

- `items`: 3 to 8 different strings in the correct order. Each build shuffles
  them again.

**`envelope`**

The player gets the answer outside the page, for example on paper in an envelope.
The page shows an envelope above the answer field.

- `answer`: at least four words. Each word has at least three characters, and no
  word appears twice. All words use one script, Latin or Cyrillic, because some
  letters look the same on paper. A word of digits can stand beside either.
- A quest can have one `envelope` puzzle, and it must be the last puzzle.

### Story scenes

Picture scenes can lead the player from puzzle to puzzle. A scene shows a place, up to
three heroes, a name plate and one line of text. The "Дальше" button or a tap on the
picture shows the next line. The scenes change nothing in the puzzles.

A `[[puzzle]]` can have up to 3 `[[puzzle.before]]` and up to 3 `[[puzzle.after]]`
tables. Write them after the plain keys of the puzzle, such as `answer`:

```toml
[[puzzle.after]]
place = "lobby"
cast = ["detective", "dog"]
lines = [
  { who = "", text = "Часы пробили полночь." },
  { who = "detective", text = "Идём дальше." },
  { who = "dog", text = "Гав!", name = "Щенок" },
]
```

- `place`: one of `outside`, `lobby`, `office` and `hall`.
- `cast`: 1 to 3 different heroes on the picture: `detective`, `guest` and `dog`.
- `lines`: 1 to 6 tables. `text` has at most 200 characters. `who` is a hero from
  `cast`; leave it empty for the narrator. The other heroes are dimmed while one
  speaks. `name` is optional, has at most 20 characters and replaces the name plate
  for this line.

The optional `[cast]` table gives the heroes their names, at most 20 characters each.
Each name must hold a Latin or Russian letter or a digit:

```toml
[cast]
detective = "Инспектор Метель"
guest = "Сторож Ёлкин"
dog = "Пряник"
```

The scenes after a puzzle and the scenes before the next one play after the correct
answer. The scenes after the last puzzle play before the invitation, and before the
story screen of a trip. Each group plays once. After a reload in the middle it starts
again. "Начать заново" plays all of them again. Scenes do not print.

**The scenes before the first puzzle are public.** Anyone can read them in the page
source, so write nothing private there. Their name plates are "Детектив", "Гость" and
"Пёс" unless a line has its own `name`. The build fails if a `[cast]` name occurs in
the title, the first puzzle, the `message` of its `cipher` or the scenes before it.
The check ignores these things:

- case, punctuation and the difference between `ё` and `е`;
- combining marks, such as stress marks (Unicode categories Mn, Mc and Me); the breve of
  `й` still counts;
- format characters, such as the soft hyphen and the zero width space (category Cf);
- the Hangul fillers U+115F, U+1160, U+3164 and U+FFA0;
- control characters (category Cc) that are not whitespace.

It also finds a name inside a longer word.

The check finds only the whole name. It misses:

- a part of a name;
- the same words in another order;
- another spelling or alphabet;
- an inflected form;
- a name that is only in the `name` of a line and not in `[cast]`.

Read the public scenes before you publish. All other scenes are encrypted.

### Final message

The page shows the `[final]` table as an invitation card:

- `title`, `text`: required.
- `label`: a line above the title, at most 40 characters long. Optional.
- `signature`: a line under the text, at most 60 characters long. Optional.
- `stamp`: the drawing on the stamp, one of `star`, `heart` and `plane`. The
  default is `star`.
- `trip`: a table with the options of a trip. Optional, see below.

The "Сохранить PDF" button under the card opens the print window of the browser.
There the player selects a printer or saves a PDF file. Only the card prints, on
one A4 page. A text fits if it has at most 700 characters and takes at most 18
printed lines. Blank lines count, so a poem reaches the line limit first. A title
of two lines leaves room for fewer lines of text. A longer text continues on a
second page. Before you publish the quest, play it to the end and check the PDF.

The browsers inside messengers and other apps often have no print window, and the
button then does nothing. A line under the button tells the player to make a
screenshot or to open the link in Safari or Chrome. The saved progress does not
move to that browser, so the player enters the answers again there.

### Trip

With a `[final.trip]` table the player chooses a trip before the invitation opens. An
optional story screen comes first: a title, a text and the "Дальше" button. Then the page
asks three questions, one per screen:

1. "Куда летим?": one of `countries` or an own variant of at most 30 characters.
2. "Когда?": one month of `year`.
3. "Как отдыхаем?": one of `styles` or an own variant of at most 40 characters.

An own variant must hold a letter or a digit. Then the invitation shows the choice
under the text, and one souvenir boarding pass per passenger follows. Each pass says
that it is not a travel document. The "Изменить выбор" button opens the questions
again with the present choice.

These keys of the table are required:

- `year`: an integer from 2026 to 2100.
- `countries`: 2 to 6 different strings, at most 30 characters long.
- `styles`: 2 to 6 different strings, at most 40 characters long. Neither list can hold
  "Свой вариант", because the page adds this button.
- `origin`: the departure city on the passes, at most 30 characters long.
- `passengers`: 1 to 3 names, at most 30 characters long.

Use first names or nicknames for `passengers`, and nothing more exact than a city for
`origin`. Do not write full names, document numbers or booking data. Anyone who finds the
answers can read these values, see [What the page protects](#what-the-page-protects).

The story screen needs both of these keys. Without them the page starts with the first
question:

- `intro_title`: the title, at most 40 characters long.
- `intro`: the text, at most 600 characters long. A blank line starts a paragraph.

The PDF then has the invitation on page 1 and the passes after it. Three passes with
short values fit on page 2; long values move a whole pass to page 3. A print scale
above 100% adds pages and can cut a pass, so keep the scale at 100%. The choice takes room on
the first page, so the text fits if it has at most 700 characters and takes at most 13
printed lines. Some browsers add their own print margins. There long own variants (30
and 40 characters), a long `label` or a long `signature` lower the limit of 13 lines.
Print the real page once from the device that the player will use.

The choice stays in the browser of the player, together with the answers. The page
sends it nowhere, so ask the player for the PDF or for a screenshot. Other pages on the
same origin can read it, see the warning in [Saved progress](#saved-progress).

### Answers

An answer in the quest definition can hold Latin letters, Russian letters,
digits 0-9 and spaces. One word cannot mix Latin and Cyrillic letters. The
build rejects any other answer.

The player has more freedom. The page ignores case and extra spaces. It treats
punctuation as spaces, and `ё` and `е` as the same letter.

### Saved progress

The page stores the accepted answers in the `localStorage` of the browser, on the
player's device and in readable form. It also stores how far the player has watched the
scenes. After a reload the quest continues from the
first unsolved puzzle. A rebuilt quest starts from the beginning, because the
store belongs to one build and one page address. When the player opens the new
build at the same address, the page deletes the answers of the older builds. The
"Начать заново" button deletes the answers of the current build and of any older
one. The page stores the choice of a trip in the same place and by the same rules. A
reload before the last question is answered returns to the story screen or, without one,
to the first question. If the player changes a complete choice, the page keeps the old
one until the new one is complete, and a reload shows the invitation with the old choice.
If the browser blocks the storage, the progress lasts until the page closes.

Every page on the same origin (scheme, host and port) can read the stored
answers, including the last one, and the stored choice of the trip. With all answers,
that page can also open the final message. On GitHub Pages all project sites of one
account share one origin, unless a site has its own domain. If the final message must
stay private, do one of these:

- Publish the quest on its own domain or from its own account.
- Make sure that no site on the same origin runs a script that you do not trust.

### What the page protects

- The title of the quest, the first puzzle and the scenes before it are readable in the
  page source. This includes the hint and what the widget shows, but not `message`, `shift`,
  `key`, `combination`, `notes` or the correct order.
- Anyone can decode the `message` of a `cipher` in the first puzzle without the
  answer, with `shift` or with `key`. The page source holds the encrypted text, and
  these classical ciphers are easy to break.
- The other puzzles, their scenes and the final message are encrypted with keys derived
  from the answers. The drawings of the heroes and the places are part of the public
  page.
- Anyone with the page can try answers offline, one stage at a time. Stage 1
  confirms the first answer alone. With that answer known, stage 2 confirms the
  second answer alone, and so on. Later answers do not make up for a weak one,
  so make every answer hard to guess on its own.
- The answers of `lock`, `melody` and `order` protect little. A program tries all
  of them in a short time:

  | Puzzle | Possible answers |
  |--------|------------------|
  | `order`, 3 items | 5 |
  | `order`, 8 items | 40 319 |
  | `lock`, 3 dials and 5 symbols | 124 |
  | `lock`, 6 dials and 8 symbols | 262 143 |
  | `melody`, 3 notes | 512 |
  | `melody`, 5 notes | 32 768 |

  A `cipher` with `shift` has at most 32 shifts. A key word is a dictionary word, and
  the text of the puzzle leads to it. The clues of a `logic` puzzle usually lead to
  one of its few labels.
- If the final message must stay private, end the quest with an `envelope` puzzle
  and a strong answer. A strong answer has at least four words. Draw them at
  random from a list of several thousand words; do not choose them yourself. They
  must not form a sentence, and the page must not mention them. Four words from a
  list of 5000 have about 6 * 10^14 possible answers. Everything before that
  puzzle stays easy to open.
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
