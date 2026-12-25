const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function makeClassList() {
  const values = new Set();
  return {
    add(value) { values.add(value); },
    remove(value) { values.delete(value); },
    contains(value) { return values.has(value); },
  };
}

function makeCell(label, attributes = {}) {
  const cell = {
    textContent: label,
    dataset: attributes,
    classList: makeClassList(),
    handlers: {},
    appended: [],
    draggable: false,
    addEventListener(name, callback) { this.handlers[name] = callback; },
    setAttribute() {},
    removeAttribute() {},
    append(node) { this.appended.push(node); },
    before(node) {
      const row = this.parentRow;
      const movingIndex = row.cells.indexOf(node);
      if (movingIndex < 0) return;
      row.cells.splice(movingIndex, 1);
      const targetIndex = row.cells.indexOf(this);
      row.cells.splice(targetIndex, 0, node);
    },
    after(node) {
      const row = this.parentRow;
      const movingIndex = row.cells.indexOf(node);
      if (movingIndex < 0) return;
      row.cells.splice(movingIndex, 1);
      const targetIndex = row.cells.indexOf(this);
      row.cells.splice(targetIndex + 1, 0, node);
    },
  };
  return cell;
}

function makeRow(labels, attributes = []) {
  const row = {cells: labels.map((label, index) => makeCell(label, attributes[index] || {}))};
  row.cells.forEach(cell => { cell.parentRow = row; });
  return row;
}

function setup() {
  const header = makeRow(["Seç", "Tip", "Temiz"], [
    {columnKey: "select"},
    {columnKey: "type"},
    {columnKey: "clean_action", noColumnControls: "true", columnMovable: "true"},
  ]);
  const filter = makeRow(["", "Tip filtresi", ""]);
  const data = makeRow(["", "STD", "✓"]);
  const body = {rows: [data], append() {}};
  const table = {
    dataset: {},
    tHead: {rows: [header], },
    tBodies: [body],
    get rows() { return [header, filter, ...body.rows]; },
  };
  const document = {
    querySelectorAll() { return [table]; },
    createElement() {
      return {
        className: "",
        setAttribute() {},
        addEventListener() {},
        removeEventListener() {},
      };
    },
  };
  const source = fs.readFileSync(path.join(__dirname, "../static/hotel/table_columns.js"), "utf8");
  vm.runInNewContext(source, {document});
  return {header, filter, data};
}

test("housekeeping action-only columns remain draggable without resize or sort controls", () => {
  const {header} = setup();
  const actionHeader = header.cells[2];

  assert.equal(actionHeader.draggable, true);
  assert.equal(actionHeader.classList.contains("otelsys-column-movable-only"), true);
  assert.equal(actionHeader.classList.contains("otelsys-column-sortable"), false);
  assert.equal(actionHeader.appended.length, 0);
});

test("dragging a housekeeping action column moves its header, filter and data cells together", () => {
  const {header, filter, data} = setup();
  const actionHeader = header.cells[2];
  const targetHeader = header.cells[1];
  const transfer = {
    value: "",
    effectAllowed: "",
    setData(_type, value) { this.value = value; },
    getData() { return this.value; },
  };

  actionHeader.handlers.dragstart({dataTransfer: transfer});
  targetHeader.handlers.drop({preventDefault() {}, dataTransfer: transfer});

  assert.deepEqual(header.cells.map(cell => cell.textContent), ["Seç", "Temiz", "Tip"]);
  assert.deepEqual(filter.cells.map(cell => cell.textContent), ["", "", "Tip filtresi"]);
  assert.deepEqual(data.cells.map(cell => cell.textContent), ["", "✓", "STD"]);
});
