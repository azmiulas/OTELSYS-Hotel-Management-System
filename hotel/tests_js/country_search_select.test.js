const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(
  path.join(__dirname, "../static/hotel/country_search_select.js"),
  "utf8",
);

test("Türkiye's internal TC code is not confused with Turks and Caicos", () => {
  assert.match(source, /TC:"TR"/);
  assert.match(source, /if\(code==="TC"\|\|code==="TR"\)return "Türkiye"/);
});

test("the real Turks and Caicos ISO alpha-3 code remains mapped separately", () => {
  assert.match(source, /TC:TCA/);
  assert.match(source, /const countryEnglishName=/);
});

test("country autocomplete filters by English country names and ISO alpha-3 aliases", () => {
  assert.match(source, /const activeIso3=o=>/);
  assert.match(source, /const searchAliases=o=>/);
  assert.match(source, /countryEnglishName\(o\)/);
  assert.match(source, /norm\(activeIso3\(o\)\)/);
  assert.match(source, /searchAliases\(o\)\.some/);
  assert.match(source, /PK:PAK/);
});
