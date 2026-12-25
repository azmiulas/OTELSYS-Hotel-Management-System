const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function makeRow(values) {
  return {
    cells: values.map(value => ({textContent: value})),
    dataset: {},
    hidden: false,
  };
}

function setup() {
  const handlers = {};
  const filterInputs = [
    {value: "", closest: () => ({cellIndex: 1}), addEventListener(name, fn) { handlers["type:" + name] = fn; }},
    {value: "", closest: () => ({cellIndex: 2}), addEventListener(name, fn) { handlers["room:" + name] = fn; }},
    {value: "", closest: () => ({cellIndex: 3}), addEventListener(name, fn) { handlers["status:" + name] = fn; }},
  ];
  const filterRow = {querySelectorAll: () => filterInputs};
  const rows = [
    makeRow(["", "STD", "101", "Temiz"]),
    makeRow(["", "SUIT", "102", "Kirli"]),
    makeRow(["", "STD", "103", "Temiz"]),
  ];
  const body = {rows};
  const toolbar = {appendChild(element) { this.count = element; }};
  const form = {querySelector: selector => selector === ".housekeeping-toolbar" ? toolbar : null};
  const table = {
    dataset: {},
    tHead: {querySelector: selector => selector === "[data-housekeeping-filter-row]" ? filterRow : null},
    tBodies: [body],
    closest: selector => selector === "form" ? form : null,
  };
  const document = {
    querySelector: selector => selector === ".housekeeping-table" ? table : null,
    createElement: () => ({setAttribute() {}, className: "", textContent: ""}),
    addEventListener(name, fn) { handlers["document:" + name] = fn; },
  };
  const source = fs.readFileSync(path.join(__dirname, "../static/hotel/housekeeping_table.js"), "utf8");
  vm.runInNewContext(source, {document});
  return {filterInputs, rows, toolbar, handlers};
}

test("Oda Bakım filters can be combined and cleared", () => {
  const {filterInputs, rows, toolbar, handlers} = setup();
  assert.equal(toolbar.count.textContent, "3 oda");

  filterInputs[0].value = "std";
  handlers["type:input"]();
  assert.deepEqual(rows.map(row => row.hidden), [false, true, false]);
  assert.equal(toolbar.count.textContent, "2 / 3 oda");

  filterInputs[2].value = "temiz";
  handlers["status:input"]();
  assert.deepEqual(rows.map(row => row.hidden), [false, true, false]);

  filterInputs[1].value = "103";
  handlers["room:input"]();
  assert.deepEqual(rows.map(row => row.hidden), [true, true, false]);
  assert.equal(toolbar.count.textContent, "1 / 3 oda");

  filterInputs.forEach(input => { input.value = ""; });
  handlers["type:input"]();
  assert.deepEqual(rows.map(row => row.hidden), [false, false, false]);
  assert.equal(toolbar.count.textContent, "3 oda");
});

test("live housekeeping updates reapply active filters", () => {
  const {filterInputs, rows, toolbar, handlers} = setup();
  filterInputs[2].value = "temiz";
  handlers["status:input"]();
  assert.deepEqual(rows.map(row => row.hidden), [false, true, false]);

  handlers["document:housekeeping:updated"]();
  assert.deepEqual(rows.map(row => row.hidden), [false, true, false]);
  assert.equal(toolbar.count.textContent, "2 / 3 oda");
});
