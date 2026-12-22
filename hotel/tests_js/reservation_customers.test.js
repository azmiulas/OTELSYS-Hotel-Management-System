const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(
  path.join(__dirname, "../static/hotel/reservation_customers.js"),
  "utf8",
);

test("guest detail changes keep their existing autosave and cross-screen update flow", () => {
  assert.match(source, /function bindGuestField\(input\)/);
  assert.match(source, /input\.addEventListener\("blur", async/);
  assert.match(source, /fetch\(input\.closest\("\[data-guest-edit-row\]"\)\.dataset\.updateUrl/);
  assert.match(source, /input\.dataset\.guestField/);
  assert.match(source, /room\.dataset\.guestMin/);
});

test("removing a blank guest slot does not submit or navigate the reservation form", () => {
  assert.match(source, /document\.addEventListener\("click", async/);
  assert.match(source, /target\?\.closest\("\[data-guest-remove\]"\)/);
  assert.match(source, /fetch\(removeUrl/);
  assert.match(source, /new FormData\(guestRemoveForm\)/);
  assert.match(source, /currentTable\.replaceWith\(replacement\)/);
  assert.doesNotMatch(source, /guestRemoveForm\.requestSubmit\(\)/);
  assert.doesNotMatch(source, /window\.location\.(?:reload|assign|replace)/);
});

test("row deletion updates only the customer table and retains the outer reservation toolbar", () => {
  assert.match(source, /querySelectorAll\("table\.reservation-customer-table"\)/);
  assert.match(source, /currentTable\.replaceWith\(replacement\)/);
  assert.match(source, /replacement\.querySelectorAll\("\[data-guest-field\]"\)\.forEach\(bindGuestField\)/);
  assert.doesNotMatch(source, /reservationForm\.submit\(/);
  assert.doesNotMatch(source, /reservationForm\.requestSubmit\(/);
});
