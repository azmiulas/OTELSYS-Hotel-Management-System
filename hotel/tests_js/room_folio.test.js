const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup() {
  function element() {
    return {
      listeners: {},
      addEventListener(name, callback) { this.listeners[name] = callback; },
      querySelectorAll() { return []; },
    };
  }
  const menus = [element(), element()];
  menus.forEach((menu) => {
    menu.summary = element();
    menu.querySelector = () => menu.summary;
  });
  const movementRows = element();
  const movementTable = {dataset: {selectionKey: "test"}, querySelector: () => movementRows};
  const movementMenu = {hidden: true, contains: () => false};
  const guestRows = element();
  const ledger = element();
  const listeners = {};
  const document = {
    querySelector(selector) {
      return {
        ".movement-table": movementTable,
        "[data-selection-error]": {},
        "[data-movement-menu]": movementMenu,
        ".folio-ledger-body": ledger,
        ".guest-table tbody": guestRows,
      }[selector] || null;
    },
    querySelectorAll: () => menus,
    addEventListener(name, callback) { listeners[name] = callback; },
  };
  const window = {addEventListener() {}};
  const sessionStorage = {getItem: () => null};
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/room_folio.js"), "utf8");
  vm.runInNewContext(script, {document, window, sessionStorage, console});
  return {menus, listeners};
}

test("mouse hover opens only the active menu and leaving closes it", () => {
  const {menus} = setup();
  const [first, second] = menus;
  first.listeners.pointerenter({pointerType: "mouse"});
  assert.equal(first.open, true);
  let prevented = false;
  first.summary.listeners.click({detail: 1, pointerType: "mouse", preventDefault: () => { prevented = true; }});
  assert.equal(prevented, true);
  second.listeners.pointerenter({pointerType: "mouse"});
  assert.equal(first.open, false);
  assert.equal(second.open, true);
  second.listeners.pointerleave({pointerType: "mouse"});
  assert.equal(second.open, false);
});

test("touch and keyboard keep native menu interaction and outside press closes menus", () => {
  const {menus, listeners} = setup();
  const [first, second] = menus;
  first.listeners.pointerenter({pointerType: "touch"});
  assert.notEqual(first.open, true);
  let prevented = false;
  first.summary.listeners.click({detail: 0, preventDefault: () => { prevented = true; }});
  assert.equal(prevented, false);
  first.open = true;
  first.listeners.pointerleave({pointerType: "touch"});
  assert.equal(first.open, true);
  second.open = true;
  second.listeners.toggle();
  assert.equal(first.open, false);
  assert.equal(second.open, true);
  listeners.pointerdown({target: {closest: () => null}});
  assert.equal(second.open, false);
});
