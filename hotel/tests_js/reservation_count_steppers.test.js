const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function makeInput(name, value, min, max) {
  const listeners = {};
  const input = {
    name: "room_type_plan_" + name,
    value: String(value),
    min: String(min),
    max: String(max),
    disabled: false,
    dataset: {},
    parentNode: { insertBefore(node) { input.wrapper = node; } },
    setAttribute() {},
    getAttribute(name) { return name === "aria-label" ? (name === "aria-label" ? (input.countLabel || "Adet") : null) : null; },
    addEventListener(type, callback) { listeners[type] = callback; },
    dispatchEvent(event) { listeners[event.type]?.(event); },
  };
  input.countLabel = name === "room_count" ? "Oda adedi" : "Kişi adedi";
  return input;
}

function setup() {
  const inputs = [makeInput("room_count", 1, 1, 4), makeInput("guest_count", 0, 0, 8)];
  const observers = [];
  const root = { querySelectorAll: () => inputs };
  const document = { querySelector: () => root, createElement: () => ({
    children: [], listeners: {},
    append(...nodes) { this.children.push(...nodes); },
    addEventListener(type, callback) { this.listeners[type] = callback; },
    setAttribute() {},
    focus() {},
  }) };
  class Observer {
    constructor(callback) { this.callback = callback; observers.push(this); }
    observe() {}
  }
  const source = fs.readFileSync(
    path.join(__dirname, "../static/hotel/reservation_count_steppers.js"), "utf8"
  );
  vm.runInNewContext(source, {
    document, MutationObserver: Observer,
    Event: class { constructor(type, options) { this.type = type; this.bubbles = options?.bubbles; } },
  });
  return { inputs, observers };
}

test("room and guest counts use accessible plus/minus steppers with correct minimums", () => {
  const {inputs} = setup();
  const [rooms, guests] = inputs;
  assert.equal(rooms.readOnly, true);
  assert.equal(guests.readOnly, true);
  assert.equal(rooms.wrapper.children.length, 3);
  assert.equal(guests.wrapper.children.length, 3);
  const [roomDown, roomInput, roomUp] = rooms.wrapper.children;
  const [guestDown, guestInput, guestUp] = guests.wrapper.children;
  roomDown.listeners.click();
  assert.equal(roomInput.value, "1");
  roomUp.listeners.click();
  assert.equal(roomInput.value, "2");
  guestDown.listeners.click();
  assert.equal(guestInput.value, "0");
  guestUp.listeners.click();
  assert.equal(guestInput.value, "1");
});

test("steppers clamp at the configured maximum and skip disabled inputs", () => {
  const {inputs} = setup();
  const [rooms] = inputs;
  rooms.value = "4";
  rooms.wrapper.children[2].listeners.click();
  assert.equal(rooms.value, "4");
  rooms.disabled = true;
  rooms.wrapper.children[2].listeners.click();
  assert.equal(rooms.value, "4");
});

test("newly added room-type rows receive steppers", () => {
  const {inputs, observers} = setup();
  const added = makeInput("room_count", 1, 1, 4);
  inputs.push(added);
  observers[observers.length - 1].callback();
  assert.equal(added.readOnly, true);
  assert.equal(added.wrapper.children.length, 3);
});


test("desktop O.Adet and K.Adet columns reserve enough width for their steppers", () => {
  const css = fs.readFileSync(
    path.join(__dirname, "../static/hotel/reservation_entry.css"), "utf8"
  );
  assert.ok(css.includes("@media (min-width: 761px)"));
  assert.ok(css.includes("grid-template-columns: 145px 78px 78px 85px 126px;"));
  assert.ok(css.includes("grid-template-columns: 22px minmax(0, 1fr) 22px;"));
});
