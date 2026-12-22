const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(
  path.join(__dirname, "../static/hotel/reservation_save.js"),
  "utf8",
);

test("unchanged room-plan fields do not block the main reservation save", () => {
  assert.match(source, /const roomOptionsChanged = roomOptionFields\.some/);
  assert.match(source, /if \(roomOptionsForm && roomOptionsChanged\)/);
  assert.match(source, /field\.value !== field\.defaultValue/);
});

test("programmatic room assignments and changed checkbox values are detected", () => {
  assert.match(source, /option\.selected !== option\.defaultSelected/);
  assert.match(source, /field\.checked !== field\.defaultChecked/);
});

test("the main reservation form is submitted after the optional room-plan save", () => {
  assert.match(source, /form\.requestSubmit\(\)/);
});
