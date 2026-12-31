"use strict";

// Everything above "DOM helpers" works without a document, so Node.js tests can
// call it.

// Answers and decryption. They mirror casefile/crypto.py: change both sides
// together.

function normalizeAnswer(answer) {
  return answer
    .normalize("NFKC")
    .toLowerCase()
    .replace(/ё/g, "е")
    .replace(/[^a-zа-я0-9]+/g, " ")
    .trim();
}

function decodeBase64(text) {
  return Uint8Array.from(atob(text), (char) => char.charCodeAt(0));
}

async function deriveKey(answers, salt, kdf) {
  const material = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(answers.join("\n")),
    kdf.name,
    false,
    ["deriveKey"],
  );
  return crypto.subtle.deriveKey(
    { name: kdf.name, hash: kdf.hash, salt, iterations: kdf.iterations },
    material,
    { name: "AES-GCM", length: 256 },
    false,
    ["decrypt"],
  );
}

// Opens the stage that the given normalized answers unlock. Returns null if
// an answer is wrong. Any other failure throws.
async function decryptStage(payload, answers) {
  const number = answers.length;
  const stage = payload.stages[number - 1];
  const key = await deriveKey(answers, decodeBase64(stage.salt), payload.kdf);
  const algorithm = {
    name: "AES-GCM",
    iv: decodeBase64(stage.nonce),
    additionalData: new TextEncoder().encode(`casefile:v${payload.version}:${number}`),
  };
  let plaintext;
  try {
    plaintext = await crypto.subtle.decrypt(algorithm, key, decodeBase64(stage.ct));
  } catch (error) {
    if (error.name === "OperationError") {
      return null;
    }
    throw error;
  }
  return JSON.parse(new TextDecoder().decode(plaintext));
}

// Widget logic. The alphabets and the notes mirror casefile/kinds.py.

const RUSSIAN_LETTERS = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя";
const LATIN_LETTERS = "abcdefghijklmnopqrstuvwxyz";
const ALPHABETS = [RUSSIAN_LETTERS, LATIN_LETTERS].flatMap((letters) => [
  letters,
  letters.toUpperCase(),
]);

// Notes from C4 to C5 and their distance from C4 in semitones.
const NOTES = [
  ["до", 0],
  ["ре", 2],
  ["ми", 4],
  ["фа", 5],
  ["соль", 7],
  ["ля", 9],
  ["си", 11],
  ["до2", 12],
];
const C4_FREQUENCY = 261.63;

function wrapIndex(index, size) {
  return ((index % size) + size) % size;
}

function shiftLetters(text, shift) {
  return Array.from(text, (char) => {
    const letters = ALPHABETS.find((candidate) => candidate.includes(char));
    return letters ? letters[wrapIndex(letters.indexOf(char) + shift, letters.length)] : char;
  }).join("");
}

// The number of different shifts. The build guarantees that one of them decodes
// a text with both alphabets.
function countShifts(text) {
  const isRussian = Array.from(text.toLowerCase()).some((char) => RUSSIAN_LETTERS.includes(char));
  return isRussian ? RUSSIAN_LETTERS.length : LATIN_LETTERS.length;
}

// Moves the letters of the key's alphabet by the key word: forward with the direction 1,
// back with -1. The first letter of the key that belongs to an alphabet of the text
// selects the alphabet. Without such a letter the text stays.
function shiftByKey(text, key, direction) {
  const word = Array.from(key.normalize("NFKC").toLowerCase().replace(/ё/g, "е"));
  const known = [RUSSIAN_LETTERS, LATIN_LETTERS].filter((letters) =>
    Array.from(text.toLowerCase()).some((char) => letters.includes(char)),
  );
  const first = word.find((char) => known.some((letters) => letters.includes(char)));
  if (first === undefined) {
    return text;
  }
  const alphabet = known.find((letters) => letters.includes(first));
  const shifts = word.map((char) => alphabet.indexOf(char)).filter((index) => index >= 0);
  const cases = [alphabet, alphabet.toUpperCase()];
  let count = 0;
  return Array.from(text, (char) => {
    const letters = cases.find((candidate) => candidate.includes(char));
    if (!letters) {
      return char;
    }
    const shift = direction * shifts[count % shifts.length];
    count += 1;
    return letters[wrapIndex(letters.indexOf(char) + shift, letters.length)];
  }).join("");
}

function lockAnswer(symbols, positions) {
  return positions.map((position) => symbols[position].name).join(" ");
}

function melodyAnswer(bells) {
  return bells.map((bell) => NOTES[bell][0]).join(" ");
}

function orderAnswer(numbers) {
  return numbers.join(" ");
}

// Returns a copy with the item at the index moved up (-1) or down (1).
function moveItem(items, index, step) {
  const moved = [...items];
  [moved[index], moved[index + step]] = [moved[index + step], moved[index]];
  return moved;
}

// The trip after the last puzzle. The limits mirror casefile/loader.py.

