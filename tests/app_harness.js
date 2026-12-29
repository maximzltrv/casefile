"use strict";

// Runs the inline page script under Node.js. Usage: node app_harness.js COMMAND
// with a JSON request on stdin; the JSON result goes to stdout.

const { readFileSync } = require("node:fs");
const vm = require("node:vm");

class FakeElement {
  constructor(id, attributes) {
    this.id = id;
    this.textContent = attributes.textContent ?? "";
    this.hidden = "hidden" in attributes;
    this.value = "";
    this.disabled = false;
    this.readOnly = false;
    this.listeners = {};
  }

  addEventListener(type, listener) {
    this.listeners[type] = listener;
  }

  focus() {
    document.focused = this.id;
  }
}

function fakeDocument(elements) {
  const byId = new Map(
    Object.entries(elements).map(([id, attributes]) => [
      id,
      Object.preventExtensions(new FakeElement(id, attributes)),
    ]),
  );
  // Unknown ids and unknown properties (innerHTML, for example) throw.
  return Object.seal({
    title: "",
    focused: null,
    getElementById(id) {
      if (!byId.has(id)) {
        throw new Error(`no element with id ${id}`);
      }
      return byId.get(id);
    },
  });
}

function snapshot() {
  const get = (id) => document.getElementById(id);
  return {
    documentTitle: document.title,
    questTitle: get("quest-title").textContent,
    title: get("stage-title").textContent,
    text: get("stage-text").textContent,
    message: get("message").textContent,
    input: get("answer").value,
    formHidden: get("answer-form").hidden,
    busy: [get("answer").readOnly, get("submit").disabled],
    focused: document.focused,
  };
}

const commands = {
  normalize({ script, inputs }) {
    vm.runInThisContext(script);
    return inputs.map((input) => normalizeAnswer(input));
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
  async play({ script, elements, inputs, withoutCrypto, brokenDecrypt, resubmit, restoredBusy }) {
    globalThis.document = fakeDocument(elements);
    if (restoredBusy) {
      document.getElementById("answer").readOnly = true;
      document.getElementById("submit").disabled = true;
    }
    if (withoutCrypto) {
      Object.defineProperty(globalThis, "crypto", { value: {} });
    }
    if (brokenDecrypt) {
      crypto.subtle.decrypt = async () => {
        throw new TypeError("synthetic failure");
      };
    }
    vm.runInThisContext(script);
    const submit = () => {
      let prevented = false;
      const event = { preventDefault: () => (prevented = true) };
      const done = document.getElementById("answer-form").listeners.submit(event);
      if (!prevented) {
        throw new Error("the form submission was not prevented");
      }
      return done;
    };
    const states = [snapshot()];
    for (const input of inputs) {
      document.getElementById("answer").value = input;
      const done = submit();
      states.push(snapshot());
      if (resubmit && submit() !== undefined) {
        throw new Error("a second check started while the first one was running");
      }
      await done;
      states.push(snapshot());
    }
    return states;
  },
};

async function main() {
  const request = JSON.parse(readFileSync(0, "utf8"));
  const result = await commands[process.argv[2]](request);
  process.stdout.write(JSON.stringify(result));
}

main();
