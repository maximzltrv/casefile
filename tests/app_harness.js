"use strict";

// Runs the inline page script under Node.js. Usage: node app_harness.js COMMAND
// with a JSON request on stdin; the JSON result goes to stdout.

const { readFileSync } = require("node:fs");
const vm = require("node:vm");

// Only what the page uses. Elements are not extensible, so an assignment to any
// other property (innerHTML, for example) throws in the strict page script.
class FakeElement {
  constructor(tag, attributes = {}) {
    this.tag = tag;
    this.attributes = {};
    this.children = [];
    this.parent = null;
    this.listeners = {};
    this.value = "";
    this.hidden = "hidden" in attributes;
    this.isDisabled = false;
    this.readOnly = false;
    for (const [name, value] of Object.entries(attributes)) {
      this.setAttribute(name, value ?? "");
    }
    Object.preventExtensions(this);
  }

  get id() {
    return this.attributes.id ?? "";
  }

  get disabled() {
    return this.isDisabled;
  }

  // As in a browser, a disabled element loses the focus and does not get it back.
  set disabled(value) {
    this.isDisabled = value;
    if (value && document.focused === this) {
      document.focused = null;
    }
  }

  get className() {
    return this.attributes.class ?? "";
  }

  set className(value) {
    this.attributes.class = value;
  }

  get textContent() {
    return this.children.map((child) => child.textContent ?? child).join("");
  }

  set textContent(value) {
    this.replaceChildren(...(value === "" ? [] : [value]));
  }

  // The policy of the page blocks inline styles and inline event handlers.
  setAttribute(name, value) {
    if (name === "style" || name.startsWith("on") || typeof value !== "string") {
      throw new Error(`bad attribute ${name}`);
    }
    this.attributes[name] = value;
  }

  append(...nodes) {
    for (const node of nodes) {
      if (node instanceof FakeElement) {
        node.parent?.detach(node);
        node.parent = this;
      } else if (typeof node !== "string") {
        throw new Error(`cannot append ${node}`);
      }
      this.children.push(node);
    }
  }

  cloneNode(deep) {
    if (deep !== true) {
      throw new Error("a shallow copy loses the drawing");
    }
    const copy = new FakeElement(this.tag, this.attributes);
    copy.append(
      ...this.children.map((child) => (child instanceof FakeElement ? child.cloneNode(true) : child)),
    );
    return copy;
  }

  detach(node) {
    this.children = this.children.filter((child) => child !== node);
    node.parent = null;
    if (document.focused && [...descendants(node)].includes(document.focused)) {
      document.focused = null;
    }
  }

  replaceChildren(...nodes) {
    for (const child of this.children) {
      if (child instanceof FakeElement) {
        this.detach(child);
      }
    }
    this.children = [];
    this.append(...nodes);
  }

  addEventListener(type, listener, capture = false) {
    const key = capture ? `${type} capture` : type;
    if (key in this.listeners) {
      throw new Error(`second ${key} listener`);
    }
    this.listeners[key] = listener;
  }

  focus(options) {
    // A focus on the button of the scenes must not scroll the page.
    if (this.className === "scene-next" && options?.preventScroll !== true) {
      throw new Error("the focus on this button scrolls the page");
    }
    // Without a tab index the body does not take the focus.
    if (this === document.body) {
      return;
    }
    if (this.disabled || !isVisible(this)) {
      throw new Error(`cannot focus ${this.tag} ${accessibleName(this)}`);
    }
    document.focused = this;
  }
}

function* descendants(node) {
  yield node;
  for (const child of node.children) {
    if (child instanceof FakeElement) {
      yield* descendants(child);
    }
  }
}

function isVisible(node) {
  if (node === document.root) {
    return true;
  }
  return node !== null && !node.hidden && isVisible(node.parent);
}

function accessibleName(node) {
  return node.attributes["aria-label"] ?? node.textContent;
}

function isHiddenFromAssistiveTechnology(node) {
  return (
    node !== null &&
    (node.attributes["aria-hidden"] === "true" || isHiddenFromAssistiveTechnology(node.parent))
  );
}

