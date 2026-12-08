const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

test("print button opens the browser print dialog", () => {
  let handler;
  let prints = 0;
  const document = {querySelector: () => ({addEventListener: (event, callback) => {
    assert.equal(event, "click");
    handler = callback;
  }})};
  const window = {print: () => { prints++; }};
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/folio_preview.js"), "utf8");
  vm.runInNewContext(script, {document, window});
  handler();
  assert.equal(prints, 1);
});
