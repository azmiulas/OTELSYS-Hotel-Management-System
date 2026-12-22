const reservationForm = document.querySelector("[data-reservation-form]");
const guestEditStatus = document.querySelector("[data-guest-edit-status]");
const guestCsrfToken = reservationForm?.querySelector('input[name="csrfmiddlewaretoken"]')?.value || "";
const guestRemoveForm = document.querySelector("[data-guest-remove-form]");
let committingGuestChanges = false;
let replayingReservationSubmit = false;

function showGuestStatus(message, isError = false) {
  if (!guestEditStatus) return;
  guestEditStatus.textContent = message;
  guestEditStatus.hidden = !message;
  guestEditStatus.setAttribute("data-error-state", isError ? "true" : "false");
}

function bindGuestFields(root = document) {
  root.querySelectorAll("[data-guest-field]").forEach((input) => {
    if (!Object.prototype.hasOwnProperty.call(input.dataset, "savedValue")) {
      input.dataset.savedValue = input.value;
    }
    input.addEventListener("input", () => {
      const dirty = input.value.trim() !== input.dataset.savedValue;
      input.toggleAttribute("data-guest-dirty", dirty);
      if (dirty) {
        showGuestStatus("Misafir değişiklikleri Kaydet düğmesine basıldığında kaydedilecek.");
      } else if (!reservationForm.querySelector("[data-guest-field][data-guest-dirty]")) {
        showGuestStatus("");
      }
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        input.blur();
      }
    });
  });
}

async function savePendingGuestFields() {
  const pending = [...reservationForm.querySelectorAll("[data-guest-field][data-guest-dirty]")]
    .filter((input) => !input.disabled);
  for (const input of pending) {
    const row = input.closest("[data-guest-edit-row]");
    const updateUrl = row?.dataset.updateUrl;
    if (!updateUrl) throw new Error("Misafir satırının kayıt adresi bulunamadı.");
    const value = input.value.trim();
    const expected = input.dataset.savedValue;
    const body = new URLSearchParams({
      field: input.dataset.guestField,
      value,
      expected,
    });
    const response = await fetch(updateUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "X-CSRFToken": guestCsrfToken,
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
      },
      body,
    });
    let result;
    try {
      result = await response.json();
    } catch (_) {
      throw new Error(guestEditStatus?.dataset.error || "Misafir bilgisi kaydedilemedi.");
    }
    if (!response.ok) {
      throw new Error(result.error || guestEditStatus?.dataset.error || "Misafir bilgisi kaydedilemedi.");
    }
    input.dataset.savedValue = result.value ?? value;
    input.value = result.value ?? value;
    input.removeAttribute("data-guest-dirty");
  }
}

reservationForm?.addEventListener("submit", (event) => {
  if (replayingReservationSubmit) {
    replayingReservationSubmit = false;
    return;
  }
  if (committingGuestChanges) {
    event.preventDefault();
    return;
  }
  if (!reservationForm.querySelector("[data-guest-field][data-guest-dirty]")) return;
  event.preventDefault();
  committingGuestChanges = true;
  showGuestStatus("Misafir bilgileri kaydediliyor…");
  savePendingGuestFields().then(() => {
    showGuestStatus("");
    replayingReservationSubmit = true;
    reservationForm.requestSubmit();
  }).catch((error) => {
    showGuestStatus(error.message || guestEditStatus?.dataset.error || "Misafir bilgisi kaydedilemedi.", true);
  }).finally(() => {
    committingGuestChanges = false;
  });
});

function customerTables(root) {
  return [...root.querySelectorAll(".reservation-customer-table")]
    .filter((table) => !table.closest("[data-new-guest-table]"));
}

function pendingValuesBeforeRowRemoval(panel, removedRow) {
  const values = new Map();
  panel.querySelectorAll("tr[data-customer-room-position]").forEach((row) => {
    if (row === removedRow) return;
    const position = row.dataset.customerRoomPosition;
    const slot = Number(row.dataset.customerSlot || 0);
    row.querySelectorAll("[data-guest-field][data-guest-dirty]").forEach((input) => {
      const newSlot = slot > Number(removedRow.dataset.customerSlot || 0)
        && position === removedRow.dataset.customerRoomPosition ? slot - 1 : slot;
      values.set(`${position}:${newSlot}:${input.dataset.guestField}`, {
        value: input.value,
        savedValue: input.dataset.savedValue,
      });
    });
  });
  return values;
}

