const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(
  path.join(__dirname, "../static/hotel/reservation_customers.js"),
  "utf8",
);

test("guest detail edits are queued and saved only with the main reservation submit", () => {
  assert.match(source, /data-guest-dirty/);
  assert.match(source, /savePendingGuestFields/);
  assert.match(source, /reservationForm\?\.addEventListener\("submit"/);
  assert.match(source, /reservationForm\.requestSubmit\(\)/);
  assert.doesNotMatch(source, /addEventListener\("blur"/);
  assert.doesNotMatch(source, /input\.addEventListener\("blur"/);
});

test("removing a guest row uses fetch and does not submit or reload the reservation form", () => {
  assert.match(source, /fetch\(removeUrl/);
  assert.match(source, /new FormData\(guestRemoveForm\)/);
  assert.match(source, /replaceChildren/);
  assert.doesNotMatch(source, /guestRemoveForm\.requestSubmit\(\)/);
  assert.doesNotMatch(source, /window\.location\.(?:reload|assign|replace)/);
});

test("the customer toolbar is outside the table update scope", () => {
  assert.match(source, /customerTables\(freshPanel\)/);
  assert.match(source, /table\.querySelector\("tbody"\)\.replaceChildren/);
});
