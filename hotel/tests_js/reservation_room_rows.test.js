const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup({savedCount = 0, withTotal = false, withSummary = false} = {}) {
  const control = (value, tagName = "INPUT") => ({
    value, defaultValue: value, tagName, dataset: {}, handlers: {},
    options: ["TRY", "EUR", "USD", "RO", "BB", "standard", "self_payment"].map((value) =>
      ({value, cloneNode() { return this; }})),
    add(option) { this.options.push(option); },
    addEventListener(name, handler) { this.handlers[name] = handler; },
    dispatchEvent(event) { this.handlers[event.type]?.(event); },
  });
  let planId = 0;
  const makePlan = (roomType, count, guests) => {
    const fields = {
      room_type: control(roomType), room_count: control(count),
      guest_count: control(guests), price: control("100"), currency: control("TRY"),
    };
    const removeButton = {};
    return {
      dataset: {planId: String(++planId)},
      fields,
      querySelector: (selector) => selector === "[data-room-type-remove]"
        ? removeButton : fields[selector.match(/="([^"]+)"/)?.[1]] || null,
    };
  };
  const plans = [makePlan("ECO", "1", "1")];
  const handlers = {};
  const planList = {
    dataset: {},
    querySelectorAll: () => plans,
    addEventListener: (name, handler) => { handlers[name] = handler; },
  };
  const previews = [];
  const firstGuestCell = {};
  const savedRows = Array.from({length: savedCount}, (_, index) => {
    const fields = {
      check_in: control("2026-12-10"), check_out: control("2026-12-12"),
      room_price: control("100"), room_currency: control("TRY", "SELECT"),
      daily_rates: control(""),
    };
    return {
      room: `10${index}`, fields,
      dataset: {typePlanId: "1", savedPrice: "100", savedCurrency: "TRY"},
      querySelector: (selector) => selector === "[data-room-daily-rates]" ? fields.daily_rates
        : fields[selector.match(/="([^"]+)"/)?.[1]],
    };
  });
  const body = {
    handlers: {},
    addEventListener(name, handler) { this.handlers[name] = handler; },
    querySelectorAll: (selector) => selector === "[data-room-stay]" ? savedRows : [...previews],
    querySelector: (selector) => selector === "[data-primary-room]"
      ? (savedCount ? null : {}) : firstGuestCell,
    append: (row) => {
      const index = previews.indexOf(row);
      if (index >= 0) previews.splice(index, 1);
      previews.push(row);
    },
  };
  const template = {content: {firstElementChild: {
    cloneNode: () => {
      const cells = ["room_type", "guest_count"].map((name) =>
        ({dataset: {previewValue: name}, textContent: ""}));
      const fields = Object.fromEntries(["check_in", "check_out", "board", "price",
        "currency", "credit_type", "payment_type"].map((name) => {
        const field = control("", ["board", "currency", "credit_type", "payment_type"].includes(name) ? "SELECT" : "INPUT");
        field.dataset.previewField = name;
        return [name, field];
      }));
      fields.position = control("");
      fields.daily_rates = control("");
      const row = {
        dataset: {}, fields,
        roomDisplay: {textContent: ""},
        querySelector: (selector) => selector === "[data-room-number-display]" ? row.roomDisplay
          : selector === "[data-room-daily-rates]" ? fields.daily_rates
          : fields[selector.match(/="new_room_([^"]+)"/)?.[1]],
        querySelectorAll: (selector) => selector === "[data-preview-value]" ? cells
          : Object.values(fields).filter((field) => field.dataset.previewField),
        remove: () => {
          const index = previews.indexOf(row);
          if (index >= 0) previews.splice(index, 1);
        },
        value: (name) => fields[name]?.value ?? cells.find((cell) => cell.dataset.previewValue === name).textContent,
      };
      return row;
    },
  }}};
  const notice = {};
  const total = {textContent: ""};
  const footer = {querySelector: () => total};
  const summaryBody = {children: [], replaceChildren(...children) { this.children = children; }};
  const summaryTotals = [{}, {}];
  const incomplete = {};
  const summary = {
    dataset: {emptyLabel: "No prices"},
    querySelector: () => summaryBody,
    querySelectorAll: () => summaryTotals,
  };
  const elements = Object.fromEntries(Object.entries({
    room_type: "ECO", room_count: "1", guest_count: "1", price: "100", currency: "TRY",
    check_in: "2026-12-10", check_out: "2026-12-12", board: "BB",
    credit_type: "standard", payment_type: "self_payment",
  }).map(([name, value]) => [name, control(value)]));
  const form = {
    elements,
    querySelector: (selector) => ({
      "[data-room-type-plan-list]": planList,
      "[data-room-assignment-rows]": body,
      "[data-room-assignment-preview]": template,
      "[data-room-preview-notice]": notice,
      "[data-room-total-footer]": withTotal ? footer : null,
      "[data-daily-price-summary]": withSummary ? summary : null,
      "[data-price-control-incomplete]": incomplete,
    })[selector],
    querySelectorAll: (selector) => selector === "[data-room-stay]" ? savedRows
      : selector === "[data-room-preview]" ? previews : [],
  };
  const document = {
    documentElement: {lang: "en-US"},
    querySelector: (selector) => selector === "[data-reservation-form]" ? form : null,
    createElement: () => ({
      dataset: {}, children: [], append(child) { this.children.push(child); },
    }),
  };
  vm.runInNewContext(
    fs.readFileSync(path.join(__dirname, "../static/hotel/reservation_rate_plans.js"), "utf8"),
    {document, Event: class { constructor(type) { this.type = type; } }},
  );
  return {plans, previews, notice, savedRows, firstGuestCell, elements, makePlan, total,
    summaryBody, summaryTotals, incomplete,
    roomInput: () => body.handlers.input(),
    roomChange: () => body.handlers.change(),
    update: () => handlers.input()};
}

