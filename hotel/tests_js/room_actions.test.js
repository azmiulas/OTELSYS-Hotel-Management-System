const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function setup() {
  const handlers = {};
  const documentListeners = {};
  class Element { static [Symbol.hasInstance](value) { return value?.isElement === true; } }
  const dispatch = (name, event = {}) => {
    for (const callback of documentListeners[name] || []) {
      callback(event);
      if (event.stopped) break;
    }
  };
  const element = () => ({
    isElement: true, handlers: {},
    addEventListener(name, callback) { this.handlers[name] = callback; },
    closest() { return this; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    contains(target) { return target === this; },
    getBoundingClientRect() { return {left: 20, right: 100, width: 80, top: 100, bottom: 180}; },
    focus() {},
  });
  const status = {dataset: {message: "Room {number} selected"}};
  const shortcut = {dataset: {unavailableTitle: "Unavailable"}};
  const navigations = [];
  const dialogOpens = [];
  let selected = null;
  let focused = null;
  let timer = null;
  const rooms = [
    {number: "100A", occupied: true},
    {number: "100B", occupied: false},
  ].map((data) => {
    const card = element();
    card.isElement = true;
    const trigger = element();
    trigger.visible = true;
    trigger.getClientRects = () => trigger.visible ? [{}] : [];
    trigger.focus = () => { focused = trigger; };
    card.focus = () => { focused = card; };
    const panel = {isElement: true, style: {}, querySelector: () => null, contains: () => false, getBoundingClientRect: () => ({width: 130, height: 300})};
    const info = {
      hidden: true, style: {},
      getBoundingClientRect() {
        return {width: 130, height: 90, bottom: (Number.parseFloat(this.style.top) || 0) + 90};
      },
    };
    const menu = {
      isElement: true, open: false, dataset: {},
      querySelector: (selector) => ({".room-actions-menu": panel, "summary": trigger}[selector] || null),
      contains: (target) => target === trigger || target === panel,
    };
    const room = element();
    room.hidden = false;
    room.contains = (target) => target === card || target === trigger || target === menu;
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
    return {room, card, menu, info, panel, trigger};
  });
  const document = {
    querySelector(selector) {
      return {
        "[data-room-selection-status]": status,
        "[data-posting-shortcut]": shortcut,
        ".room-card.is-selected": selected ? [selected] : [],
      }[selector] || null;
    },
    querySelectorAll(selector) {
      if (selector === ".room-card-wrap") return rooms.map(({room}) => room);
      if (selector === ".room-actions") return rooms.map(({menu}) => menu);
      return [];
    },
    addEventListener(name, callback) { (documentListeners[name] ||= []).push(callback); },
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
    document, window, Date, Element,
    setTimeout(callback) { timer = callback; return 1; },
    clearTimeout() { timer = null; },
  });
  const tap = ({card}) => {
    dispatch("pointerdown", {target: card, pointerType: "touch", button: 0});
    dispatch("click", {target: card, detail: 1, button: 0, preventDefault() {}, stopImmediatePropagation() { this.stopped = true; }});
  };
  const tapMenu = ({trigger}) => {
    trigger.handlers.click({preventDefault() {}});
    dispatch("click", {target: trigger, preventDefault() {}, stopImmediatePropagation() { this.stopped = true; }});
  };
  return {rooms, shortcut, navigations, dialogOpens, tap, tapMenu, handlers, dispatch, getFocused: () => focused, runTimer: () => timer?.()};
}

test("one tap selects the room and shows its information without opening the menu", () => {
  const {rooms, shortcut, tap} = setup();
  assert.equal(rooms[0].info.hidden, true);
  tap(rooms[0]);
  assert.equal(shortcut.disabled, false);
  assert.equal(rooms[0].menu.open, false);
  assert.equal(rooms[0].info.hidden, false);
  tap(rooms[1]);
  assert.equal(shortcut.disabled, true);
  assert.equal(rooms[0].info.hidden, true);
  assert.equal(rooms[1].info.hidden, false);
  assert.equal(rooms[1].menu.open, false);
});

test("the three-dot control toggles the menu and switches rooms independently of taps", () => {
  const {rooms, shortcut, tap, tapMenu, navigations, handlers} = setup();
  tap(rooms[0]);
  tapMenu(rooms[0]);
  assert.equal(rooms[0].menu.open, true);
  assert.equal(rooms[0].info.hidden, true);
  tapMenu(rooms[1]);
  assert.equal(rooms[0].menu.open, false);
  assert.equal(rooms[1].menu.open, true);
  assert.equal(shortcut.disabled, true);
  assert.equal(rooms[1].panel.style.top, "442px");
  tapMenu(rooms[1]);
  assert.equal(rooms[1].menu.open, false);
  tap(rooms[0]);
  assert.deepEqual(navigations, []);
  tapMenu(rooms[0]);
  dispatch("click", {target: {}, preventDefault() {}, stopImmediatePropagation() { this.stopped = true; }});
  assert.equal(rooms[0].menu.open, false);
});

test("right-click menu opens above a room near the bottom of the viewport", () => {
  const {rooms} = setup();
  rooms[1].room.handlers.contextmenu({preventDefault() {}});
  assert.equal(rooms[1].menu.open, true);
  assert.equal(rooms[1].panel.style.top, "442px");
});

test("the menu avoids covering its control when it cannot fit beside the room", () => {
  const {rooms, tapMenu} = setup();
  rooms[0].room.getBoundingClientRect = () => ({left: 110, right: 260, top: 100, bottom: 200});
  tapMenu(rooms[0]);
  assert.equal(rooms[0].panel.style.top, "208px");
});

test("a touch-generated context menu does not open the actions menu", () => {
  const {rooms} = setup();
  dispatch("pointerdown", {target: rooms[0].card, pointerType: "touch", button: 0});
  rooms[0].room.handlers.contextmenu({preventDefault() {}});
  assert.equal(rooms[0].menu.open, false);
});

test("Escape returns focus to the visible menu trigger or the room card", () => {
  const {rooms, tapMenu, handlers, getFocused} = setup();
  tapMenu(rooms[0]);
  dispatch("keydown", {key: "Escape"});
  assert.equal(getFocused(), rooms[0].trigger);

  rooms[0].trigger.visible = false;
  rooms[0].room.handlers.contextmenu({preventDefault() {}});
  dispatch("keydown", {key: "Escape"});
  assert.equal(getFocused(), rooms[0].card);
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

test("double-click still opens the room or reservation", () => {
  const {rooms, navigations, dialogOpens, dispatch} = setup();
  for (const {card} of rooms) {
    dispatch("pointerdown", {target: card, pointerType: "mouse", button: 0});
    dispatch("dblclick", {target: card, button: 0, preventDefault() {}, stopImmediatePropagation() { this.stopped = true; }});
  }
  assert.deepEqual(navigations, ["/room/100A"]);
  assert.deepEqual(dialogOpens, ["/room/100B"]);
});
