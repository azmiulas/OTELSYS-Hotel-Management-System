const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup({
  status = "Check-in",
  hasPayment = "false",
  kind = "unpriced",
  reservationUrl = "/folios/42/",
} = {}) {
  const handlers = {};
  const row = {
    dataset: {
      reservationId: "42",
      reservationStatus: status,
      hasPayment,
      auditKind: kind,
      reservationUrl,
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
    getAttribute: () => null,
    setAttribute() {},
    addEventListener: (event, handler) => { handlers[`tab-${event}`] = handler; },
  };
  const problemsTab = {
    dataset: {auditTab: "problems"},
    getAttribute: () => null,
    setAttribute() {},
    addEventListener: (event, handler) => { handlers[`problems-tab-${event}`] = handler; },
  };
  const panel = {dataset: {auditPanel: "missing"}, hidden: false};
  const problemsPanel = {dataset: {auditPanel: "problems"}, hidden: true};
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
  const folioButton = {
    disabled: true,
    addEventListener: (event, handler) => { handlers[`folio-${event}`] = handler; },
  };
  const generalToolbar = {hidden: false};
  let destination = "";
  const workspace = {
    querySelectorAll: selector => ({
      "[data-audit-tab]": [tab, problemsTab],
      "[data-audit-panel]": [panel, problemsPanel],
      "[data-audit-row]": [row],
      "[data-audit-bulk-action]": [bulkButton],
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
  const complimentaryButton = {
    dataset: {auditAction: "approve_complimentary"},
    disabled: true,
    addEventListener: (event, handler) => { handlers[`complimentary-${event}`] = handler; },
  };
  const bulkButton = {
    dataset: {auditBulkAction: "approve_all_complimentary"},
    disabled: false,
    addEventListener: (event, handler) => { handlers[`bulk-${event}`] = handler; },
  };
  const document = {
    querySelector: selector => ({
      "[data-audit-workspace]": workspace,
      "#audit-selected-action": actionForm,
      "[data-audit-open-reservation]": reservationButton,
      "[data-audit-open-folio]": folioButton,
      "[data-audit-general-toolbar]": generalToolbar,
    })[selector] || null,
    querySelectorAll: selector => selector === "[data-audit-action]"
      ? [cancelButton, markNoShowButton, complimentaryButton]
      : [],
  };
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/night_audit.js"), "utf8");
  vm.runInNewContext(script, {
    document,
    window: {location: {assign: value => { destination = value; }}},
  });
  return {
    row, handlers, reservationButton, folioButton, actionInput, reservationInput,
    cancelButton, markNoShowButton, complimentaryButton, bulkButton,
    panel, problemsPanel, generalToolbar,
    get destination() { return destination; },
    get submitted() { return submitted; },
  };
}

test("selected missing-customer row opens its reservation customer tab", () => {
  const page = setup({
    kind: "missing_guest",
    reservationUrl: "/reservations/42/screen/?tab=customers",
  });
  page.handlers["row-click"]({target: {}});
  assert.equal(page.reservationButton.disabled, false);
  page.handlers["reservation-click"]();
  assert.equal(page.destination, "/reservations/42/screen/?tab=customers");
});

test("missing-price row opens folio detail and allows individual complimentary approval", () => {
  const page = setup();
  page.handlers["problems-tab-click"]();
  assert.equal(page.generalToolbar.hidden, true);
  assert.equal(page.panel.hidden, true);
  assert.equal(page.problemsPanel.hidden, false);
  page.handlers["row-click"]({target: {}});
  assert.equal(page.folioButton.disabled, false);
  assert.equal(page.complimentaryButton.disabled, false);
  page.handlers["folio-click"]();
  assert.equal(page.destination, "/folios/42/");
  page.handlers["complimentary-click"]();
  assert.equal(page.actionInput.value, "approve_complimentary");
  assert.equal(page.reservationInput.value, "42");
  assert.equal(page.submitted, 1);
});

test("bulk complimentary approval submits without requiring a selected row", () => {
  const page = setup();
  page.handlers["bulk-click"]();
  assert.equal(page.actionInput.value, "approve_all_complimentary");
  assert.equal(page.reservationInput.value, "");
  assert.equal(page.submitted, 1);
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
