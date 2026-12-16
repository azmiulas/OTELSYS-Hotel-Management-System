const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(storage) {
  const documentHandlers = {};
  const button = {
    attributes: {},
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(name, callback) { this[name] = callback; },
  };
  const warning = {hidden: true};
  const root = {dataset: {}};
  const errors = [];
  const document = {
    documentElement: root,
    body: {classList: {contains: (name) => name === "rooms-view"}},
    addEventListener(name, callback) { documentHandlers[name] = callback; },
    querySelector(selector) {
      return {"[data-room-theme-toggle]": button, "[data-room-theme-error]": warning}[selector] || null;
    },
    querySelectorAll() { return []; },
  };
  class TestMutationObserver {
    constructor(callback) { this.callback = callback; }
    observe() {}
  }
  const windowHandlers = {};
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/room_theme.js"), "utf8");
  vm.runInNewContext(script, {
    document,
    window: {addEventListener(name, callback) { windowHandlers[name] = callback; }},
    MutationObserver: TestMutationObserver,
    localStorage: storage,
    console: {error: (...args) => errors.push(args)},
  });
  documentHandlers.DOMContentLoaded();
  return {root, button, warning, errors};
}

test("theme toggle saves the preference and restores it on reload", () => {
  let value = null;
  const storage = {
    getItem: () => value,
    setItem: (key, saved) => { value = saved; },
  };
  const page = setup(storage);
  assert.equal(page.button.attributes["aria-pressed"], "false");
  page.button.click();
  assert.equal(page.root.dataset.roomTheme, "dark");
  assert.equal(page.button.attributes["aria-pressed"], "true");
  assert.equal(value, "dark");

  const reloaded = setup(storage);
  assert.equal(reloaded.root.dataset.roomTheme, "dark");
  assert.equal(reloaded.button.attributes["aria-pressed"], "true");
  reloaded.button.click();
  assert.equal(reloaded.root.dataset.roomTheme, undefined);
  assert.equal(reloaded.button.attributes["aria-pressed"], "false");
  assert.equal(value, "light");
  assert.equal(setup(storage).root.dataset.roomTheme, undefined);
});

test("storage failures are reported while the theme remains usable", () => {
  const page = setup({
    getItem() { throw new Error("storage unavailable"); },
    setItem() { throw new Error("storage unavailable"); },
  });
  assert.equal(page.warning.hidden, false);
  page.button.click();
  assert.equal(page.root.dataset.roomTheme, "dark");
  assert.equal(page.button.attributes["aria-pressed"], "true");
  assert.equal(page.warning.hidden, false);
  assert.equal(page.errors.length, 2);
});