document.addEventListener("click", async (event) => {
  const target = event.target instanceof Element ? event.target : event.target?.parentElement;
  const button = target?.closest("[data-guest-remove]");
  if (!button || button.disabled) return;
  event.preventDefault();
  event.stopPropagation();
  const row = button.closest("tr");
  const panel = button.closest('[data-reservation-panel="customers"]');
  if (!row || !panel || !guestRemoveForm) return;
  if (window.confirm && !window.confirm(guestRemoveForm.dataset.confirm || "Bu müşteri satırı kaldırılsın mı?")) return;

  const removeUrl = button.dataset.url;
  const pendingValues = pendingValuesBeforeRowRemoval(panel, row);
  button.disabled = true;
  showGuestStatus("Müşteri satırı kaldırılıyor…");
  try {
    const response = await fetch(removeUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {"X-Requested-With": "XMLHttpRequest", "Accept": "text/html"},
      body: new FormData(guestRemoveForm),
    });
    if (!response.ok) throw new Error("Müşteri satırı kaldırılamadı.");
    const html = await response.text();
    const parsed = new DOMParser().parseFromString(html, "text/html");
    const freshPanel = parsed.querySelector('[data-reservation-panel="customers"]');
    if (!freshPanel) throw new Error("Güncel müşteri tablosu alınamadı.");
    const freshTables = customerTables(freshPanel);
    const currentTables = customerTables(panel);
    if (freshTables.length !== currentTables.length) {
      throw new Error("Müşteri tablosu yapısı değişti; sayfayı yenileyip tekrar deneyin.");
    }
    const stillExists = freshTables.some((table) =>
      [...table.querySelectorAll("[data-guest-remove]")].some((item) => item.dataset.url === removeUrl)
    );
    if (stillExists) {
      const message = parsed.querySelector(".messages")?.textContent?.trim();
      throw new Error(message || "Bu müşteri satırı kaldırılamadı.");
    }
    currentTables.forEach((table, index) => {
      table.querySelector("tbody").replaceChildren(...freshTables[index].querySelector("tbody").children
        .length ? [...freshTables[index].querySelector("tbody").children].map((child) => child.cloneNode(true)) : []);
    });
    bindGuestFields(panel);
    panel.querySelectorAll("tr[data-customer-room-position]").forEach((freshRow) => {
      const key = `${freshRow.dataset.customerRoomPosition}:${freshRow.dataset.customerSlot}:`;
      freshRow.querySelectorAll("[data-guest-field]").forEach((input) => {
        const savedValue = input.dataset.savedValue ?? input.value;
        const pending = pendingValues.get(key + input.dataset.guestField);
        input.dataset.savedValue = savedValue;
        if (pending) {
          input.value = pending.value;
          input.dataset.savedValue = pending.savedValue;
          input.setAttribute("data-guest-dirty", "");
        }
      });
    });
    showGuestStatus("Boş müşteri satırı kaldırıldı.");
  } catch (error) {
    button.disabled = false;
    showGuestStatus(error.message || "Müşteri satırı kaldırılamadı.", true);
  }
});

bindGuestFields();
document.querySelector("[data-daily-price-open-first]")?.addEventListener("click", () => {
  document.querySelector("[data-daily-rate-open]:not(:disabled)")?.click();
});

document.querySelectorAll("[data-guest-remove]").forEach((button) => {
  button.addEventListener("click", () => {
    guestRemoveForm.action = button.dataset.url;
    guestRemoveForm.requestSubmit();
  });
});