// Builds the page from a list of [tag, attributes, text, parent index].
function fakeDocument(elements) {
  const nodes = [];
  const fake = {
    title: "",
    focused: null,
    root: null,
    get body() {
      return nodes.find((node) => node.tag === "body");
    },
    get activeElement() {
      return fake.focused ?? fake.body;
    },
    getElementById(id) {
      const found = nodes.find((node) => node.id === id);
      if (!found) {
        throw new Error(`no element with id ${id}`);
      }
      return found;
    },
    createElement: (tag) => new FakeElement(tag),
  };
  globalThis.document = Object.seal(fake);
  for (const [tag, attributes, text, parent] of elements) {
    const node = new FakeElement(tag, attributes);
    node.textContent = text;
    nodes.push(node);
    if (parent === null) {
      fake.root ??= node;
    } else {
      nodes[parent].append(node);
    }
  }
}

const byId = (id) => document.getElementById(id);

function snapshot() {
  return {
    documentTitle: document.title,
    questTitle: byId("quest-title").textContent,
    title: byId("stage-title").textContent,
    text: byId("stage-text").textContent,
    message: byId("message").textContent,
    input: byId("answer").value,
    formHidden: byId("answer-form").hidden,
    busy: [byId("answer").readOnly, byId("submit").disabled],
    focused: document.focused && (document.focused.id || accessibleName(document.focused)),
  };
}

// The snapshot plus the parts that depend on the puzzle kind and the progress.
function fullSnapshot() {
  const visible = [...descendants(document.root)].filter(isVisible);
  const inWidget = [...descendants(byId("widget"))];
  const mascot = byId("mascot");
  const reaction = byId("reaction");
  return {
    ...snapshot(),
    step: byId("step").textContent,
    titleDescription: byId(byId("stage-title").attributes["aria-describedby"]).textContent,
    spokenSteps: visible
      .filter((node) => !isHiddenFromAssistiveTechnology(node))
      .flatMap((node) => node.children)
      .filter((child) => typeof child === "string" && /^Загадка \d+ из \d+$/.test(child)),
    hint: isVisible(byId("hint")) ? byId("hint").textContent : null,
    hintExpanded: byId("hint-button").attributes["aria-expanded"],
    messageState: byId("message").className,
    cardState: byId("card").className,
    mascot: isVisible(mascot) ? mascot.className : null,
    reaction: isVisible(reaction) ? reaction.className : null,
    finale: isVisible(byId("finale")),
    finalLabel: isVisible(byId("final-label")) ? byId("final-label").textContent : null,
    signature: isVisible(byId("signature")) ? byId("signature").textContent : null,
    choice: isVisible(byId("choice")) ? fieldsIn(byId("choice")) : null,
    passes: byId("passes").children.filter(isVisible).map(fieldsIn),
    passText: isVisible(byId("passes")) ? byId("passes").textContent : null,
    passTags: [...descendants(byId("passes"))].slice(1).map((node) => node.tag),
    pressed: visible
      .filter((node) => node.attributes["aria-pressed"] === "true")
      .map(accessibleName),
    keyword: keywordField()?.attributes ?? null,
    own: visible.filter(isOwnField).map((node) => node.value),
    ownLimits: visible.filter(isOwnField).map((node) => node.attributes.maxlength),
    stamps: byId("stamps").children.filter(isVisible).map((stamp) => stamp.id),
    printHelp: isVisible(byId("print-help")) ? byId("print-help").textContent : null,
    printHelpState: byId("print-help").className,
    questTitleState: byId("quest-title").className,
    resultRow: isVisible(byId("result")),
    paws: byId("paws").children.map((paw) => paw.className),
    fieldVisible: isVisible(byId("answer")),
    buttons: visible
      .filter((node) => node.tag === "button")
      .map((node) => accessibleName(node) + (node.disabled ? " (disabled)" : "")),
    widget: inWidget
      .flatMap((node) => node.children)
      .filter((child) => typeof child === "string"),
    widgetTags: inWidget.slice(1).map((node) => node.tag),
    scene: sceneState(),
    guarded: byId("main").className === "guarded",
    nextDescription:
      document.focused?.className === "scene-next"
        ? (document.focused.attributes["aria-describedby"] ?? null)
        : null,
  };
}

