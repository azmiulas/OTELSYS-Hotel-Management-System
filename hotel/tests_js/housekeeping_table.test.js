const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function makeCell(value = "", key = "") {
  const cell = {
    textContent: value,
    hidden: false,
    dataset: key ? {columnKey: key} : {},
    handlers: {},
    addEventListener(name, fn) { this.handlers[name] = fn; },
    setAttribute() {},
    before(node) {
      const row = this.parentRow;
      const from = row.cells.indexOf(node);
      const to = row.cells.indexOf(this);
      if (from >= 0 && to >= 0) row.cells.splice(from, 1), row.cells.splice(to, 0, node);
    },
    after(node) {
      const row = this.parentRow;
      const from = row.cells.indexOf(node);
      const to = row.cells.indexOf(this);
      if (from >= 0 && to >= 0) row.cells.splice(from, 1), row.cells.splice(row.cells.indexOf(this) + 1, 0, node);
    },
  };
  return cell;
}

function makeRow(values) {
  const classes = new Set();
  const row = {
    cells: values.map(value => makeCell(value)),
    dataset: {},
    hidden: false,
    classList: {
      toggle(name, force) {
        if (force) classes.add(name);
        else classes.delete(name);
      },
      contains(name) { return classes.has(name); },
      remove(name) { classes.delete(name); },
    },
  };
  row.cells.forEach(cell => { cell.parentRow = row; });
  return row;
}

function makeElement(tagName) {
  return {
    tagName,
    className: "",
    type: "",
    checked: false,
    textContent: "",
    children: [],
    handlers: {},
    append(...nodes) { this.children.push(...nodes); },
    appendChild(node) { this.children.push(node); return node; },
    setAttribute() {},
    addEventListener(name, fn) { this.handlers[name] = fn; },
  };
}

function setup() {
  const handlers = {};
  const storageValues = new Map();
  const filterInputs = [
    {value: "", closest: () => ({cellIndex: 1}), addEventListener(name, fn) { handlers["type:" + name] = fn; }},
    {value: "", closest: () => ({cellIndex: 2}), addEventListener(name, fn) { handlers["room:" + name] = fn; }},
    {value: "", closest: () => ({cellIndex: 3}), addEventListener(name, fn) { handlers["status:" + name] = fn; }},
  ];
  const headerCells = [
    makeCell("", "select"),
    makeCell("Tip", "type"),
    makeCell("Oda", "room"),
    makeCell("Durum", "status"),
  ];
  headerCells.forEach(cell => { cell.parentRow = {cells: headerCells}; });
  headerCells.forEach(cell => Object.defineProperty(cell, "cellIndex", {get() { return headerCells.indexOf(this); }}));
  const headerRow = {cells: headerCells};
  const filterCells = Array.from({length: 4}, () => ({hidden: false}));
  const filterRow = {
    cells: filterCells,
    querySelectorAll: () => filterInputs,
  };
  const rows = [
    makeRow(["", "STD", "101", "Temiz"]),
    makeRow(["", "SUIT", "102", "Kirli"]),
    makeRow(["", "STD", "103", "Temiz"]),
  ];
  const body = {
    rows,
    addEventListener(name, fn) { handlers["body:" + name] = fn; },
  };
  const toolbar = {
    append(...elements) {
      for (const element of elements) {
        this.children ??= [];
        this.children.push(element);
        if (element.className === "hk-column-picker") this.picker = element;
        if (element.className === "hk-filter-count") this.count = element;
      }
    },
    appendChild(element) {
      this.children ??= [];
      this.children.push(element);
      this.count = element;
    },
  };
  const form = {querySelector: selector => selector === ".housekeeping-toolbar" ? toolbar : null};
  const table = {
    dataset: {preferenceScope: "aston:1"},
    tHead: {
      rows: [headerRow, filterRow],
      querySelector: selector => selector === "[data-housekeeping-filter-row]" ? filterRow : null,
    },
    tBodies: [body],
    get rows() { return [headerRow, filterRow, ...rows]; },
    addEventListener(name, fn) { handlers["table:" + name] = fn; },
    closest: selector => selector === "form" ? form : null,
  };
  const document = {
    querySelector: selector => selector === ".housekeeping-table" ? table : null,
    createElement: tagName => makeElement(tagName),
    addEventListener(name, fn) { handlers["document:" + name] = fn; },
  };
  const window = {
    localStorage: {
      getItem(key) { return storageValues.get(key) ?? null; },
      setItem(key, value) { storageValues.set(key, value); },
    },
  };
  const source = fs.readFileSync(path.join(__dirname, "../static/hotel/housekeeping_table.js"), "utf8");
  vm.runInNewContext(source, {document, window});
  return {filterInputs, rows, toolbar, handlers, headerCells, filterCells, storageValues};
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

test("clicking a room row highlights it and moves the row arrow marker", () => {
  const {rows, handlers} = setup();
  handlers["body:click"]({target: {closest: () => rows[1]}});
  assert.equal(rows[0].classList.contains("is-selected"), false);
  assert.equal(rows[1].classList.contains("is-selected"), true);
  assert.equal(rows[2].classList.contains("is-selected"), false);

  handlers["body:click"]({target: {closest: () => rows[2]}});
  assert.equal(rows[1].classList.contains("is-selected"), false);
  assert.equal(rows[2].classList.contains("is-selected"), true);
});

test("column chooser hides and restores a column and persists the choice per user and hotel", () => {
  const {rows, headerCells, filterCells, toolbar, storageValues} = setup();
  const chooser = toolbar.picker.children[1];
  const optionList = chooser.children[1];
  const roomCheckbox = optionList.children[1].children[0];

  roomCheckbox.checked = false;
  roomCheckbox.handlers.change();
  assert.equal(headerCells[2].hidden, true);
  assert.equal(filterCells[2].hidden, true);
  assert.equal(rows[0].cells[2].hidden, true);

  roomCheckbox.checked = true;
  roomCheckbox.handlers.change();
  assert.equal(headerCells[2].hidden, false);
  assert.equal(filterCells[2].hidden, false);
  assert.equal(rows[0].cells[2].hidden, false);

  const saved = [...storageValues.values()][0];
  assert.ok(saved.includes('"hidden":[]'));
  assert.ok(saved.includes('"aston:1"') === false); // scope is part of the storage key
  assert.ok([...storageValues.keys()][0].includes("aston:1"));
});
