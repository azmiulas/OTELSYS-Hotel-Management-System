const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(rowData) {
  const messages = [];
  const makeElement = (dataset = {}) => ({
    dataset,
    listeners: {},
    attributes: {},
    classList: {
      selected: false,
      add() { this.selected = true; },
      remove() { this.selected = false; },
      contains() { return this.selected; },
    },
    addEventListener(type, handler) { this.listeners[type] = handler; },
    removeAttribute(name) { delete this.attributes[name]; },
    setAttribute(name, value) { this.attributes[name] = value; },
    hasAttribute(name) { return name === "href" ? !!this.href : name in this.attributes; },
  });
  const row = makeElement(rowData);
  const edit = makeElement();
  const newButton = makeElement();
  const document = {
    querySelectorAll(selector) {
      if (selector === "[data-search-row]") return [row];
      return [];
    },
    querySelector(selector) {
      if (selector === "[data-search-row].is-selected") return row.classList.selected ? row : null;
      if (selector === "[data-search-edit]") return edit;
      if (selector === "[data-search-new]") return newButton;
      return null;
    },
  };
  const window = {
    location: { origin: "https://hotel.example", href: "https://hotel.example/search/" },
    parent: { postMessage(message, origin) { messages.push({ ...message, origin }); } },
  };
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/reservation_search_popup.js"), "utf8");
  vm.runInNewContext(script, { document, window, URL });
  return { row, edit, messages };
}

test("arrival row opens its reservation on click and keyboard activation", () => {
  const { row, messages } = setup({ editUrl: "/reservations/42/edit/" });
  row.listeners.click();
  let prevented = false;
  row.listeners.keydown({ key: "Enter", preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(messages.length, 2);
  for (const message of messages) {
    assert.equal(message.type, "reservation-search-edit");
    assert.equal(message.url, "https://hotel.example/reservations/42/edit/");
    assert.equal(message.origin, "https://hotel.example");
  }
});

test("other rows remain selectable without opening a reservation", () => {
  const { row, messages } = setup({ detailUrl: "/folio/42/" });
  row.listeners.click();
  assert.equal(row.classList.selected, true);
  assert.equal(messages.length, 0);
});

test("edit action opens the selected reservation without filtering first", () => {
  const { edit, messages } = setup({ editUrl: "/reservations/42/edit/" });
  edit.listeners.click({ preventDefault() {} });
  assert.equal(messages.length, 1);
  assert.equal(messages[0].type, "reservation-search-edit");
});