const MONTHS = [
  "Январь",
  "Февраль",
  "Март",
  "Апрель",
  "Май",
  "Июнь",
  "Июль",
  "Август",
  "Сентябрь",
  "Октябрь",
  "Ноябрь",
  "Декабрь",
];
const COUNTRY_LIMIT = 30;
const STYLE_LIMIT = 40;
const SEATS = ["1A", "1B", "1C"];

// Returns the text that the page keeps for an own variant, or null if it is not usable.
function cleanVariant(text, limit) {
  if (typeof text !== "string") {
    return null;
  }
  const cleaned = text.trim().replace(/\s+/g, " ");
  return /[\p{L}\p{N}]/u.test(cleaned) && Array.from(cleaned).length <= limit ? cleaned : null;
}

function isTrip(trip) {
  const isText = (value) => typeof value === "string" && value.trim() !== "";
  const isList = (values) => Array.isArray(values) && values.length > 0 && values.every(isText);
  return (
    Number.isInteger(trip?.year) &&
    isText(trip.origin) &&
    [trip.countries, trip.styles, trip.passengers].every(isList) &&
    trip.passengers.length <= SEATS.length &&
    // The story screen is optional, but not one half of it.
    [isText, (value) => value === undefined].some((isValid) =>
      [trip.intro_title, trip.intro].every(isValid),
    )
  );
}

// Returns null if the stored value is not a choice that this page wrote.
function parseChoice(value, trip) {
  const { country, month, style } = value ?? {};
  const isKnown = (text, options, limit) =>
    options.includes(text) || (typeof text === "string" && cleanVariant(text, limit) === text);
  const isValid =
    isKnown(country, trip.countries, COUNTRY_LIMIT) &&
    Number.isInteger(month) &&
    month >= 1 &&
    month <= MONTHS.length &&
    isKnown(style, trip.styles, STYLE_LIMIT);
  return isValid ? { country, month, style } : null;
}

function formatMonth(month, year) {
  return `${MONTHS[month - 1]} ${year}`;
}

function certificateFields(trip, choice) {
  return [
    ["Страна", choice.country],
    ["Когда", formatMonth(choice.month, trip.year)],
    ["Формат", choice.style],
  ];
}

// The fields of one boarding pass: the large part and the stub.
function passFields(trip, choice, index) {
  return {
    main: [
      ["Пассажир", trip.passengers[index]],
      ["Откуда", trip.origin],
      ["Куда", choice.country],
      ["Дата", `${formatMonth(choice.month, trip.year)}, дата открытая`],
      ["Класс", choice.style],
    ],
    stub: [
      ["Рейс", `НГ ${trip.year}`],
      ["Место", SEATS[index]],
    ],
  };
}

// Story scenes. The places and the heroes mirror casefile/model.py, and the template has
// one drawing for each.

const PLACES = ["outside", "lobby", "office", "hall"];
const HEROES = ["detective", "guest", "dog"];

function isScenes(scenes) {
  const isList = (values, isValid) =>
    Array.isArray(values) && values.length > 0 && values.every(isValid);
  return isList(
    scenes,
    (scene) =>
      PLACES.includes(scene?.place) &&
      isList(scene.cast, (hero) => HEROES.includes(hero)) &&
      isList(scene.lines, (line) => typeof line?.text === "string"),
  );
}

// Saved progress: the accepted answers in normalized form, the choice of the trip and
// `seen`, the number of answers at the last stage whose scenes the player has finished.

// All pages of an origin share one store, so the keys of this page start with its
// path. A host serves the same page with and without the file name.
function progressPrefix(pathname) {
  return `casefile:progress:${pathname.replace(/\/index\.html$/, "/")}:`;
}

// The rest of the key depends on the payload, so a rebuilt quest does not see old
// answers.
async function payloadDigest(payloadText) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(payloadText));
  const hex = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0"));
  return hex.join("");
}

// Returns no answers if the stored text is not something that this page wrote. The trip
// stays unchecked: its options are inside the last stage.
function parseProgress(text, limit) {
  let answers;
  let trip;
  let seen;
  try {
    ({ answers, trip, seen } = JSON.parse(text) ?? {});
  } catch {
    return { answers: [] };
  }
  const isValid =
    Array.isArray(answers) &&
    answers.length <= limit &&
    answers.every(
      (answer) => typeof answer === "string" && answer !== "" && normalizeAnswer(answer) === answer,
    );
  if (!isValid) {
    return { answers: [] };
  }
  const isCount = Number.isInteger(seen) && seen >= 0 && seen <= limit;
  return { answers, trip, seen: isCount ? seen : undefined };
}

