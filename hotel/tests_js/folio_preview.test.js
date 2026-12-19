const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(search = "") {
  let handler;
  let loadHandler;
  let loadOptions;
  let prints = 0;
  const printButton = {addEventListener: (event, callback) => {
    assert.equal(event, "click");
    handler = callback;
  }};
  const document = {querySelector: selector => selector === "[data-print-folio]" ? printButton : null};
  const window = {
    location: {search},
    print: () => { prints++; },
    addEventListener: (event, callback, options) => {
      assert.equal(event, "load");
      loadHandler = callback;
      loadOptions = options;
    },
  };
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/folio_preview.js"), "utf8");
  vm.runInNewContext(script, {document, window, URLSearchParams});
  return {
    click: () => handler(),
    load: () => loadHandler?.(),
    get prints() { return prints; },
    get loadOptions() { return loadOptions; },
  };
}

test("print button opens the browser print dialog", () => {
  const page = setup();
  page.load();
  assert.equal(page.prints, 0);
  page.click();
  assert.equal(page.prints, 1);
});

test("print query opens the browser print dialog on load", () => {
  const page = setup("?print=1");
  assert.equal(page.prints, 0);
  assert.equal(page.loadOptions.once, true);
  page.load();
  assert.equal(page.prints, 1);
});