// The scene screen: the picture and the words on it, or null without a scene.
function sceneState() {
  if (!isVisible(byId("scene"))) {
    return null;
  }
  const art = [...descendants(byId("scene-art"))].filter(isVisible);
  const shown = (prefix) =>
    art.filter((node) => node.id.startsWith(prefix)).map((node) => node.id.slice(prefix.length));
  return {
    places: shown("place-"),
    heroes: shown("hero-"),
    dimmed: art.filter((node) => node.className.split(" ").includes("dim")).map((n) => n.id.slice(5)),
    name: isVisible(byId("scene-name")) ? byId("scene-name").textContent : null,
    text: byId("scene-text").textContent,
    card: isVisible(byId("card")),
  };
}

// Runs the capture listeners around the target, from the root down, as a browser does.
// True if one of them stops the event: the target then does not get it.
function isStopped(target, type) {
  if (target === null) {
    return false;
  }
  if (isStopped(target.parent, type)) {
    return true;
  }
  let prevented = false;
  let stopped = false;
  target.listeners[`${type} capture`]?.({
    preventDefault: () => (prevented = true),
    stopPropagation: () => (stopped = true),
  });
  if (prevented !== stopped) {
    throw new Error(`half a stop of the ${type} event`);
  }
  return stopped;
}

// As in a browser, only a visible picture takes a tap. The focus leaves the button.
function tap() {
  if (!isVisible(byId("scene-art"))) {
    throw new Error("cannot tap a hidden picture");
  }
  document.focused = null;
  byId("scene-art").listeners.click();
}

const isOwnField = (node) => node.tag === "input" && "maxlength" in node.attributes;

// The names and the values of the description lists in the node.
function fieldsIn(node) {
  const inside = [...descendants(node)];
  const texts = (tag) => inside.filter((child) => child.tag === tag).map((c) => c.textContent);
  const values = texts("dd");
  return texts("dt").map((name, index) => [name, values[index]]);
}

function ownField() {
  const [field] = [...descendants(byId("widget"))].filter((n) => isOwnField(n) && isVisible(n));
  return field;
}

function typeOwn(text) {
  if (isStopped(ownField(), "keydown")) {
    return;
  }
  ownField().value = text;
  ownField().listeners.input();
}

// The field for the key word of a cipher.
function keywordField() {
  const [field] = [...descendants(byId("widget"))].filter(
    (node) => node.tag === "input" && node.parent.className === "keyword",
  );
  return field;
}

function typeKeyword(text) {
  keywordField().value = text;
  keywordField().listeners.input();
}

// Enter in the answer field: the browser submits the form unless a listener stops the key.
function pressEnter() {
  return isStopped(byId("answer"), "keydown") ? undefined : submitForm();
}

// As in a browser, Enter submits the form around the field.
function enterKeyword() {
  const field = keywordField();
  let prevented = false;
  field.listeners.keydown?.({ key: "Enter", preventDefault: () => (prevented = true) });
  const inForm = [...descendants(byId("answer-form"))].includes(field) || "form" in field.attributes;
  return inForm && !prevented ? submitForm() : undefined;
}

function pressKey(key) {
  if (isStopped(ownField(), "keydown")) {
    return;
  }
  let prevented = false;
  ownField().listeners.keydown({ key, preventDefault: () => (prevented = true) });
  if (prevented !== (key === "Enter")) {
    throw new Error(`unexpected handling of the key ${key}`);
  }
}

function submitForm() {
  let prevented = false;
  const event = { preventDefault: () => (prevented = true) };
  if (byId("submit").disabled && !byId("answer").readOnly) {
    throw new Error("inconsistent busy state");
  }
  const done = byId("answer-form").listeners.submit(event);
  if (!prevented) {
    throw new Error("the form submission was not prevented");
  }
  return done;
}

function click(name) {
  const found = [...descendants(document.root)].filter(
    (node) => node.tag === "button" && accessibleName(node) === name && isVisible(node),
  );
  if (found.length !== 1 || found[0].disabled) {
    throw new Error(`cannot click ${name}: ${found.length} found`);
  }
  if (isStopped(found[0], "click")) {
    return undefined;
  }
  document.focused = found[0];
  return found[0].attributes.type === "submit" ? submitForm() : found[0].listeners.click();
}

