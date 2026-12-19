const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(fetch) {
  const handlers = {};
  const input = {
    value: "Ada", disabled: false, dataset: {guestField: "first_name"},
    addEventListener: (name, handler) => { handlers[name] = handler; },
    closest: () => ({dataset: {updateUrl: "/guest/field/"}}),
    blur: () => { input.blurred = true; },
  };
  let removeHandler;
  const removeButton = {
    dataset: {url: "/guest/remove/"},
    addEventListener: (_, handler) => { removeHandler = handler; },
  };
  let submitted = false;
  const removeForm = {requestSubmit: () => { submitted = true; }};
  const status = {hidden: true, dataset: {error: "Save failed"}};
  const document = {
    addEventListener() {},
    querySelector: (selector) => ({
      "[data-guest-edit-status]": status,
      "[data-guest-remove-form]": removeForm,
      '[data-reservation-form] input[name="csrfmiddlewaretoken"]': {value: "csrf"},
    })[selector],
    querySelectorAll: (selector) => selector === "[data-guest-field]" ? [input]
      : selector === "[data-guest-remove]" ? [removeButton] : [],
  };
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/reservation_customers.js"), "utf8");
  vm.runInNewContext(script, {document, fetch, URLSearchParams});
  return {
    input, status, handlers,
    clickRemove: () => removeHandler(),
    get removeAction() { return removeForm.action; },
    get submitted() { return submitted; },
  };
}

test("saves on blur using the last saved value, and Enter does not submit the form", async () => {
  let request;
  const page = setup(async (url, options) => {
    request = {url, options};
    return {ok: true, headers: {get: () => "application/json"}, json: async () => ({value: "Yeni"})};
  });

  test("M.Sil submits through the shared confirmation form", () => {
    const page = setup(async () => {});
    page.clickRemove();
    assert.equal(page.removeAction, "/guest/remove/");
    assert.equal(page.submitted, true);
  });
  let prevented = false;
  page.handlers.keydown({key: "Enter", preventDefault: () => { prevented = true; }});
  assert.equal(prevented, true);
  assert.equal(page.input.blurred, true);
  page.input.value = " Yeni ";
  await page.handlers.blur();
  assert.equal(request.url, "/guest/field/");
  assert.equal(request.options.body.get("expected"), "Ada");
  assert.equal(request.options.body.get("value"), "Yeni");
  assert.equal(page.input.value, "Yeni");
  assert.equal(page.input.disabled, false);
});

test("shows conflicts or non-JSON failures and restores the last saved value", async () => {
  for (const response of [
    {ok: false, headers: {get: () => "application/json"}, json: async () => ({error: "Conflict"})},
    {ok: true, headers: {get: () => "text/html"}},
  ]) {
    const page = setup(async () => response);
    page.input.value = "Yeni";
    await page.handlers.blur();
    assert.equal(page.input.value, "Ada");
    assert.equal(page.input.disabled, false);
    assert.equal(page.status.hidden, false);
    assert.equal(page.status.textContent, response.ok ? "Save failed" : "Conflict");
  }
});
