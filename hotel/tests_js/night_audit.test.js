const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup({status = "Check-in", hasPayment = "false"} = {}) {
  const handlers = {};
  const row = {
    dataset: {
      reservationId: "42",
      reservationStatus: status,
      hasPayment,
      reservationUrl: "/reservations/42/screen/?tab=customers",
    },
    classList: {toggle() {}},
    addEventListener: (event, handler) => { handlers[`row-${event}`] = handler; },
    querySelector: () => radio,
  };
  const radio = {
    checked: false,
    addEventListener: (event, handler) => { handlers[`radio-${event}`] = handler; },
  };
  const tab = {
    dataset: {auditTab: "missing"},
    setAttribute() {},
    addEventListener: (event, handler) => { handlers[`tab-${event}`] = handler; },
  };
  const panel = {dataset: {auditPanel: "missing"}, hidden: false};
  const reservationButton = {
    disabled: true,
    addEventListener: (event, handler) => { handlers[`reservation-${event}`] = handler; },
  };
  const actionInput = {value: ""};
  const reservationInput = {value: ""};
  let submitted = 0;
  const actionForm = {
    querySelector: selector => selector.includes('"action"') ? actionInput : reservationInput,
    requestSubmit: () => { submitted++; },
  };
  let destination = "";
  const workspace = {
    querySelectorAll: selector => ({
      "[data-audit-tab]": [tab],
      "[data-audit-panel]": [panel],
      "[data-audit-row]": [row],
    })[selector] || [],
  };
  const cancelButton = {
    dataset: {auditAction: "cancel_no_show"},
    disabled: true,
    addEventListener: (event, handler) => { handlers[`cancel-${event}`] = handler; },
  };
  const markNoShowButton = {
    dataset: {auditAction: "mark_no_show"},
    disabled: true,
    addEventListener: (event, handler) => { handlers[`mark-${event}`] = handler; },
  };
  const document = {
    querySelector: selector => ({
      "[data-audit-workspace]": workspace,
      "#audit-selected-action": actionForm,
      "[data-audit-open-reservation]": reservationButton,
    })[selector] || null,
    querySelectorAll: selector => selector === "[data-audit-action]"
      ? [cancelButton, markNoShowButton]
      : [],
  };
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/night_audit.js"), "utf8");
  vm.runInNewContext(script, {
    document,
    window: {location: {assign: value => { destination = value; }}},
  });
  return {
    row, handlers, reservationButton, actionInput, reservationInput,
    cancelButton, markNoShowButton,
    get destination() { return destination; },
    get submitted() { return submitted; },
  };
}

test("selected missing-customer row opens its reservation customer tab", () => {
  const page = setup();
  page.handlers["row-click"]({target: {}});
  assert.equal(page.reservationButton.disabled, false);
  page.handlers["reservation-click"]();
  assert.equal(page.destination, "/reservations/42/screen/?tab=customers");
});

test("unpaid no-show selection enables cancellation but not channel no-show", () => {
  const page = setup({status: "Rezervasyon"});
  page.handlers["row-click"]({target: {}});
  assert.equal(page.cancelButton.disabled, false);
  assert.equal(page.markNoShowButton.disabled, true);
  page.handlers["cancel-click"]();
  assert.equal(page.actionInput.value, "cancel_no_show");
  assert.equal(page.reservationInput.value, "42");
  assert.equal(page.submitted, 1);
});

test("paid no-show selection enables channel no-show but not cancellation", () => {
  const page = setup({status: "Rezervasyon", hasPayment: "true"});
  page.handlers["row-click"]({target: {}});
  assert.equal(page.cancelButton.disabled, true);
  assert.equal(page.markNoShowButton.disabled, false);
});
