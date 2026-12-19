const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup() {
  const element = () => ({
    handlers: {},
    addEventListener(name, callback) { this.handlers[name] = callback; },
    setAttribute() {},
    focus() {},
  });
  const filters = ["all", "vacant", "clean_vacant", "dirty_vacant", "blocked", "arrivals"];
  const buttons = filters.map((filter) => ({...element(), dataset: {filter}}));
  const counts = filters.map((count) => ({dataset: {count}, textContent: ""}));
  const cards = [
    {status: "clean", reserved: "0", arrival: "0"},
    {status: "clean", reserved: "1", arrival: "0"},
    {status: "dirty", reserved: "1", arrival: "0"},
    {status: "clean", reserved: "1", arrival: "1"},
    {status: "dirty", reserved: "0", arrival: "0"},
  ].map((data, index) => ({
    dataset: {roomId: String(index + 1), occupied: "0", children: "0", ...data},
    hidden: false,
    querySelector: () => ({textContent: "room", setAttribute() {}}),
    querySelectorAll: () => [],
  }));
  const search = {...element(), value: ""};
  const toggle = element();
  const close = element();
  const clear = element();
  const refresh = element();
  const statisticsOpen = element();
  const statisticsClose = element();
  const panel = {
    ...element(),
    classList: {toggle() {}, remove() {}, contains() { return false; }},
    querySelector(selector) {
      return {
        "[data-room-search]": search,
        "[data-filters-close]": close,
        "[data-clear-filters]": clear,
        "[data-refresh-rooms]": refresh,
        "[data-statistics-open]": statisticsOpen,
      }[selector];
    },
    querySelectorAll(selector) { return selector === "[data-filter]" ? buttons : selector === "[data-count]" ? counts : []; },
  };
  const statistics = {
    querySelectorAll: () => [],
    addEventListener() {},
    showModal() {},
    close() {},
  };
  const handlers = {};
  const empty = {hidden: true};
  const document = {
    querySelector(selector) {
      return {
        "[data-room-filters]": panel,
        "[data-filters-toggle]": toggle,
        "[data-filter-empty]": empty,
        "[data-room-statistics]": statistics,
      }[selector];
    },
    querySelectorAll: selector => selector === ".room-card-wrap" ? cards : [],
    addEventListener(name, callback) { handlers[name] = callback; },
  };
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/room_filters.js"), "utf8");
  vm.runInNewContext(script, {
    document,
    window: {matchMedia: () => ({matches: false}), location: {reload() {}}},
  });
  return {
    cards,
    counts,
    select(filter) { buttons.find((button) => button.dataset.filter === filter).handlers.click(); },
    update(rooms) { handlers["housekeeping:updated"]({detail: rooms}); },
  };
}

test("vacant filters exclude reserved cards and keep counts correct after housekeeping updates", () => {
  const {cards, counts, select, update} = setup();
  select("clean_vacant");
  assert.deepEqual(cards.map((card) => card.hidden), [false, true, true, true, true]);
  select("dirty_vacant");
  assert.deepEqual(cards.map((card) => card.hidden), [true, true, true, true, false]);
  select("vacant");
  assert.deepEqual(cards.map((card) => card.hidden), [false, true, true, true, false]);

  update([{id: 1, status: "dirty"}, {id: 2, status: "dirty"}]);
  assert.deepEqual(cards.map((card) => card.hidden), [false, true, true, true, false]);
  assert.equal(counts.find((count) => count.dataset.count === "vacant").textContent, 2);
  assert.equal(counts.find((count) => count.dataset.count === "clean_vacant").textContent, 0);
  assert.equal(counts.find((count) => count.dataset.count === "dirty_vacant").textContent, 2);
  assert.equal(counts.find((count) => count.dataset.count === "blocked").textContent, 1);
});