function slide(value) {
  const [slider] = [...descendants(byId("widget"))].filter((node) => node.tag === "input");
  const { type, min, max } = slider.attributes;
  if (type !== "range" || Number(value) < Number(min) || Number(value) > Number(max)) {
    throw new Error("cannot move the slider");
  }
  slider.value = value;
  slider.listeners.input();
}

// Storage modes: an object with the stored items, "missing", "blocked" (every
// access throws) or "full" (every write throws). `broken` lists the members that
// throw.
function installStorage(mode, broken) {
  const items = new Map(typeof mode === "object" ? Object.entries(mode) : []);
  const storage = {
    get length() {
      return items.size;
    },
    key: (index) => [...items.keys()][index] ?? null,
    getItem: (key) => items.get(key) ?? null,
    setItem: (key, value) => {
      if (mode === "full") {
        throw new Error("QuotaExceededError");
      }
      items.set(key, value);
    },
    removeItem: (key) => items.delete(key),
  };
  for (const name of broken) {
    Object.defineProperty(storage, name, {
      get() {
        throw new Error("synthetic storage failure");
      },
    });
  }
  Object.defineProperty(globalThis, "localStorage", {
    get() {
      if (mode === "blocked") {
        throw new Error("SecurityError");
      }
      return mode === "missing" ? undefined : storage;
    },
  });
  return items;
}

// Audio modes: "standard", "prefixed" (webkitAudioContext only), "missing",
// "broken" (the constructor throws) or "refused" (resume() rejects).
function installAudio(mode) {
  const log = { contexts: 0, resumed: 0, frequencies: [] };
  const node = () => ({ connect() {} });
  class FakeAudioContext {
    constructor() {
      if (mode === "broken") {
        throw new Error("no audio device");
      }
      log.contexts += 1;
      this.state = "suspended";
      this.currentTime = 1;
      this.destination = {};
    }

    async resume() {
      log.resumed += 1;
      if (mode === "refused") {
        throw new Error("NotAllowedError");
      }
      this.state = "running";
    }

    createOscillator() {
      const frequency = { value: 440 };
      const start = () => log.frequencies.push(frequency.value);
      return { ...node(), frequency, start, stop() {} };
    }

    createGain() {
      return { ...node(), gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} } };
    }
  }
  if (mode !== "missing") {
    globalThis[mode === "prefixed" ? "webkitAudioContext" : "AudioContext"] = FakeAudioContext;
  }
  return log;
}

// Print modes: "standard", "missing", "broken" (every call throws) or "flaky" (only the
// first call throws). Returns the list of the states at each call.
function installPrint(mode) {
  const calls = [];
  if (mode !== "missing") {
    globalThis.print = () => {
      calls.push(fullSnapshot());
      if (mode === "broken" || (mode === "flaky" && calls.length === 1)) {
        throw new Error("synthetic print failure");
      }
    };
  }
  return calls;
}

// Loads the page from `path`. The wait after a correct answer ends at once;
// `successes` gets the state during that wait. The timer that ends the tilt of the
// mascot stays in `timers` until the "wait" action or that wait, which is longer.
function loadPage({ script, elements, storage = {}, audio = "missing", ...options }) {
  fakeDocument(elements);
  globalThis.location = { pathname: options.path ?? "/quest/" };
  if (options.restoredBusy) {
    byId("answer").readOnly = true;
    byId("submit").disabled = true;
  }
  if (options.withoutCrypto) {
    Object.defineProperty(globalThis, "crypto", { value: {} });
  }
  if (options.brokenDecrypt) {
    crypto.subtle.decrypt = async () => {
      throw new TypeError("synthetic failure");
    };
  }
  const page = {
    items: installStorage(storage, options.brokenStorage ?? []),
    audio: installAudio(audio),
    prints: installPrint(options.print ?? "standard"),
    successes: [],
    timers: new Map(),
    fireTimers() {
      const callbacks = [...page.timers.values()];
      page.timers.clear();
      callbacks.forEach((callback) => callback());
    },
  };
  let lastTimer = 0;
  globalThis.setTimeout = (callback, delay) => {
    lastTimer += 1;
    if (delay === TILT_MILLISECONDS || delay === INPUT_GUARD_MILLISECONDS) {
      page.timers.set(lastTimer, callback);
    } else if (delay === SUCCESS_MILLISECONDS) {
      page.fireTimers();
      page.successes.push(fullSnapshot());
      setImmediate(callback);
    } else {
      throw new Error(`unexpected delay ${delay}`);
    }
    return lastTimer;
  };
  globalThis.clearTimeout = (timer) => page.timers.delete(timer);
  // The value of the script is the promise of startQuest().
  page.started = vm.runInThisContext(script);
  return page;
}

