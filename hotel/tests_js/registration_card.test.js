const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup(response) {
  let handler;
  let clicked = false;
  const button = {
    dataset: {pdfUrl: "?format=pdf", error: "error", success: "success"},
    addEventListener: (_, callback) => { handler = callback; },
  };
  const message = {hidden: true};
  const text = {};
  const fallback = {hidden: true, href: "mailto:?subject=Form"};
  const link = {click: () => { clicked = true; }, remove() {}};
  const elements = {
    "[data-card-email]": button, "[data-card-email-message]": message,
    "[data-card-email-text]": text, "[data-card-email-fallback]": fallback,
  };
  const document = {
    querySelector: (selector) => elements[selector],
    createElement: () => link,
    body: {append() {}},
  };
  const window = {location: {href: ""}};
  const URL = {createObjectURL: () => "blob:test", revokeObjectURL() {}};
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/registration_card.js"), "utf8");
  vm.runInNewContext(script, {
    document, window, URL, fetch: async () => response,
    setTimeout() {}, console: {error() {}},
  });
  return {click: () => handler(), button, message, text, fallback, window, link, get clicked() { return clicked; }};
}

test("downloads PDF before opening email and keeps a fallback link", async () => {
  const page = setup({
    status: 200, ok: true, headers: {get: () => "application/pdf"},
    blob: async () => ({}),
  });
  await page.click();
  assert.equal(page.clicked, true);
  assert.equal(page.link.href, "blob:test");
  assert.equal(page.window.location.href, "mailto:?subject=Form");
  assert.equal(page.text.textContent, "success");
  assert.equal(page.fallback.hidden, false);
  assert.equal(page.button.disabled, false);
});

test("unsupported characters and failed downloads do not open email", async () => {
  const page = setup({status: 422, text: async () => "unsupported"});
  await page.click();
  assert.equal(page.text.textContent, "unsupported");
  assert.equal(page.clicked, false);
  assert.equal(page.fallback.hidden, true);
  assert.equal(page.window.location.href, "");
  const login = setup({status: 200, ok: true, headers: {get: () => "text/html"}});
  await login.click();
  assert.equal(login.text.textContent, "error");
  assert.equal(login.clicked, false);
  assert.equal(login.window.location.href, "");
});
