const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(response) {
  const rowHandlers = {};
  const handlers = {};
  const detailNodes = {};
  const makeNode = () => ({
    textContent: "",
    hidden: false,
    disabled: false,
    dataset: {},
    value: "",
    options: [],
    selectedIndex: 0,
    classList: {
      toggle() {},
      contains: () => false,
      remove() {},
    },
    replaceChildren() {},
    append() {},
    addEventListener(name, handler) { handlers[name] = handler; },
    setAttribute() {},
  });

  const row = {
    hidden: false,
    textContent: "Ada",
    dataset: {
      rooms: "",
      credit: "standard",
      history: "",
      selectUrl: "/assign/",
      customerId: "7",
      name: "Ada",
      birth: "",
      gender: "",
      country: "",
      document: "",
      email: "",
      phone: "",
      member: "0",
      vip: "0",
      description: "",
      creditDescription: "",
    },
    classList: { toggle() {}, contains: () => false, remove() {} },
    addEventListener: (name, handler) => { rowHandlers[name] = handler; },
    querySelector: () => null,
  };

  const button = {
    disabled: true,
    dataset: {},
    addEventListener: (_, handler) => { handlers.select = handler; },
  };
  const error = { hidden: true, textContent: "" };
  const room = { value: "", addEventListener() {} };
  const count = makeNode();
  const total = makeNode();
  const pageInfo = makeNode();
  const pagination = makeNode();
  const assignmentForm = {};
  const selectionError = error;
  const root = {
    dataset: { customerError: "Save failed" },
    querySelectorAll: selector => {
      if (selector === "[data-customer-row]") return [row];
      if (selector === "[data-history-panel]") return [];
      return [];
    },
    querySelector: selector => {
      const elements = {
        "#room-filter": room,
        "#customer-count": count,
        "#visible-customer-total": total,
        "#customer-page-info": pageInfo,
        "#customer-pagination": pagination,
        "#select-customer": button,
        "[data-customer-assignment-form]": assignmentForm,
        "#customer-selection-error": selectionError,
      };
      if (selector === "#detail-requests") {
        return detailNodes[selector] ||= makeNode();
      }
      if (selector.startsWith("#detail-")) {
        return detailNodes[selector] ||= makeNode();
      }
      return elements[selector] || null;
    },
  };

  let openerReloaded = false;
  let openerFocused = false;
  let windowClosed = false;
  let request;
  const document = {
    querySelector: selector => selector === ".registered-shell" ? root : null,
    createElement: () => makeNode(),
    addEventListener() {},
  };
  class FormDataStub {
    constructor() { return [["csrfmiddlewaretoken", "csrf-token"]]; }
  }
  const script = fs.readFileSync(
    path.join(__dirname, "../static/hotel/customer_search.js"),
    "utf8"
  );

  vm.runInNewContext(script, {
    document,
    URLSearchParams,
    FormData: FormDataStub,
    window: {
      confirm: () => true,
      opener: {
        closed: false,
        location: { reload: () => { openerReloaded = true; } },
        focus: () => { openerFocused = true; },
      },
      close: () => { windowClosed = true; },
      location: { assign() {} },
    },
    fetch: async (url, options) => {
      request = { url, options };
      return response;
    },
  });

  return {
    rowHandlers,
    button,
    error,
    clickSelect: () => handlers.select(),
    get request() { return request; },
    get openerReloaded() { return openerReloaded; },
    get openerFocused() { return openerFocused; },
    get windowClosed() { return windowClosed; },
  };
}

test("customer selection posts the chosen profile and refreshes the opener", async () => {
  const page = setup({
    ok: true,
    headers: { get: () => "application/json" },
    json: async () => ({ redirect_url: "/reservations/1/screen/?tab=customers" }),
  });

  page.rowHandlers.click();
  await page.clickSelect();

  assert.equal(page.request.url, "/assign/");
  assert.equal(page.request.options.method, "POST");
  assert.equal(
    new URLSearchParams(page.request.options.body).get("csrfmiddlewaretoken"),
    "csrf-token"
  );
  assert.equal(new URLSearchParams(page.request.options.body).get("customer"), "7");
  assert.equal(page.openerReloaded, true);
  assert.equal(page.openerFocused, true);
  assert.equal(page.windowClosed, true);
});

test("selection failures are shown and the action can be retried", async () => {
  const page = setup({
    ok: false,
    headers: { get: () => "application/json" },
    json: async () => ({ error: "Conflict" }),
  });

  page.rowHandlers.click();
  await page.clickSelect();

  assert.equal(page.error.textContent, "Conflict");
  assert.equal(page.error.hidden, false);
  assert.equal(page.button.disabled, false);
});