document.querySelectorAll("[data-guest-field]").forEach((input) => {
  let savedValue = input.value;
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      input.blur();
    }
  });

  input.addEventListener("blur", async () => {
    const value = input.value.trim();
    if (value === savedValue) {
      input.value = savedValue;
      return;
    }
    input.disabled = true;
    guestEditStatus.hidden = true;
    try {
      const body = new URLSearchParams({
        field: input.dataset.guestField, value, expected: savedValue,
      });
      const response = await fetch(input.closest("[data-guest-edit-row]").dataset.updateUrl, {
        method: "POST",
        headers: {"X-CSRFToken": guestCsrfToken, "Content-Type": "application/x-www-form-urlencoded"},
        body,
      });
      if (!response.headers.get("content-type")?.includes("application/json")) {
        throw new Error(guestEditStatus.dataset.error);
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || guestEditStatus.dataset.error);
      savedValue = result.value;
      input.value = savedValue;
      const customerRow = input.closest("[data-guest-edit-row]");
      const position = customerRow.dataset.customerRoomPosition;
      if (position) {
        const form = document.querySelector("[data-reservation-form]");
        const room = [...form.querySelectorAll("[data-room-stay], [data-room-assignment-row]:not([data-room-preview])")]
          .find((item) => item.dataset.position === position && !item.hidden);
        if (room) {
          const occupied = [...form.querySelectorAll("[data-customer-room-position]")]
            .filter((item) => item.dataset.customerRoomPosition === position
              && (item.hasAttribute("data-customer-occupied")
                || [...item.querySelectorAll("[data-guest-field]")].some((field) => field.value.trim())))
            .map((item) => Number(item.dataset.customerSlot));
          room.dataset.guestMin = String(Math.max(0, ...occupied));
        }
      }
    } catch (error) {
      input.value = savedValue;
      guestEditStatus.textContent = error instanceof TypeError ? guestEditStatus.dataset.error : error.message;
      guestEditStatus.hidden = false;
    } finally {
      input.disabled = false;
    }
  });
});