// localStorage can be absent, blocked or full. The quest then continues from
// memory.
function createProgressStore(prefix, digest) {
  const key = prefix + digest;

  function attempt(operation) {
    try {
      return operation(globalThis.localStorage);
    } catch {
      return null;
    }
  }

  // A digest holds no colon. A longer rest belongs to another page whose path
  // continues with a colon.
  function isOlderBuild(name) {
    return name.startsWith(prefix) && name !== key && !name.slice(prefix.length).includes(":");
  }

  function removeOlderBuilds() {
    attempt((storage) => {
      // A removal changes the indexes, so read all names first.
      const names = Array.from({ length: storage.length }, (_, index) => storage.key(index));
      names.filter(isOlderBuild).forEach((name) => storage.removeItem(name));
    });
  }

  return {
    removeOlderBuilds,
    load: (limit) => parseProgress(attempt((storage) => storage.getItem(key)), limit),
    save: (answers, trip, seen) =>
      attempt((storage) => storage.setItem(key, JSON.stringify({ answers, trip, seen }))),
    clear: () => {
      attempt((storage) => storage.removeItem(key));
      removeOlderBuilds();
    },
  };
}

// Sound. Browsers allow it only after a gesture, so the first tap creates the
// context. A failure must not stop the puzzle.

function createBellPlayer() {
  let context = null;

  function ring(frequency, volume, seconds) {
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    const start = context.currentTime;
    oscillator.frequency.value = frequency;
    gain.gain.setValueAtTime(volume, start);
    gain.gain.exponentialRampToValueAtTime(0.001, start + seconds);
    oscillator.connect(gain);
    gain.connect(context.destination);
    oscillator.start(start);
    oscillator.stop(start + seconds);
  }

  return (bell) => {
    try {
      context ??= new (globalThis.AudioContext ?? globalThis.webkitAudioContext)();
      if (context.state !== "running") {
        context.resume().catch(() => {});
      }
      const frequency = C4_FREQUENCY * 2 ** (NOTES[bell][1] / 12);
      ring(frequency, 0.3, 1.5);
      // An inharmonic overtone makes the tone sound like a bell.
      ring(frequency * 2.76, 0.1, 0.6);
    } catch {
      // The page counts the notes without sound.
    }
  };
}

// DOM helpers and widgets. Quest text becomes text nodes and attribute values,
// never markup.

function create(tag, attributes, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    node.setAttribute(name, value);
  }
  node.append(...children);
  return node;
}

function createButton(attributes, text, onClick) {
  const button = create("button", { type: "button", ...attributes }, text);
  button.addEventListener("click", onClick);
  return button;
}

// Each function below returns the nodes of a widget. If the widget itself gives
// the answer, it also returns readAnswer; that function returns null while the
// answer is incomplete.

// The widget is outside the answer form, so Enter in the field submits nothing.
function createKeyedCipherWidget(ciphertext) {
  const input = create("input", {
    type: "text",
    autocomplete: "off",
    autocapitalize: "off",
    autocorrect: "off",
    spellcheck: "false",
    enterkeyhint: "done",
  });
  const decoded = create("p", { class: "cipher-text decoded" }, ciphertext);
  input.addEventListener("input", () => {
    decoded.textContent = shiftByKey(ciphertext, input.value, -1);
  });
  return {
    nodes: [
      create("p", { class: "caption" }, "Шифр"),
      create("p", { class: "cipher-text" }, ciphertext),
      create("label", { class: "keyword" }, "Ключевое слово", input),
      create("p", { class: "caption" }, "Расшифровка"),
      decoded,
    ],
  };
}

function createCipherWidget({ ciphertext, keyed }) {
  if (keyed) {
    return createKeyedCipherWidget(ciphertext);
  }
  const count = countShifts(ciphertext);
  const slider = create("input", {
    type: "range",
    min: "0",
    max: String(count - 1),
    "aria-label": "Сдвиг",
  });
  const value = create("output", { class: "shift-value" });
  const decoded = create("p", { class: "cipher-text decoded" });

  function show(shift) {
    slider.value = String(shift);
    value.textContent = `Сдвиг: ${shift}`;
    decoded.textContent = shiftLetters(ciphertext, -shift);
  }

  const turn = (step) => () => show(wrapIndex(Number(slider.value) + step, count));
  slider.addEventListener("input", () => show(Number(slider.value)));
  show(0);
  return {
    nodes: [
      create("p", { class: "caption" }, "Шифр"),
      create("p", { class: "cipher-text" }, ciphertext),
      create(
        "div",
        { class: "shift" },
        createButton({ "aria-label": "Уменьшить сдвиг" }, "−", turn(-1)),
        slider,
        createButton({ "aria-label": "Увеличить сдвиг" }, "+", turn(1)),
      ),
      value,
      create("p", { class: "caption" }, "Расшифровка"),
      decoded,
    ],
  };
}

const GRID_MARKS = [
  { sign: "", name: "пусто" },
  { sign: "✕", name: "нет" },
  { sign: "✓", name: "да" },
];

