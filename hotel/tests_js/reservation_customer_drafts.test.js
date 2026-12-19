const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup() {
  const element = () => ({
    dataset: {}, children: [], handlers: {}, value: "", hidden: false,
    append(child) { this.children.push(child); },
    replaceChildren(...children) { this.children = children; },
    setAttribute() {},
    addEventListener(name, handler) { this.handlers[name] = handler; },
  });
  const body = element();
  const payload = element();
  const warning = {...element(), scrollIntoView() {}};
  const table = {
    querySelector: () => body,
    dataset: {firstName: "First", lastName: "Last", vehiclePlate: "Plate"},
    querySelector: () => body,
  };
  const rooms = [];
  const existing = [];
  const savedRooms = [];
  const form = {
    handlers: {},
    querySelector(selector) {
      return {
        "[data-new-guest-table]": table, "[data-new-guest-drafts]": payload,
        "[data-new-guest-orphan]": warning,
      }[selector] || null;
    },
    querySelectorAll(selector) {
      return {
        "[data-room-preview]": rooms, "[data-room-stay]": savedRooms,
        "[data-customer-room-position]": existing,
      }[selector] || [];
    },
    addEventListener(name, handler) { this.handlers[name] = handler; },
  };
  const document = {
    querySelector(selector) {
      return {
        "[data-reservation-form]": form,
        '[data-reservation-form] input[name="csrfmiddlewaretoken"]': {value: "csrf"},
      }[selector] || null;
    },
    querySelectorAll() { return []; },
    createElement: element,
  };
  const addRoom = (position, count) => {
    const room = {
      dataset: {position: String(position), sourceKey: String(position), sourceIndex: "0"},
      count, number: "",
      querySelector(selector) {
        return selector === '[data-preview-value="guest_count"]'
          ? {textContent: String(this.count)} : {textContent: this.number};
      },
    };
    rooms.push(room);
    return room;
  };
  const first = addRoom(1, 1);
  vm.runInNewContext(
    fs.readFileSync(path.join(__dirname, "../static/hotel/reservation_customers.js"), "utf8"),
    {document, URLSearchParams},
  );
  return {form, body, payload, warning, rooms, existing, savedRooms, first, addRoom};
}

test("new customer rows follow room counts and retain unsaved input", () => {
  const page = setup();
  assert.equal(page.body.children.length, 1);
  const input = page.body.children[0].children[3].children[0];
  input.value = "Deniz";
  input.handlers.input();
  const second = page.addRoom(2, 2);
  second.number = "102";
  page.form.handlers["room-rows-updated"]();
  assert.equal(page.body.children.length, 3);
  assert.equal(page.body.children[0].children[3].children[0].value, "Deniz");
  assert.equal(page.body.children[1].children[1].textContent, "102");
  assert.equal(JSON.parse(page.payload.value)[0].first_name, "Deniz");
  page.first.count = 0;
  page.form.handlers["room-rows-updated"]();
  assert.equal(page.warning.hidden, false);
  let blocked = false;
  page.form.handlers.submit({preventDefault() { blocked = true; }});
  assert.equal(blocked, true);
  page.first.count = 1;
  page.form.handlers["room-rows-updated"]();
  assert.equal(page.warning.hidden, true);
  assert.equal(page.body.children[0].children[3].children[0].value, "Deniz");
});

test("saved room slot changes are reflected without hiding occupied data", () => {
  const page = setup();
  page.rooms.length = 0;
  page.savedRooms.push({
    dataset: {position: "1", guestCount: "2", previewGuestCount: "1"},
    querySelector: () => null,
  });
  page.existing.push(
    {dataset: {customerRoomPosition: "1", customerSlot: "1"}},
    {dataset: {customerRoomPosition: "1", customerSlot: "2"}},
  );
  page.form.handlers["room-rows-updated"]();
  assert.equal(page.existing[0].hidden, false);
  assert.equal(page.existing[1].hidden, true);
  page.savedRooms[0].dataset.previewGuestCount = "3";
  page.form.handlers["room-rows-updated"]();
  assert.equal(page.existing[1].hidden, false);
  assert.equal(page.body.children.length, 1);
  assert.equal(page.body.children[0].children[2].textContent, "3");
});