const commands = {
  normalize({ script, inputs }) {
    vm.runInThisContext(script);
    return inputs.map((input) => normalizeAnswer(input));
  },

  shift({ script, texts }) {
    vm.runInThisContext(script);
    return texts.map(([text, shift]) => [shiftLetters(text, shift), countShifts(text)]);
  },

  // Calls functions of the page by name. Each call is [NAME, ...ARGUMENTS].
  call({ script, calls }) {
    vm.runInThisContext(script);
    return calls.map(([name, ...args]) => vm.runInThisContext(name)(...args) ?? null);
  },

  async decrypt({ script, payload, attempts }) {
    vm.runInThisContext(script);
    const results = [];
    for (const answers of attempts) {
      results.push(await decryptStage(payload, answers.map(normalizeAnswer)));
    }
    return results;
  },

  // Submits each input in turn. Returns the state after the start, then the
  // states during and after each submission.
  async play({ inputs, resubmit, ...request }) {
    await loadPage(request).started;
    const states = [snapshot()];
    for (const input of inputs) {
      byId("answer").value = input;
      const done = submitForm();
      states.push(snapshot());
      if (resubmit && submitForm() !== undefined) {
        throw new Error("a second check started while the first one was running");
      }
      await done;
      states.push(snapshot());
    }
    return states;
  },

  // Performs each action in turn: ["type", TEXT], ["submit"], ["click", NAME],
  // ["slide", VALUE], ["focus", ID], ["own", TEXT] and ["key", KEY] (the field for an own
  // variant), ["keyword", TEXT] and ["enter-keyword"] (the key field of a cipher),
  // ["wait"] (the pending timers fire), ["tap"] (a tap on the picture of a scene) or
  // ["store", JSON] (another tab adds these items to the storage). Returns the state after the start and after each action.
  // A click on the submit button submits the form. If `clickWhileChecking` is set,
  // the player clicks that button during each decryption.
  async drive({ actions, clickWhileChecking, ...request }) {
    const decrypting = [];
    const decrypt = crypto.subtle.decrypt.bind(crypto.subtle);
    crypto.subtle.decrypt = (...args) => {
      decrypting.push(fullSnapshot());
      if (clickWhileChecking) {
        click(clickWhileChecking);
      }
      return decrypt(...args);
    };
    const page = loadPage(request);
    const loading = fullSnapshot();
    await page.started;
    const states = [fullSnapshot()];
    for (const [action, argument] of actions) {
      if (action === "type") {
        if (!isStopped(byId("answer"), "keydown")) {
          byId("answer").value = argument;
        }
      } else if (action === "focus") {
        byId(argument).focus();
      } else if (action === "wait") {
        page.fireTimers();
      } else if (action === "tap") {
        tap();
      } else if (action === "store") {
        Object.entries(JSON.parse(argument)).forEach(([key, value]) => page.items.set(key, value));
      } else {
        const others = { own: typeOwn, key: pressKey, keyword: typeKeyword };
        others["enter-keyword"] = enterKeyword;
        await { submit: pressEnter, click, slide, ...others }[action](argument);
      }
      states.push(fullSnapshot());
    }
    return {
      loading,
      decrypting,
      states,
      successes: page.successes,
      storage: Object.fromEntries(page.items),
      audio: page.audio,
      prints: page.prints,
    };
  },
};

async function main() {
  const request = JSON.parse(readFileSync(0, "utf8"));
  const result = await commands[process.argv[2]](request);
  process.stdout.write(JSON.stringify(result));
}

main();