function createLogicWidget({ rows, columns, clues }) {
  function createCell(row, column) {
    let index = 0;
    const button = createButton({}, "", () => {
      index = wrapIndex(index + 1, GRID_MARKS.length);
      show();
    });
    function show() {
      const mark = GRID_MARKS[index];
      button.textContent = mark.sign;
      button.className = `mark mark-${index}`;
      button.setAttribute("aria-label", `${row}, ${column}: ${mark.name}`);
    }
    show();
    return create("td", {}, button);
  }

  const header = create(
    "tr",
    {},
    create("td", {}),
    ...columns.map((column) => create("th", { scope: "col" }, column)),
  );
  const body = rows.map((row) =>
    create(
      "tr",
      {},
      create("th", { scope: "row" }, row),
      ...columns.map((column) => createCell(row, column)),
    ),
  );
  return {
    nodes: [
      create("ol", { class: "clues" }, ...clues.map((clue) => create("li", {}, clue))),
      create(
        "div",
        { class: "grid-box" },
        create("table", { "aria-label": "Таблица для заметок" }, header, ...body),
      ),
      create("p", { class: "note" }, "Таблица только для заметок. Нажмите на клетку: ✕, затем ✓."),
    ],
  };
}

function createLockWidget({ symbols, dials }) {
  const positions = Array(dials).fill(0);

  function createDial(index) {
    const name = `Диск ${index + 1}`;
    const glyph = create("span", { class: "glyph", "aria-hidden": "true" });
    const spoken = create("span", { class: "visually-hidden", role: "status" });

    function show() {
      const symbol = symbols[positions[index]];
      glyph.textContent = symbol.glyph;
      spoken.textContent = symbol.name;
    }

    const turn = (step) => () => {
      positions[index] = wrapIndex(positions[index] + step, symbols.length);
      show();
    };
    show();
    return create(
      "div",
      { class: "dial", role: "group", "aria-label": name },
      createButton({ "aria-label": `${name}: предыдущий символ` }, "▲", turn(-1)),
      glyph,
      spoken,
      createButton({ "aria-label": `${name}: следующий символ` }, "▼", turn(1)),
    );
  }

  return {
    nodes: [create("div", { class: "lock" }, ...positions.map((_, index) => createDial(index)))],
    readAnswer: () => lockAnswer(symbols, positions),
  };
}

function createMelodyWidget({ labels, length }, playBell) {
  let bells = [];
  const count = create("p", { class: "note", role: "status" });

  function enter(entered) {
    bells = entered;
    count.textContent = `Сыграно нот: ${bells.length} из ${length}`;
  }

  function tap(bell) {
    playBell(bell);
    if (bells.length < length) {
      enter([...bells, bell]);
    }
  }

  enter([]);
  return {
    nodes: [
      create(
        "div",
        { class: "bells" },
        ...labels.map((label, bell) =>
          createButton({ class: "bell", "aria-label": `Колокольчик ${label}` }, label, () =>
            tap(bell),
          ),
        ),
      ),
      count,
      createButton({ class: "secondary" }, "Сбросить", () => enter([])),
    ],
    readAnswer: () => (bells.length === length ? melodyAnswer(bells) : null),
  };
}

function createOrderWidget({ items }) {
  const list = create("ol", { class: "order" });
  const spoken = create("p", { class: "visually-hidden", role: "status" });
  let rows = items.map((item, index) => {
    const row = { number: index + 1 };
    row.up = createButton({ "aria-label": `Выше: ${item}` }, "↑", () => move(row, -1));
    row.down = createButton({ "aria-label": `Ниже: ${item}` }, "↓", () => move(row, 1));
    row.node = create("li", {}, create("span", { class: "item" }, item), row.up, row.down);
    return row;
  });

  function show() {
    rows.forEach((row, index) => {
      row.up.disabled = index === 0;
      row.down.disabled = index === rows.length - 1;
    });
    list.replaceChildren(...rows.map((row) => row.node));
  }

  function move(row, step) {
    const index = rows.indexOf(row);
    rows = moveItem(rows, index, step);
    show();
    spoken.textContent = `Место ${index + step + 1} из ${rows.length}`;
    // The new place in the document drops the focus. At the end of the list the
    // used button is disabled and cannot take it back.
    const [used, other] = step < 0 ? [row.up, row.down] : [row.down, row.up];
    (used.disabled ? other : used).focus();
  }

  show();
  return {
    nodes: [list, spoken],
    readAnswer: () => orderAnswer(rows.map((row) => row.number)),
  };
}

// The drawing comes from the template: its copy keeps the SVG namespace.
function createEnvelopeWidget() {
  const [drawing] = document.getElementById("envelope").children;
  return { nodes: [drawing.cloneNode(true)] };
}

const WIDGETS = {
  cipher: createCipherWidget,
  logic: createLogicWidget,
  lock: createLockWidget,
  melody: createMelodyWidget,
  order: createOrderWidget,
  envelope: createEnvelopeWidget,
};

// The questions about the trip. A draft holds the index of the pressed button; the index
// after the last option is the own variant.

