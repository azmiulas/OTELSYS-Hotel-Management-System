const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(response) {
  const handlers = {};
  const rowHandlers = {};
  const row = {
    hidden: false, cells: [{textContent: "Ada"}],
    dataset: {rooms: "", credit: "standard", history: "", selectUrl: "/assign/", customerId: "7"},
    classList: {toggle() {}, contains: () => false, remove() {}},
    addEventListener: (name, handler) => { rowHandlers[name] = handler; },
  };
  const button = {
    disabled: true, dataset: {},
    addEventListener: (_, handler) => { handlers.select = handler; },
  };
  const error = {hidden: true};
  const room = {value: "", addEventListener() {}};
  const elements = {
    "#room-filter": room, "#customer-count": {textContent: ""},
    "#select-customer": button, ".credit-panel": {textContent: ""},
    "[data-customer-assignment-form]": {},
    "#customer-selection-error": error,
    ".customer-search": {dataset: {customerError: "Save failed"}},
  };
  let destination = "";
  let request;
  const root = {
    dataset: {customerError: "Save failed"},
    querySelectorAll: selector => selector === "[data-customer-row]" ? [row] : [],
    querySelector: selector => elements[selector] || null,
  };
  const document = {
    querySelectorAll: selector => selector === "[data-customer-row]" ? [row] : [],
    querySelector: selector => selector === ".registered-shell" ? root : elements[selector] || null,
    addEventListener() {},
    createElement: () => ({addEventListener() {}, classList: {}}),
  };
  class FormDataStub {
    constructor() { return [["csrfmiddlewaretoken", "csrf-token"]]; }
  }
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/customer_search.js"), "utf8");
  vm.runInNewContext(script, {
    document, URLSearchParams, FormData: FormDataStub,
    window: {location: {assign: value => { destination = value; }}},
    fetch: async (url, options) => {
      request = {url, options};
      return response;
    },
  });
  return {
    rowHandlers, button, error,
    clickSelect: () => handlers.select(),
    get destination() { return destination; },
    get request() { return request; },
  };
}

test("customer selection posts the chosen profile and returns to the customer tab", async () => {
  const page = setup({
    ok: true, headers: {get: () => "application/json"},
    json: async () => ({redirect_url: "/reservations/1/screen/?tab=customers"}),
  });
  page.rowHandlers.click();
  await page.clickSelect();
  assert.equal(page.request.url, "/assign/");
  assert.equal(page.request.options.method, "POST");
  assert.equal(new URLSearchParams(page.request.options.body).get("csrfmiddlewaretoken"), "csrf-token");
  assert.equal(new URLSearchParams(page.request.options.body).get("customer"), "7");
  assert.equal(page.destination, "/reservations/1/screen/?tab=customers");
});

test("selection failures are shown and the action can be retried", async () => {
  const page = setup({
    ok: false, headers: {get: () => "application/json"},
    json: async () => ({error: "Conflict"}),
  });
  page.rowHandlers.click();
  await page.clickSelect();
  assert.equal(page.error.textContent, "Conflict");
  assert.equal(page.error.hidden, false);
  assert.equal(page.button.disabled, false);
});