test("room quantity immediately adds separate unassigned rows and distributes guests", () => {
  const page = setup();
  page.plans[0].fields.room_count.value = "2";
  page.plans[0].fields.guest_count.value = "3";
  page.update();
  assert.equal(page.previews.length, 2);
  assert.equal(page.previews[0].value("guest_count"), 2);
  assert.equal(page.previews[1].value("guest_count"), 1);
  assert.equal(page.previews[0].value("room_type"), "ECO");
  assert.equal(page.notice.hidden, false);
  page.plans[0].fields.room_count.value = "1";
  page.update();
  assert.equal(page.previews.length, 1);
  assert.equal(page.notice.hidden, true);
});

test("adding two rooms preserves assigned rooms and mirrors the new room type", () => {
  const page = setup({savedCount: 1});
  page.plans.push(page.makePlan("STD", "2", "4"));
  page.update();
  assert.equal(page.previews.length, 2);
  assert.equal(page.savedRows[0].room, "100");
  for (const row of page.previews) {
    assert.equal(row.value("room_type"), "STD");
    assert.equal(row.value("guest_count"), 2);
    assert.equal(row.value("price"), "100");
  }
  page.elements.check_out.value = "2026-12-15";
  page.elements.check_out.handlers.change();
  assert.equal(page.previews[0].value("check_out"), "2026-12-15");
});

test("adding a room redistributes only unoccupied guest slots", () => {
  const page = setup({savedCount: 1});
  page.savedRows[0].dataset.guestCount = "2";
  page.savedRows[0].dataset.guestMin = "1";
  page.plans[0].fields.room_count.value = "2";
  page.plans[0].fields.guest_count.value = "2";
  page.update();
  assert.equal(page.savedRows[0].dataset.previewGuestCount, "1");
  assert.equal(page.previews[0].value("guest_count"), 1);
  page.savedRows[0].dataset.guestMin = "2";
  page.update();
  assert.equal(page.savedRows[0].dataset.previewGuestCount, "2");
  assert.equal(page.previews[0].value("guest_count"), 0);
});

test("invalid room quantities do not create phantom rows", () => {
  const page = setup();
  for (const value of ["", "-1", "1.5", "65536"]) {
    page.plans[0].fields.room_count.value = value;
    page.update();
    assert.equal(page.previews.length, 0);
  }
});

