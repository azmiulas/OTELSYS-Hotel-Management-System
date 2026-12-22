const guestEditStatus = document.querySelector("[data-guest-edit-status]");
const guestCsrfToken = document.querySelector('[data-reservation-form] input[name="csrfmiddlewaretoken"]').value;
const guestRemoveForm = document.querySelector("[data-guest-remove-form]");

const mainDescription = document.querySelector('[name="reservation_description"]');
const panelDescription = document.querySelector("[data-panel-description-readonly]");
if (mainDescription && panelDescription) {
  const syncDescription = () => { panelDescription.value = mainDescription.value; };
  mainDescription.addEventListener("input", syncDescription);
  syncDescription();
}
document.querySelector("[data-daily-price-open-first]")?.addEventListener("click", () => {
  document.querySelector("[data-daily-rate-open]:not(:disabled)")?.click();
});

// Delete only the selected guest slot in place. Do not submit or navigate
// the main reservation form: its toolbar and other actions must remain visible.
document.addEventListener("click", async (event) => {
  const target = event.target instanceof Element ? event.target : event.target?.parentElement;
  const button = target?.closest("[data-guest-remove]");
  if (!button || button.disabled) return;
  event.preventDefault();
  event.stopPropagation();
  const panel = button.closest('[data-reservation-panel="customers"]');
  const table = button.closest("table.reservation-customer-table");
  if (!panel || !table || !guestRemoveForm) return;
  if (window.confirm && !window.confirm(guestRemoveForm.dataset.confirm || "Bu müşteri satırı kaldırılsın mı?")) return;

  const removeUrl = button.dataset.url;
  button.disabled = true;
  if (guestEditStatus) {
    guestEditStatus.textContent = "Müşteri satırı kaldırılıyor…";
    guestEditStatus.hidden = false;
  }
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
    const updatedPanel = parsed.querySelector('[data-reservation-panel="customers"]');
    const updatedTables = [...(updatedPanel?.querySelectorAll("table.reservation-customer-table") || [])]
      .filter((item) => !item.closest("[data-new-guest-table]"));
    const currentTables = [...panel.querySelectorAll("table.reservation-customer-table")]
      .filter((item) => !item.closest("[data-new-guest-table]"));
    if (!updatedPanel || updatedTables.length !== currentTables.length) {
      throw new Error("Güncel müşteri tablosu alınamadı. Sayfayı yenileyip tekrar deneyin.");
    }
    if (updatedTables.some((item) =>
      [...item.querySelectorAll("[data-guest-remove]")].some((removeButton) => removeButton.dataset.url === removeUrl)
    )) {
      const message = parsed.querySelector(".messages")?.textContent?.trim();
      throw new Error(message || "Bu müşteri satırı kaldırılamadı.");
    }
    currentTables.forEach((currentTable, index) => {
      const replacement = updatedTables[index].cloneNode(true);
      currentTable.replaceWith(replacement);
      replacement.querySelectorAll("[data-guest-field]").forEach(bindGuestField);
    });
    if (guestEditStatus) {
      guestEditStatus.textContent = "Boş müşteri satırı kaldırıldı.";
      guestEditStatus.hidden = false;
    }
  } catch (error) {
    button.disabled = false;
    if (guestEditStatus) {
      guestEditStatus.textContent = error.message || guestEditStatus.dataset.error;
      guestEditStatus.hidden = false;
    }
  }
});

function bindGuestField(input) {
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
}

document.querySelectorAll("[data-guest-field]").forEach(bindGuestField);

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
  if (row?.classList.contains("guest-checked-out")) return;
  const url = row?.dataset.customerDetailUrl;
  if (!url) return;
  event.preventDefault();
  window.open(url, "_blank", "noopener");
});
