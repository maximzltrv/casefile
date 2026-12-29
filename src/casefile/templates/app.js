"use strict";

// Pure functions. They mirror casefile/crypto.py: change both sides together.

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

// DOM wiring.

function startQuest() {
  const stageTitle = document.getElementById("stage-title");
  const stageText = document.getElementById("stage-text");
  const form = document.getElementById("answer-form");
  const input = document.getElementById("answer");
  const button = document.getElementById("submit");
  const message = document.getElementById("message");
  const payload = JSON.parse(document.getElementById("payload").textContent);
  let solved = [];

  function showStage(content) {
    stageTitle.textContent = content.title;
    stageText.textContent = content.text;
    form.hidden = content.kind === "final";
  }

  // The input becomes read-only, not disabled: a disabled input loses focus
  // and closes the keyboard on a phone.
  function setBusy(busy) {
    input.readOnly = busy;
    button.disabled = busy;
  }

  async function checkAnswer() {
    const answer = normalizeAnswer(input.value);
    if (!answer) {
      message.textContent = "Неверно";
      return;
    }
    setBusy(true);
    message.textContent = "Проверяем ответ…";
    try {
      const answers = [...solved, answer];
      const content = await decryptStage(payload, answers);
      if (content === null) {
        message.textContent = "Неверно";
        return;
      }
      solved = answers;
      input.value = "";
      message.textContent = "";
      showStage(content);
      stageTitle.focus();
    } catch {
      // For example, crypto.subtle does not exist on a plain HTTP page.
      message.textContent =
        "Не удалось проверить ответ. Откройте страницу по HTTPS в современном браузере.";
    } finally {
      setBusy(false);
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    return button.disabled ? undefined : checkAnswer();
  });

  // A reload can restore the busy state of the previous page.
  setBusy(false);
  document.title = payload.title;
  document.getElementById("quest-title").textContent = payload.title;
  showStage({ kind: "puzzle", ...payload.first });
}

// Node.js tests evaluate this script without a document to reach the pure
// functions, which are globals of a classic script.
if (typeof document !== "undefined") {
  startQuest();
}