test("editing a new room preserves its own price, board and dates and updates the total", () => {
  const page = setup({withTotal: true});
  page.plans[0].fields.room_count.value = "2";
  page.plans[0].fields.guest_count.value = "3";
  page.update();
  assert.equal(page.total.textContent, "400.00 TRY");
  const room = page.previews[1];
  room.fields.price.value = "150";
  room.fields.check_out.value = "2026-12-13";
  room.fields.board.value = "RO";
  page.roomInput();
  assert.equal(page.total.textContent, "650.00 TRY");
  page.plans[0].fields.price.value = "110";
  page.update();
  assert.equal(page.previews[1], room);
  assert.equal(room.fields.price.value, "150");
  assert.equal(room.fields.check_out.value, "2026-12-13");
  assert.equal(room.fields.board.value, "RO");
  assert.equal(page.total.textContent, "670.00 TRY");
});

test("editing a saved room changes only its own contribution to the total", () => {
  const page = setup({savedCount: 2, withTotal: true});
  page.plans[0].fields.room_count.value = "2";
  page.update();
  assert.equal(page.total.textContent, "400.00 TRY");
  page.savedRows[0].fields.room_price.value = "150";
  page.roomInput();
  assert.equal(page.total.textContent, "500.00 TRY");
  assert.equal(page.savedRows[1].fields.room_price.value, "100");
  page.savedRows[0].fields.check_out.value = "2026-12-13";
  page.roomInput();
  assert.equal(page.total.textContent, "650.00 TRY");
  page.savedRows[0].fields.room_currency.value = "EUR";
  page.roomInput();
  assert.equal(page.total.textContent, "450.00 EUR · 200.00 TRY");
});

test("unsaved room nightly drafts change only their own totals and survive other edits", () => {
  const page = setup({withTotal: true});
  page.plans[0].fields.room_count.value = "2";
  page.update();
  const room = page.previews[0];
  room.fields.daily_rates.value = JSON.stringify({
    enabled: true, channel_room_type: "ECO", rates: [
      {service_date: "2026-12-10", currency: "TRY", amount: "120", is_free: false},
      {service_date: "2026-12-11", currency: "TRY", amount: "140", is_free: false},
    ],
  });
  page.roomInput();
  assert.equal(page.total.textContent, "460.00 TRY");
  assert.equal(page.previews[1].fields.daily_rates.value, "");
  page.plans[0].fields.guest_count.value = "3";
  page.update();
  assert.equal(page.total.textContent, "460.00 TRY");
  assert.equal(JSON.parse(room.fields.daily_rates.value).rates[1].amount, "140");
  room.fields.check_out.value = "2026-12-13";
  page.roomInput();
  assert.equal(page.total.textContent, "—");
});

test("saved room nightly drafts use edited dates without a preliminary save", () => {
  const page = setup({savedCount: 2, withTotal: true});
  page.plans[0].fields.room_count.value = "2";
  page.update();
  const room = page.savedRows[0];
  room.fields.check_out.value = "2026-12-13";
  room.fields.daily_rates.value = JSON.stringify({
    enabled: true, channel_room_type: "ECO", rates: [
      {service_date: "2026-12-10", currency: "TRY", amount: "120", is_free: false},
      {service_date: "2026-12-11", currency: "TRY", amount: "140", is_free: false},
      {service_date: "2026-12-12", currency: "TRY", amount: "160", is_free: false},
    ],
  });
  page.roomInput();
  assert.equal(page.total.textContent, "620.00 TRY");
  assert.equal(page.savedRows[1].fields.daily_rates.value, "");
});

