const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup() {
  function element() {
    return {
      listeners: {},
      addEventListener(name, callback) { this.listeners[name] = callback; },
      querySelectorAll() { return []; },
    };
  }
  const menus = [element(), element()];
  menus.forEach((menu) => {
    menu.summary = element();
    menu.querySelector = () => menu.summary;
  });
  const movementRows = element();
  const movementTable = {dataset: {selectionKey: "test"}, querySelector: () => movementRows};
  const movementMenu = {hidden: true, contains: () => false};
  const guestRows = element();
  const ledger = element();
  const listeners = {};
  const document = {
    querySelector(selector) {
      return {
        ".movement-table": movementTable,
        "[data-selection-error]": {},
        "[data-movement-menu]": movementMenu,
        ".folio-ledger-body": ledger,
        ".guest-table tbody": guestRows,
      }[selector] || null;
    },
    querySelectorAll: () => menus,
    addEventListener(name, callback) { listeners[name] = callback; },
  };
  const window = {addEventListener() {}};
  const sessionStorage = {getItem: () => null};
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/room_folio.js"), "utf8");
  vm.runInNewContext(script, {document, window, sessionStorage, console});
  return {menus, listeners};
}

test("mouse hover opens only the active menu and leaving closes it", () => {
  const {menus} = setup();
  const [first, second] = menus;
  first.listeners.pointerenter({pointerType: "mouse"});
  assert.equal(first.open, true);
  let prevented = false;
  first.summary.listeners.click({detail: 1, pointerType: "mouse", preventDefault: () => { prevented = true; }});
  assert.equal(prevented, true);
  second.listeners.pointerenter({pointerType: "mouse"});
  assert.equal(first.open, false);
  assert.equal(second.open, true);
  second.listeners.pointerleave({pointerType: "mouse"});
  assert.equal(second.open, false);
});

test("touch and keyboard keep native menu interaction and outside press closes menus", () => {
  const {menus, listeners} = setup();
  const [first, second] = menus;
  first.listeners.pointerenter({pointerType: "touch"});
  assert.notEqual(first.open, true);
  let prevented = false;
  first.summary.listeners.click({detail: 0, preventDefault: () => { prevented = true; }});
  assert.equal(prevented, false);
  first.open = true;
  first.listeners.pointerleave({pointerType: "touch"});
  assert.equal(first.open, true);
  second.open = true;
  second.listeners.toggle();
  assert.equal(first.open, false);
  assert.equal(second.open, true);
  listeners.pointerdown({target: {closest: () => null}});
  assert.equal(second.open, false);
});


test("individual customer checkout requires explicit confirmation before posting", () => {
  assert.match(source, /data-customer-checkout-confirm/);
  assert.match(source, /data-customer-checkout-yes/);
  assert.match(source, /data-customer-checkout-no/);
  assert.match(source, /customerCheckoutDialog\.showModal\(\)/);
  assert.match(source, /HTMLFormElement\.prototype\.submit\.call\(customerCheckoutForm\)/);
});

test("room-scoped folio excludes checked-out guests from the active guest list", () => {
  const views = fs.readFileSync(path.join(__dirname, "../views.py"), "utf8");
  const start = views.indexOf("def room_folio(request, pk):");
  const end = views.indexOf("\n@login_required", start);
  const handler = views.slice(start, end);
  assert.match(handler, /reservation_id=reservation\.pk,[\s\S]*?Q\(room_id=selected_room\.pk\)[\s\S]*?checked_out_at__isnull=True/);
});

test("reservation guest history is rendered as a locked dark-red row", () => {
  const template = fs.readFileSync(path.join(__dirname, "../templates/hotel/reservation_form.html"), "utf8");
  const styles = fs.readFileSync(path.join(__dirname, "../static/hotel/reservation_entry.css"), "utf8");
  assert.match(template, /row\.guest\.checked_out_at/);
  assert.match(styles, /\.reservation-customer-table tr\.guest-checked-out/);
  assert.match(styles, /background: #8b0000/);
});


test("guest row single click only selects; double click opens in-app detail", () => {
  const handler = source.slice(source.indexOf('guestRows?.addEventListener("click"'), source.indexOf("// Seçim, kullanıcı başka bir misafir"));
  assert.match(handler, /event\.preventDefault\(\)/);
  assert.match(handler, /event\.stopPropagation\(\)/);
  assert.match(handler, /selectGuestRow\(row\)/);
  assert.match(handler, /if \(event\.detail >= 2\)/);
  assert.match(handler, /openCustomerDetail\(link\.href\)/);
  assert.doesNotMatch(handler, /window\.open/);
});


test("customer checkout exists only inside the existing Checkout menu", () => {
  const template = fs.readFileSync(path.join(__dirname, "../templates/hotel/room_folio.html"), "utf8");
  assert.equal((template.match(/data-customer-checkout-form/g) || []).length, 1);
  assert.match(template, /<summary><span>▣<\/span> Checkout<\/summary>[\s\S]*?data-customer-checkout-form/);
  assert.doesNotMatch(template, /<button[^>]*data-customer-checkout[^>]*>[^<]*Müşteri Checkout/);
});

test("checkout uses only the named yes/no confirmation and not a generic browser confirm", () => {
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/room_folio.js"), "utf8");
  assert.match(script, /data-customer-checkout-name/);
  assert.match(script, /customerCheckoutDialog\.showModal\(\)/);
  assert.doesNotMatch(script, /Seçilen misafirin çıkışı/);
  assert.doesNotMatch(script, /Seçilen misafirin Check-Out/);
});

test("guest selection is blue and row navigation is controlled by click handler", () => {
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/room_folio.js"), "utf8");
  assert.match(script, /cell\.style\.setProperty\("background-color", "#729cdb"/);
  const template = fs.readFileSync(path.join(__dirname, "../templates/hotel/room_folio.html"), "utf8");
  assert.doesNotMatch(template, /onpointerdown="\(function\(r\)/);
  assert.doesNotMatch(template, /onclick="\(function\(r\)/);
});
