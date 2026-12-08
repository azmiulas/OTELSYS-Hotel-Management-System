const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup() {
  const handlers = {};
  const element = () => ({
    handlers: {},
    addEventListener(name, callback) { this.handlers[name] = callback; },
  });
  const status = {dataset: {message: "Room {number} selected"}};
  const shortcut = {dataset: {unavailableTitle: "Unavailable"}};
  const navigations = [];
  const dialogOpens = [];
  let selected = null;
  let timer = null;
  const rooms = [
    {number: "100A", occupied: true},
    {number: "100B", occupied: false},
  ].map((data) => {
    const card = element();
    const panel = {style: {}, getBoundingClientRect: () => ({width: 130, height: 300})};
    const info = {
      hidden: true, style: {},
      getBoundingClientRect() {
        return {width: 130, height: 90, bottom: (Number.parseFloat(this.style.top) || 0) + 90};
      },
    };
    const menu = {
      open: false, dataset: {},
      querySelector: (selector) => selector === ".room-actions-menu" ? panel : null,
      contains: () => false,
    };
    const room = element();
    room.hidden = false;
    room.contains = (target) => target === card;
    room.getBoundingClientRect = () => data.occupied
      ? {left: 20, right: 100, width: 80, top: 100}
      : {left: 290, right: 370, width: 80, top: 750};
    room.querySelector = (selector) => ({
      ".room-card": card,
      ".room-actions": menu,
      ".room-info": info,
      "[data-room-posting]": data.occupied ? {} : null,
    }[selector] || null);
    menu.closest = () => room;
    card.href = `/room/${data.number}`;
    card.classList = {
      add() { selected = card; },
      remove() { if (selected === card) selected = null; },
    };
    card.closest = () => room;
    card.getBoundingClientRect = room.getBoundingClientRect;
    card.contains = (target) => target === card;
    card.querySelector = () => ({textContent: data.number});
    card.hasAttribute = () => !data.occupied;
    return {room, card, menu, info, panel};
  });
  const document = {
    querySelector(selector) {
      return {
        "[data-room-selection-status]": status,
        "[data-posting-shortcut]": shortcut,
        ".room-card.is-selected": selected,
      }[selector] || null;
    },
    querySelectorAll(selector) {
      if (selector === ".room-card-wrap") return rooms.map(({room}) => room);
      if (selector === ".room-actions") return rooms.map(({menu}) => menu);
      return [];
    },
    addEventListener(name, callback) { handlers[name] = callback; },
  };
  const window = {
    innerWidth: 390, innerHeight: 844,
    addEventListener() {},
    location: {assign(url) { navigations.push(url); }},
    openReservationDialog(card) { dialogOpens.push(card.href); },
    open(url) { navigations.push(url); },
  };
  const script = fs.readFileSync(path.join(__dirname, "../static/hotel/room_actions.js"), "utf8");
  vm.runInNewContext(script, {
    document, window, Date,
    setTimeout(callback) { timer = callback; return 1; },
    clearTimeout() { timer = null; },
  });
  const tap = ({card}) => {
    card.handlers.pointerenter({pointerType: "touch"});
    card.handlers.pointerdown({pointerType: "touch"});
    let stopped = false;
    card.handlers.click({detail: 1, button: 0, preventDefault() {}, stopPropagation() {stopped = true;}});
    if (!stopped) handlers.click({target: card});
  };
  return {rooms, shortcut, navigations, dialogOpens, tap, runTimer: () => timer?.()};
}

test("one tap selects the room and opens its existing action menu", () => {
  const {rooms, shortcut, tap, runTimer} = setup();
  assert.equal(rooms[0].info.hidden, true);
  tap(rooms[0]);
  assert.equal(shortcut.disabled, false);
  assert.equal(rooms[0].menu.open, true);
  assert.equal(rooms[0].info.hidden, false);
  assert.equal(rooms[0].info.style.width, "130px");
  assert.equal(rooms[0].info.style.left, "108px");
  assert.equal(rooms[0].panel.style.left, "108px");
  assert.equal(rooms[0].info.style.top, "100px");
  assert.equal(rooms[0].info.style.maxHeight, "189.9px");
  assert.equal(rooms[0].panel.style.top, "194px");
  assert.equal(rooms[0].panel.style.maxHeight, "240px");
  assert.ok(Number.parseFloat(rooms[0].panel.style.top) > rooms[0].info.getBoundingClientRect().bottom);
  tap(rooms[1]);
  assert.equal(shortcut.disabled, true);
  assert.equal(rooms[0].info.hidden, true);
  assert.equal(rooms[1].menu.open, true);
  assert.equal(rooms[1].info.style.left, "152px");
  assert.equal(rooms[1].panel.style.left, "152px");
  assert.equal(rooms[1].info.style.top, "408px");
  assert.equal(rooms[1].panel.style.top, "502px");
  assert.ok(Number.parseFloat(rooms[1].panel.style.top) + Number.parseFloat(rooms[1].panel.style.maxHeight) < 750);
});

test("right-click menu opens above a room near the bottom of the viewport", () => {
  const {rooms} = setup();
  rooms[1].room.handlers.contextmenu({preventDefault() {}});
  assert.equal(rooms[1].menu.open, true);
  assert.equal(rooms[1].panel.style.top, "442px");
});

test("two taps open the existing folio or reservation dialog", () => {
  const {rooms, tap, navigations, dialogOpens, runTimer} = setup();
  tap(rooms[0]);
  assert.deepEqual(navigations, []);
  tap(rooms[0]);
  assert.deepEqual(navigations, ["/room/100A"]);
  assert.equal(rooms[0].menu.open, false);
  tap(rooms[1]);
  tap(rooms[1]);
  assert.deepEqual(dialogOpens, ["/room/100B"]);
});