(() => {
  const form = document.querySelector("[data-reservation-form]");
  const config = form?.querySelector("[data-new-guest-table]");
  if (!config) return;
  const fallbackTable = config.querySelector("table");
  const existingTable = [...form.querySelectorAll(".reservation-customer-table")]
    .find((item) => !item.closest("[data-new-guest-table]")
      && item.querySelector("[data-customer-room-position]"));
  const targetTable = existingTable || fallbackTable;
  const body = targetTable?.querySelector("tbody");
  if (!body) return;
  const table = config;
  const payload = form.querySelector("[data-new-guest-drafts]");
  const warning = form.querySelector("[data-new-guest-orphan]");
  const restored = JSON.parse(document.querySelector("#new-guest-draft-values")?.textContent || "[]") || [];
  const state = new Map();
  let active = new Set();
  let initial = true;

  const updatePayload = () => {
    const rows = [...state.entries()].filter(([key]) => active.has(key)).map(([, row]) => ({
      position: row.position, slot: row.slot,
      first_name: row.inputs.first_name.value,
      last_name: row.inputs.last_name.value,
      vehicle_plate: row.vehiclePlate || "",
    })); // Keep empty rows: they represent intentionally added guest slots.
    payload.value = JSON.stringify(rows);
    warning.hidden = ![...state.entries()].some(([key, row]) =>
      !active.has(key) && Object.values(row.inputs).some((input) => input.value.trim()));
  };
  const render = () => {
    active = new Set();
    const rendered = [];
    const savedRooms = [...form.querySelectorAll("[data-room-stay]")];
    if (!savedRooms.length) {
      const single = form.querySelector("[data-room-assignment-row]:not([data-room-preview])");
      if (single && !single.hidden) savedRooms.push(single);
    }
    for (const row of form.querySelectorAll("[data-customer-room-position]")) {
      const room = savedRooms.find((item) => item.dataset.position === row.dataset.customerRoomPosition);
      const count = room?.dataset.previewGuestCount;
      row.hidden = count !== undefined && Number(row.dataset.customerSlot) > Number(count);
    }
    const rooms = [
      ...savedRooms.map((room) => ({
        room, start: Number(room.dataset.guestCount) + 1,
        count: Number(room.dataset.previewGuestCount ?? room.dataset.guestCount),
        key: `saved:${room.dataset.position}`,
      })),
      ...[...form.querySelectorAll("[data-room-preview]")].map((room) => ({
        room, start: 1,
        count: Number(room.querySelector('[data-preview-value="guest_count"]')?.textContent),
        key: `${room.dataset.sourceKey}:${room.dataset.sourceIndex}`,
      })),
    ];
    for (const {room, start, count, key: roomKey} of rooms) {
      const position = Number(room.dataset.position);
      if (!Number.isInteger(position) || !Number.isInteger(start)
          || !Number.isInteger(count) || count < 0) continue;
      for (let slot = start; slot <= count; slot += 1) {
        const key = `${roomKey}:${slot}`;
        active.add(key);
        let row = state.get(key);
        if (!row) {
          const element = document.createElement("tr");
          element.dataset.newGuestRow = "";
          const inputs = {};
          const addCell = (content) => {
            const cell = document.createElement("td");
            if (content) cell.append(content);
            element.append(cell);
            return cell;
          };
          const positionCell = addCell();
          const numberCell = addCell();
          numberCell.classList.add("customer-room-number-cell");
          const numberDisplay = document.createElement("span");
          numberDisplay.dataset.customerRoomNumberDisplay = "";
          numberCell.append(numberDisplay);
          // Room assignment is managed only in the Rooms tab. The customer
          // row inherits its room from the corresponding room-plan position.
          addCell().textContent = String(slot);
          const old = initial ? restored.find((item) => item.position === position && item.slot === slot) : null;
          const addInput = (name, label, maxLength) => {
            const input = document.createElement("input");
            input.dataset.newGuestField = name;
            input.setAttribute("aria-label", label);
            input.maxLength = maxLength;
            input.value = old?.[name] || "";
            input.addEventListener("input", updatePayload);
            input.addEventListener("keydown", (event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                input.blur();
              }
            });
            inputs[name] = input;
            addCell(input);
          };
          addInput("first_name", table.dataset.firstName, 100);
          addInput("last_name", table.dataset.lastName, 100);
          addCell();
          const checkInInput = document.createElement("input");
          checkInInput.type = "date";
          checkInInput.disabled = true;
          checkInInput.setAttribute("aria-label", table.dataset.checkIn || "Check-in");
          addCell(checkInInput);
          const checkOutInput = document.createElement("input");
          checkOutInput.type = "date";
          checkOutInput.disabled = true;
          checkOutInput.setAttribute("aria-label", table.dataset.checkOut || "Check-out");
          addCell(checkOutInput);
          for (let index = 0; index < 4; index += 1) addCell();
          row = {element, positionCell, numberCell, numberDisplay, inputs, slot, vehiclePlate: old?.vehicle_plate || ""};
          state.set(key, row);
        }
        row.position = position;
        row.element.dataset.customerRoomPosition = String(position);
        row.element.dataset.customerSlot = String(slot);
        const roomType = room.querySelector('[data-preview-value="room_type"], [data-room-value="room-type"]')?.textContent.trim() || room.dataset.roomType || "";
        const firstHeading = targetTable.querySelector("thead th")?.textContent.trim().toLocaleLowerCase();
        row.positionCell.textContent = firstHeading?.includes("tip") ? roomType : String(position);
        row.numberDisplay.textContent = room.querySelector("[data-room-number-display]")?.textContent.trim()
          || room.querySelector('[name="assigned_room_id"]')?.selectedOptions?.[0]?.textContent.trim()
          || room.dataset.roomNumber || "";
        rendered.push(row.element);
      }
    }
    body.querySelectorAll("[data-new-guest-row]").forEach((row) => row.remove());
    body.append(...rendered);
    const orderedRows = [...body.querySelectorAll("[data-customer-room-position]")];
    orderedRows.sort((left, right) =>
      Number(left.dataset.customerRoomPosition) - Number(right.dataset.customerRoomPosition)
      || Number(left.dataset.customerSlot) - Number(right.dataset.customerSlot));
    body.append(...orderedRows);
    const hideDraftTable = Boolean(existingTable) || rendered.length === 0;
    config.hidden = hideDraftTable;
    if (hideDraftTable) {
      config.style.setProperty("display", "none", "important");
    } else {
      config.style.removeProperty("display");
    }
    initial = false;
    updatePayload();
  };
  form.addEventListener("room-rows-updated", render);
  form.addEventListener("room-assignment-updated", render);
  form.addEventListener("submit", (event) => {
    updatePayload();
    if (!warning.hidden) {
      event.preventDefault();
      warning.scrollIntoView({block: "nearest"});
    }
  });
  render();
})();


// Double-clicking a guest's name opens that guest's customer card in a new tab.
document.addEventListener("dblclick", (event) => {
  const nameField = event.target.closest('[data-guest-field="first_name"], [data-guest-field="last_name"]');
  if (!nameField) return;
  const row = nameField.closest("[data-customer-detail-url]");
  const url = row?.dataset.customerDetailUrl;
  if (!url) return;
  event.preventDefault();
  window.open(url, "_blank", "noopener");
});