function createDraft(trip, choice) {
  const draftOf = (options, text) => {
    const index = options.indexOf(text);
    return index < 0 ? { index: options.length, own: text } : { index, own: "" };
  };
  return {
    country: choice ? draftOf(trip.countries, choice.country) : { index: null, own: "" },
    month: { index: choice ? choice.month - 1 : null },
    style: choice ? draftOf(trip.styles, choice.style) : { index: null, own: "" },
  };
}

function readVariant(options, limit, { index, own }) {
  return index === options.length ? cleanVariant(own, limit) : (options[index] ?? null);
}

function createPicker(className, names, draft, onChange) {
  const buttons = names.map((name, index) =>
    createButton({}, name, () => {
      draft.index = index;
      show();
      onChange();
    }),
  );
  function show() {
    buttons.forEach((button, index) => {
      button.setAttribute("aria-pressed", String(index === draft.index));
    });
  }
  show();
  return create(
    "div",
    { class: className, role: "group", "aria-labelledby": "stage-title" },
    ...buttons,
  );
}

function createVariantQuestion(options, limit, draft, { onChange, onEnter }) {
  const input = create("input", {
    type: "text",
    maxlength: String(limit),
    autocomplete: "off",
    enterkeyhint: "next",
  });
  const field = create("label", { class: "own" }, `Свой вариант, до ${limit} символов`, input);
  const isOwn = () => draft.index === options.length;
  input.value = draft.own;
  field.hidden = !isOwn();
  input.addEventListener("input", () => {
    draft.own = input.value;
    onChange();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      onEnter();
    }
  });
  const picker = createPicker("options", [...options, "Свой вариант"], draft, () => {
    field.hidden = !isOwn();
    onChange();
    if (isOwn()) {
      input.focus();
    }
  });
  return [picker, field];
}

function createMonthQuestion(year, draft, { onChange }) {
  return [
    create("p", { class: "year" }, String(year)),
    createPicker("months", MONTHS, draft, onChange),
  ];
}

// The questions in their order. `create` returns the nodes, and `read` returns null while
// the question has no answer.
const QUESTIONS = [
  {
    key: "country",
    title: "Куда летим?",
    text: "Выберите страну или впишите свою.",
    create: (trip, draft, events) =>
      createVariantQuestion(trip.countries, COUNTRY_LIMIT, draft, events),
    read: (trip, draft) => readVariant(trip.countries, COUNTRY_LIMIT, draft),
  },
  {
    key: "month",
    title: "Когда?",
    text: "Выберите месяц.",
    create: (trip, draft, events) => createMonthQuestion(trip.year, draft, events),
    read: (trip, { index }) => (index === null ? null : index + 1),
  },
  {
    key: "style",
    title: "Как отдыхаем?",
    text: "Выберите формат или впишите свой.",
    create: (trip, draft, events) => createVariantQuestion(trip.styles, STYLE_LIMIT, draft, events),
    read: (trip, draft) => readVariant(trip.styles, STYLE_LIMIT, draft),
  },
];

function createFields(fields) {
  return fields.map(([name, value]) =>
    create("div", {}, create("dt", {}, name), create("dd", {}, value)),
  );
}

// The drawing comes from the template, like the envelope.
function createPass({ main, stub }) {
  const [drawing] = document.getElementById("pass-drawing").children;
  return create(
    "div",
    { class: "pass" },
    create("div", { class: "pass-head" }, create("p", {}, "Сиба Эйр"), drawing.cloneNode(true)),
    create(
      "div",
      { class: "pass-body" },
      create(
        "div",
        { class: "pass-main" },
        create("dl", {}, ...createFields(main)),
        create("p", { class: "note" }, "Сувенирный билет. Не является проездным документом."),
      ),
      create(
        "div",
        { class: "stub" },
        create("dl", {}, ...createFields(stub)),
        create("div", { class: "bars", "aria-hidden": "true" }),
      ),
    ),
  );
}

// Page wiring.

const SUCCESS_MILLISECONDS = 1200;
const TILT_MILLISECONDS = 1000;
// After the scenes a second tap or key press on the last "Дальше" lands on what took its
// place: the answer form, the button of the trip or the restart.
const INPUT_GUARD_MILLISECONDS = 500;
// In characters. A longer quest name does not fit beside the mascot on a phone.
const LONG_TITLE = 36;