test("increasing an earlier room type preserves later room drafts and their own pricing", () => {
  const page = setup({savedCount: 2, withTotal: true});
  page.plans[0].fields.room_count.value = "2";
  page.plans.push(page.makePlan("STD", "1", "1"));
  page.update();
  const laterRoom = page.previews[0];
  laterRoom.fields.daily_rates.value = JSON.stringify({
    enabled: true, channel_room_type: "STD", rates: [
      {service_date: "2026-12-10", currency: "TRY", amount: "150", is_free: false},
      {service_date: "2026-12-11", currency: "TRY", amount: "160", is_free: false},
    ],
  });
  page.plans[0].fields.room_count.value = "3";
  page.update();
  assert.equal(page.previews.length, 2);
  assert.equal(page.previews[0].value("room_type"), "ECO");
  assert.equal(page.previews[1], laterRoom);
  assert.equal(laterRoom.fields.position.value, "4");
  assert.equal(laterRoom.value("room_type"), "STD");
  assert.equal(JSON.parse(laterRoom.fields.daily_rates.value).rates[0].amount, "150");
  assert.equal(page.total.textContent, "910.00 TRY");
});

test("price control immediately reflects new rooms, assignments, dates, prices and currencies", () => {
  const page = setup({withSummary: true});
  const rendered = () => page.summaryBody.children.map((row) => row.children.map((cell) => cell.textContent));
  assert.deepEqual(rendered().map((row) => [...row]), [
    ["ECO", "", "10.12.2026", "100.00", "TL", "100.00"],
    ["", "", "11.12.2026", "100.00", "TL", "100.00"],
  ]);
  page.plans.push(page.makePlan("STD", "1", "1"));
  page.update();
  const second = page.previews[1];
  second.roomDisplay.textContent = "102";
  second.fields.check_out.value = "2026-12-13";
  second.fields.price.value = "150";
  second.fields.currency.value = "EUR";
  page.roomChange();
  assert.deepEqual(rendered().map((row) => [...row]).slice(2), [
    ["STD", "102", "10.12.2026", "150.00", "EUR", "150.00"],
    ["", "", "11.12.2026", "150.00", "EUR", "150.00"],
    ["", "", "12.12.2026", "150.00", "EUR", "150.00"],
  ]);
  assert.equal(page.summaryTotals[0].textContent, "450.00 EUR · 200.00 TL");
  assert.equal(page.summaryTotals[1].textContent, page.summaryTotals[0].textContent);
  assert.equal(page.incomplete.hidden, true);
  page.plans.pop();
  page.update();
  assert.equal(rendered().length, 2);
});

test("price control shows nightly drafts and suppresses incomplete totals", () => {
  const page = setup({withSummary: true});
  const room = page.previews[0];
  room.fields.daily_rates.value = JSON.stringify({
    enabled: true, channel_room_type: "ECO", rates: [
      {service_date: "2026-12-10", currency: "TRY", amount: "120", is_free: false},
      {service_date: "2026-12-11", currency: "EUR", amount: "140", is_free: false},
    ],
  });
  page.roomInput();
  assert.equal(page.summaryBody.children[0].children[3].textContent, "120.00");
  assert.equal(page.summaryTotals[0].textContent, "140.00 EUR · 120.00 TL");
  room.fields.check_out.value = "2026-12-13";
  page.roomInput();
  assert.equal(page.summaryBody.children[2].children[3].textContent, "—");
  assert.equal(page.summaryTotals[0].textContent, "—");
  assert.equal(page.summaryTotals[1].textContent, "—");
  assert.equal(page.incomplete.hidden, false);
});

test("price control reflects saved rates and invalid room edits independently", () => {
  const page = setup({savedCount: 2, withSummary: true});
  page.plans[0].fields.room_count.value = "2";
  page.plans[0].dataset.dailyRateEnabled = "true";
  page.plans[0].dataset.dailyRates = JSON.stringify({
    "2026-12-10": {amount: "120", currency: "TRY"},
    "2026-12-11": {amount: "130", currency: "TRY"},
  });
  page.update();
  assert.equal(page.summaryTotals[0].textContent, "500.00 TL");
  page.savedRows[1].fields.room_price.value = "";
  page.roomInput();
  assert.equal(page.summaryBody.children[2].children[3].textContent, "—");
  assert.equal(page.summaryTotals[0].textContent, "—");
  assert.equal(page.summaryBody.children[0].children[3].textContent, "120.00");
});
