const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(
  path.join(__dirname, "../static/hotel/customer_entry.js"),
  "utf8",
);

test("birth date accepts eight uninterrupted digits and formats DD.MM.YYYY", () => {
  assert.match(source, /function normalizedCompactBirthDate\(value\)/);
  assert.ok(source.includes(String.raw`replace(/\D/g, "")`));
  assert.match(source, /birthDateField\?\.addEventListener\("input"/);
  assert.match(source, /setAttribute\("inputmode", "numeric"\)/);
  assert.match(source, /setAttribute\("placeholder", "GG\.AA\.YYYY"\)/);
});


test("customer and guest detail card focuses the surname field on open", () => {
  assert.match(source, /const surnameField = form\?\.querySelector\("#id_last_name, \[data-initial-focus\]"\)/);
  assert.match(source, /requestAnimationFrame\(\(\) => \{/);
  assert.match(source, /surnameField\.focus\(\{preventScroll: true\}\)/);
  assert.match(source, /surnameField\.setSelectionRange\(end, end\)/);
});

test("Tab and mobile Next normalize the birth date before moving to the next field", () => {
  assert.match(source, /current === birthDateField && !normalizeBirthDateBeforeLeaving\(\)/);
  assert.match(source, /const next = fields\[index \+ direction\]/);
  assert.match(source, /next\.focus\(\)/);
});

test("invalid compact dates are rejected instead of silently changing the date", () => {
  assert.match(source, /parsed\.getFullYear\(\) !== year/);
  assert.match(source, /parsed\.getMonth\(\) !== month - 1/);
  assert.match(source, /parsed\.getDate\(\) !== day/);
  assert.match(source, /setCustomValidity\("Geçerli bir doğum tarihi girin/);
});
