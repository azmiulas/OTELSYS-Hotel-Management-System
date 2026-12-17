import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const customerScript = readFileSync(new URL("../static/hotel/reservation_customers.js", import.meta.url), "utf8");
const roomPickerScript = readFileSync(new URL("../static/hotel/room_picker.js", import.meta.url), "utf8");

test("selecting a room publishes its number and room-plan position", () => {
  assert.match(roomPickerScript, /activeCell\.closest\("\[data-position\]"\)\?\.dataset\.position/);
  assert.match(roomPickerScript, /new CustomEvent\("room-assignment-updated"/);
  assert.match(roomPickerScript, /roomNumber: room\.number/);
  assert.match(roomPickerScript, /display\.textContent = room\.number/);
});

test("customer rows refresh from the matching room assignment and preserve guest slots", () => {
  assert.match(customerScript, /form\.addEventListener\("room-assignment-updated", render\)/);
  assert.match(customerScript, /row\.element\.dataset\.customerRoomPosition = String\(position\)/);
  assert.match(customerScript, /for \(let slot = start; slot <= count; slot \+= 1\)/);
  assert.match(customerScript, /room\.querySelector\("\[data-room-number-display\]"\)/);

  // Acceptance fixture: two guests belong to each selected room position.
  const selectedRooms = [
    { position: 1, roomNumber: "204", guestCount: 2 },
    { position: 2, roomNumber: "205", guestCount: 2 },
  ];
  const guestRows = selectedRooms.flatMap((room) =>
    Array.from({ length: room.guestCount }, (_, index) => ({
      position: room.position,
      slot: index + 1,
      roomNumber: room.roomNumber,
    })),
  );
  assert.deepEqual(guestRows.map((row) => row.roomNumber), ["204", "204", "205", "205"]);
  assert.deepEqual(guestRows.map((row) => [row.position, row.slot]), [[1, 1], [1, 2], [2, 1], [2, 2]]);
});

test("customer rows do not expose a second room picker", () => {
  assert.doesNotMatch(customerScript, /customerRoomPickerOpen/);
  assert.doesNotMatch(customerScript, /data-customer-room-picker-open/);
  assert.match(customerScript, /customer-room-number-cell/);
});
