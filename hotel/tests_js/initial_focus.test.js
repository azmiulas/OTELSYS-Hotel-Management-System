const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(fields, active) {
  const body = {classList: {contains: () => false}, hasAttribute: () => false};
  const root = {querySelectorAll: () => fields};
  const listeners = {};
  const document = {
    body, activeElement: active || body,
    querySelector: selector => selector === "main" ? root : null,
    addEventListener: (name, callback) => { listeners[name] = callback; },
  };
  const window = {};
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/initial_focus.js"), "utf8");
  vm.runInNewContext(script, {document, window, getComputedStyle: () => ({visibility: "visible"})});
  return {listeners, window};
}

function field({disabled = false, hidden = false, marked = false} = {}) {
  return {
    tabIndex: 0,
    readOnly: false,
    matches: () => disabled,
    closest: () => hidden,
    getClientRects: () => hidden ? [] : [{}],
    hasAttribute: name => name === "data-initial-focus" && marked,
    focus() { this.focused = true; },
  };
}

test("focuses the first visible editable field", () => {
  const disabled = field({disabled: true});
  const hidden = field({hidden: true});
  const first = field();
  const later = field();
  setup([disabled, hidden, first, later]).listeners.DOMContentLoaded();
  assert.equal(first.focused, true);
  assert.equal(later.focused, undefined);
});

test("uses a designated first cell where toolbar controls precede the grid", () => {
  const toolbar = field();
  const firstCell = field({marked: true});
  setup([toolbar, firstCell]).listeners.DOMContentLoaded();
  assert.equal(firstCell.focused, true);
});

test("does not steal focus already moved by the user", () => {
  const first = field();
  setup([first], field()).listeners.DOMContentLoaded();
  assert.equal(first.focused, undefined);
});