async function startQuest() {
  const main = document.getElementById("main");
  const mascot = document.getElementById("mascot");
  const reaction = document.getElementById("reaction");
  const finale = document.getElementById("finale");
  const stamps = document.getElementById("stamps");
  const paws = document.getElementById("paws");
  const card = document.getElementById("card");
  const step = document.getElementById("step");
  const questTitle = document.getElementById("quest-title");
  const finalLabel = document.getElementById("final-label");
  const stageTitle = document.getElementById("stage-title");
  const stageText = document.getElementById("stage-text");
  const choiceList = document.getElementById("choice");
  const signature = document.getElementById("signature");
  const widgetBox = document.getElementById("widget");
  const form = document.getElementById("answer-form");
  const answerField = document.getElementById("answer-field");
  const input = document.getElementById("answer");
  const button = document.getElementById("submit");
  const message = document.getElementById("message");
  const result = document.getElementById("result");
  const hintButton = document.getElementById("hint-button");
  const hint = document.getElementById("hint");
  const passes = document.getElementById("passes");
  const keep = document.getElementById("keep");
  const printButton = document.getElementById("print-button");
  const changeButton = document.getElementById("change-button");
  const printHelp = document.getElementById("print-help");
  const restart = document.getElementById("restart");
  const restartButton = document.getElementById("restart-button");
  const restartConfirm = document.getElementById("restart-confirm");
  const restartYes = document.getElementById("restart-yes");
  const restartNo = document.getElementById("restart-no");
  const scene = document.getElementById("scene");
  const sceneArt = document.getElementById("scene-art");
  const sceneSay = document.getElementById("scene-say");
  const sceneName = document.getElementById("scene-name");
  const sceneText = document.getElementById("scene-text");
  const payloadText = document.getElementById("payload").textContent;
  const payload = JSON.parse(payloadText);
  const playBell = createBellPlayer();
  let store = null;
  let solved = [];
  let readAnswer = null;
  let askTrip = null;
  let tiltTimer;
  let savedTrip;
  let seen;
  let nextLine = null;
  let inputGuarded = false;

  const save = () => store?.save(solved, savedTrip, seen);
  const sceneNext = createButton(
    { class: "scene-next", "aria-describedby": "scene-words" },
    "Дальше",
    () => nextLine?.(),
  );
  // Without this a tap on the picture can scroll the page to the button.
  const focusNext = () => sceneNext.focus({ preventScroll: true });

  // The states are "happy", "puzzled" and "" (calm). The style sheet draws them. The
  // small face beside the result repeats the state: on a phone the mascot is often
  // off screen.
  function showMascot(state) {
    clearTimeout(tiltTimer);
    mascot.className = state;
    reaction.className = state;
  }

  function tiltMascot() {
    showMascot("puzzled");
    tiltTimer = setTimeout(() => showMascot(""), TILT_MILLISECONDS);
  }

  // The template holds one paw. Its copies keep the SVG namespace.
  function createPaws() {
    const [paw] = paws.children;
    paws.replaceChildren(...payload.stages.map(() => paw.cloneNode(true)));
  }

  function showPaws() {
    Array.from(paws.children).forEach((paw, index) => {
      paw.setAttribute("class", index < solved.length ? "paw filled" : "paw");
    });
  }

  function showMessage(text, state = "") {
    message.textContent = text;
    message.className = state;
  }

  // An absent line leaves no empty row.
  function showLine(line, text) {
    line.textContent = text ?? "";
    line.hidden = text === undefined;
  }

  // A puzzle has no stamp, so it shows none of the drawings. The comparison converts
  // nothing: the conversion of an unexpected value to a string can throw.
  function showStamp(name) {
    Array.from(stamps.children).forEach((drawing) => {
      drawing.hidden = drawing.id.slice("stamp-".length) !== name;
    });
  }

  function toggleHint(open) {
    hint.hidden = !open;
    hintButton.setAttribute("aria-expanded", String(open));
  }

  function toggleRestart(open) {
    restartConfirm.hidden = !open;
    restartButton.hidden = open;
  }

  // The class stops taps and clicks, the listeners of `main` stop the keys.
  function guardInput(guarded) {
    inputGuarded = guarded;
    main.className = guarded ? "guarded" : "";
  }

  // The scenes of a stage play once, in front of its puzzle or of the final message.
  function showStage(content) {
    // Without `seen` the comparison is false.
    if (isScenes(content.scenes) && !(seen >= solved.length)) {
      playScenes(content);
    } else {
      showContent(content);
    }
  }

  function showScene({ place, cast }, { who, name, text }) {
    for (const each of PLACES) {
      document.getElementById(`place-${each}`).hidden = each !== place;
    }
    for (const hero of HEROES) {
      const drawing = document.getElementById(`hero-${hero}`);
      drawing.hidden = !cast.includes(hero);
      // The narrator has no `who` and dims nobody.
      drawing.className = who === undefined || who === hero ? "hero" : "hero dim";
    }
    sceneName.textContent = name ?? "";
    sceneName.hidden = name === undefined;
    sceneText.textContent = text;
  }

  // The scenes take the place of the card. A reload starts them again.
  function playScenes(content) {
    const lines = content.scenes.flatMap((each) => each.lines.map((line) => [each, line]));
    let number = 0;
    nextLine = () => {
      number += 1;
      if (number < lines.length) {
        showScene(...lines[number]);
        // A tap on the picture leaves the focus elsewhere.
        focusNext();
        return;
      }
      seen = solved.length;
      save();
      showContent(content);
      stageTitle.focus();
      guardInput(true);
      setTimeout(() => guardInput(false), INPUT_GUARD_MILLISECONDS);
    };
    showMessage("");
    showMascot("");
    mascot.hidden = true;
    card.hidden = true;
    passes.hidden = true;
    keep.hidden = true;
    restart.hidden = solved.length === 0;
    toggleRestart(false);
    scene.hidden = false;
    showScene(...lines[0]);
  }

  // The focus after a change of the stage.
  function focusStage() {
    if (scene.hidden) {
      stageTitle.focus();
    } else {
      focusNext();
    }
  }

  // Without a valid choice of the trip the final message starts with the story screen, if
  // the quest has one, and the questions.
  function showContent(content) {
    nextLine = null;
    scene.hidden = true;
    card.hidden = false;
    const isFinal = content.kind === "final";
    const trip = isFinal && isTrip(content.trip) ? content.trip : null;
    const choice = trip && parseChoice(savedTrip, trip);
    const widget = content.widget
      ? WIDGETS[content.widget.kind](content.widget, playBell)
      : { nodes: [] };
    readAnswer = widget.readAnswer ?? (() => input.value);

    card.className = isFinal ? "invitation" : "";
    showMascot("");
    // The large drawing replaces the small one.
    mascot.hidden = isFinal;
    finale.hidden = !isFinal;
    showPaws();
    step.textContent = isFinal ? "" : `Загадка ${solved.length + 1} из ${payload.stages.length}`;
    showLine(finalLabel, content.label);
    stageTitle.textContent = content.title;
    stageText.textContent = content.text;
    showLine(signature, content.signature);
    showStamp(content.stamp);
    widgetBox.replaceChildren(...widget.nodes);
    form.hidden = isFinal;
    answerField.hidden = Boolean(widget.readAnswer);
    input.value = "";
    showMessage("");
    // No answer comes after the final message, so the row would be a blank band.
    result.hidden = isFinal;
    keep.hidden = !isFinal;
    printHelp.className = "";
    hint.textContent = content.hint ?? "";
    hintButton.hidden = content.hint === undefined;
    toggleHint(false);
    restart.hidden = solved.length === 0;
    toggleRestart(false);

    choiceList.replaceChildren(...(choice ? createFields(certificateFields(trip, choice)) : []));
    choiceList.hidden = !choice;
    const people = choice ? trip.passengers : [];
    passes.replaceChildren(
      ...people.map((_, index) => createPass(passFields(trip, choice, index))),
    );
    passes.hidden = !choice;
    changeButton.hidden = !choice;
    askTrip = trip && (() => showQuestion(content, trip, createDraft(trip, choice), 0));
    if (trip && !choice) {
      if (trip.intro === undefined) {
        askTrip();
      } else {
        showIntro(content, trip, createDraft(trip, null));
      }
    }
  }

  // Shows a screen of the trip in the place of the final message.
  function showTripScreen(stepText, title, text, ...nodes) {
    card.className = "";
    mascot.hidden = false;
    finale.hidden = true;
    step.textContent = stepText;
    showLine(finalLabel);
    stageTitle.textContent = title;
    stageText.textContent = text;
    showLine(signature);
    choiceList.hidden = true;
    passes.hidden = true;
    keep.hidden = true;
    widgetBox.replaceChildren(...nodes);
  }

  function showIntro(content, trip, draft) {
    const next = createButton({ class: "next" }, "Дальше", () => {
      showQuestion(content, trip, draft, 0);
      stageTitle.focus();
    });
    showTripScreen("", trip.intro_title, trip.intro, create("div", { class: "steps" }, next));
  }

  // The last question brings the final message back.
  function showQuestion(content, trip, draft, number) {
    const question = QUESTIONS[number];
    const isLast = number === QUESTIONS.length - 1;
    const answer = draft[question.key];

    function goTo(next) {
      if (next < 0) {
        showIntro(content, trip, draft);
      } else {
        showQuestion(content, trip, draft, next);
      }
      stageTitle.focus();
    }

    function goOn() {
      if (question.read(trip, answer) === null) {
        return;
      }
      if (!isLast) {
        goTo(number + 1);
        return;
      }
      const choice = Object.fromEntries(
        QUESTIONS.map(({ key, read }) => [key, read(trip, draft[key])]),
      );
      savedTrip = choice;
      save();
      showContent(content);
      stageTitle.focus();
    }

    const back = createButton({ class: "secondary" }, "Назад", () => goTo(number - 1));
    const next = createButton({ class: "next" }, isLast ? "Оформить" : "Дальше", goOn);
    function showNext() {
      next.disabled = question.read(trip, answer) === null;
    }

    showNext();
    const hasBack = number > 0 || trip.intro !== undefined;
    showTripScreen(
      `Вопрос ${number + 1} из ${QUESTIONS.length}`,
      question.title,
      question.text,
      ...question.create(trip, answer, { onChange: showNext, onEnter: goOn }),
      create("div", { class: "steps" }, ...(hasBack ? [back] : []), next),
    );
  }

  // The browser makes the PDF. Some browsers inside messengers have no print function,
  // and others ignore the call, so the help line is always there. After a failure it is
  // the result: a new text node makes a screen reader announce it.
  function printInvitation() {
    try {
      globalThis.print();
      printHelp.className = "";
    } catch {
      printHelp.textContent = printHelp.textContent;
      printHelp.className = "failed";
    }
  }

  // The input becomes read-only, not disabled: a disabled input loses focus
  // and closes the keyboard on a phone.
  function setBusy(busy) {
    input.readOnly = busy;
    button.disabled = busy;
    restartYes.disabled = busy;
  }

  // The busy state disables the button, and a disabled button loses the focus. If
  // the player moved the focus during the check, it stays there.
  function returnFocus(control) {
    if (document.activeElement === document.body) {
      control.focus();
    }
  }

  async function checkAnswer() {
    const focused = document.activeElement;
    const entered = readAnswer();
    if (entered === null) {
      showMessage("Сначала сыграйте все ноты", "wrong");
      return;
    }
    const answer = normalizeAnswer(entered);
    if (!answer) {
      showMessage("Неверно", "wrong");
      tiltMascot();
      return;
    }
    setBusy(true);
    showMessage("Проверяем ответ…");
    showMascot("");
    try {
      const answers = [...solved, answer];
      const content = await decryptStage(payload, answers);
      if (content === null) {
        showMessage("Неверно", "wrong");
        tiltMascot();
        return;
      }
      solved = answers;
      savedTrip = undefined;
      save();
      showMessage("Верно!", "right");
      card.className = "solved";
      showMascot("happy");
      showPaws();
      await new Promise((resolve) => setTimeout(resolve, SUCCESS_MILLISECONDS));
      showStage(content);
      focusStage();
    } catch {
      // For example, crypto.subtle does not exist on a plain HTTP page.
      showMessage(
        "Не удалось проверить ответ. Откройте страницу по HTTPS в современном браузере.",
        "wrong",
      );
    } finally {
      setBusy(false);
      returnFocus(focused);
    }
  }

  // Returns the first unsolved puzzle, or the final message.
  async function restoreProgress() {
    try {
      const digest = await payloadDigest(payloadText);
      store = createProgressStore(progressPrefix(location.pathname), digest);
      store.removeOlderBuilds();
      const progress = store.load(payload.stages.length);
      const { answers: saved } = progress;
      savedTrip = progress.trip;
      seen = progress.seen;
      if (saved.length > 0) {
        showMessage("Восстанавливаем прогресс…");
      }
      // A stage opens only with all earlier answers, so the last one that opens
      // proves the others, and a good store costs one key derivation.
      for (let count = saved.length; count > 0; count -= 1) {
        const answers = saved.slice(0, count);
        const content = await decryptStage(payload, answers);
        if (content !== null) {
          solved = answers;
          return content;
        }
      }
    } catch {
      // The browser cannot decrypt. The first check reports this to the player.
    }
    return payload.first;
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    return button.disabled ? undefined : checkAnswer();
  });
  printButton.addEventListener("click", printInvitation);
  // The store keeps the present choice until the new one is complete.
  changeButton.addEventListener("click", () => {
    askTrip();
    stageTitle.focus();
  });
  hintButton.addEventListener("click", () => toggleHint(hint.hidden));
  // Not confirm(): the browsers inside messengers can suppress it.
  restartButton.addEventListener("click", () => {
    toggleRestart(true);
    restartNo.focus();
  });
  restartNo.addEventListener("click", () => {
    toggleRestart(false);
    restartButton.focus();
  });
  restartYes.addEventListener("click", () => {
    store?.clear();
    solved = [];
    savedTrip = undefined;
    seen = undefined;
    showStage(payload.first);
    focusStage();
  });

  // In the capture phase, so no control gets the event. A screen reader can click
  // through the class, so the listeners take the clicks too.
  for (const type of ["click", "keydown", "keyup"]) {
    main.addEventListener(
      type,
      (event) => {
        if (inputGuarded) {
          event.preventDefault();
          event.stopPropagation();
        }
      },
      true,
    );
  }

  sceneSay.append(sceneNext);
  sceneArt.addEventListener("click", () => nextLine?.());
  createPaws();
  document.title = payload.title;
  questTitle.textContent = payload.title;
  questTitle.className = Array.from(payload.title).length > LONG_TITLE ? "long" : "";
  setBusy(true);
  const content = await restoreProgress();
  // More than the answers that open: this value is not from this quest.
  if (seen > solved.length) {
    seen = undefined;
  }
  showStage(content);
  // This also clears a busy state that a reload restored.
  setBusy(false);
}

// Node.js tests evaluate this script without a document to reach the functions
// above, which are globals of a classic script.
if (typeof document !== "undefined") {
  startQuest();
}
