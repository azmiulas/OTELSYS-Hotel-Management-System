const dateInput = document.querySelector(".block-date-form input[type='date']");
dateInput?.addEventListener("change", () => dateInput.form.requestSubmit());

document.querySelector("[data-block-refresh]")?.addEventListener("click", () => {
  window.location.reload();
});

const normalize = (value) => value.toLocaleLowerCase("tr").trim();
const filterRows = (input, selector) => {
  input?.addEventListener("input", () => {
    const query = normalize(input.value);
    document.querySelectorAll(selector).forEach((row) => {
      row.hidden = query !== "" && !normalize(row.dataset.search || "").includes(query);
    });
  });
};

filterRows(document.querySelector("[data-room-filter]"), "[data-room-row]");

const arrivalRows = [...document.querySelectorAll("[data-arrival-row]")];
const arrivalSearch = document.querySelector("[data-reservation-filter]");
const earlyPaymentFilter = document.querySelector("[data-early-payment-filter]");
const earlyPaymentIndicator = document.querySelector("[data-early-payment-indicator]");
const clearEarlyPaymentFilter = document.querySelector("[data-clear-early-payment]");
const paymentFilterEmpty = document.querySelector("[data-payment-filter-empty]");
let arrivalQuery = "";
const applyArrivalFilters = () => {
  const selected = document.querySelector(".block-arrival.is-selected");
  let visibleRows = 0;
  for (const row of arrivalRows) {
    const matchesSearch = normalize(row.dataset.search || "").includes(arrivalQuery);
    const matchesPayment = !earlyPaymentFilter.checked || row.dataset.hasPayment === "true";
    row.hidden = !matchesSearch || !matchesPayment;
    if (!row.hidden) visibleRows++;
  }
  earlyPaymentIndicator.hidden = !earlyPaymentFilter.checked;
  paymentFilterEmpty.hidden = visibleRows > 0 || arrivalRows.length === 0;
  const firstVisible = arrivalRows.find((row) => !row.hidden);
  if (selected?.hidden && firstVisible) {
    selectArrival(firstVisible);
  } else if (selected?.hidden) {
    selectionSequence++;
    selected.classList.remove("is-selected");
    detailLink.hidden = true;
    selectedPanel.dataset.selectionUrl = "";
    selectedBody.replaceChildren();
    const emptyRow = document.createElement("tr");
    const emptyCell = document.createElement("td");
    emptyCell.className = "block-empty";
    emptyCell.colSpan = 5;
    emptyCell.textContent = paymentFilterEmpty.textContent;
    emptyRow.append(emptyCell);
    selectedBody.append(emptyRow);
    document.querySelectorAll(".block-calendar-assign-form").forEach((form) => form.remove());
  } else if (!selected && firstVisible) {
    selectArrival(firstVisible);
  }
};
arrivalSearch?.addEventListener("input", () => {
  arrivalQuery = normalize(arrivalSearch.value);
  applyArrivalFilters();
});
earlyPaymentFilter?.addEventListener("change", applyArrivalFilters);
clearEarlyPaymentFilter?.addEventListener("click", () => {
  earlyPaymentFilter.checked = false;
  applyArrivalFilters();
  earlyPaymentFilter.focus();
});

const selectedPanel = document.querySelector("[data-block-selected-panel]");
const selectedBody = selectedPanel?.querySelector(".block-selected-table tbody");
const moveForm = document.querySelector("[data-block-move-form]");
const detailLink = document.querySelector("[data-reservation-details]");
const lockForm = document.querySelector("[data-block-lock-form]");
const lockMenu = document.querySelector("[data-block-context-menu]");
const csrfToken = document.querySelector('input[name="csrfmiddlewaretoken"]')?.value;
let selectionSequence = 0;
const formatReservationRows = (reservation, availableNumbers = []) => {
  if (!selectedBody) return;
  selectedBody.replaceChildren();
  for (const assigned of reservation.assigned) {
    const row = document.createElement("tr");
    row.className = "block-assigned-room";
    row.dataset.roomId = assigned.id;
    for (const value of [
      assigned.number, assigned.room_type, reservation.check_in_display,
      reservation.check_out_display, reservation.guest_count,
    ]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    selectedBody.append(row);
  }
  if (reservation.assignable) {
    const row = document.createElement("tr");
    row.className = "block-room-entry";
    const roomCell = document.createElement("td");
    const form = document.createElement("form");
    form.method = "post";
    form.className = "block-room-entry-form";
    for (const [name, value] of [
      ["csrfmiddlewaretoken", csrfToken], ["date", dateInput.value],
      ["reservation", reservation.id],
    ]) {
      const hidden = document.createElement("input");
      hidden.type = "hidden";
      hidden.name = name;
      hidden.value = value || "";
      form.append(hidden);
    }
    const input = document.createElement("input");
    input.id = "block-room-number";
    input.name = "room_number";
    input.maxLength = 10;
    input.autocomplete = "off";
    input.required = true;
    form.append(input);
    roomCell.append(form);
    row.append(roomCell);
    for (const value of [
      reservation.room_type, reservation.check_in_display,
      reservation.check_out_display, reservation.guest_count,
    ]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    selectedBody.append(row);
  }
  document.querySelectorAll("[data-block-date-cell]").forEach(cell => {
    cell.querySelector(".block-calendar-assign-form")?.remove();
    const available = availableNumbers.includes(cell.dataset.roomNumber);
    if (!reservation.assignable || !available || cell.dataset.occupied === "true" ||
        cell.dataset.locked === "true" || cell.dataset.date < reservation.check_in ||
        cell.dataset.date >= reservation.check_out) return;
    const form = document.createElement("form");
    form.method = "post";
    form.className = "block-calendar-assign-form";
    for (const [name, value] of [
      ["csrfmiddlewaretoken", csrfToken], ["date", dateInput.value],
      ["reservation", reservation.id], ["room", cell.dataset.room],
      ["stay_date", cell.dataset.date],
    ]) {
      const hidden = document.createElement("input");
      hidden.type = "hidden";
      hidden.name = name;
      hidden.value = value || "";
      form.append(hidden);
    }
    const button = document.createElement("button");
    button.type = "submit";
    button.textContent = "+";
    button.setAttribute("aria-label", `${cell.dataset.roomNumber} numaralı odayı ${cell.dataset.date} tarihi için ata`);
    form.append(button);
    cell.append(form);
  });
};

async function selectArrival(row) {
  const sequence = ++selectionSequence;
  document.querySelector(".block-arrival.is-selected")?.classList.remove("is-selected");
  row.classList.add("is-selected");
  detailLink.href = row.dataset.detailUrl;
  detailLink.hidden = false;
  const panelUrl = row.dataset.selectionUrl;
  selectedPanel.dataset.selectionUrl = panelUrl;
  history.replaceState(null, "", `?date=${encodeURIComponent(dateInput.value)}&reservation=${row.dataset.id}${document.querySelector("[data-monthly-toggle]").checked ? "&monthly=1" : ""}`);
  const reservation = {
    id: Number(row.dataset.id), room_type: row.dataset.type,
    check_in: row.dataset.checkIn, check_in_display: row.dataset.checkInDisplay,
    check_out: row.dataset.checkOut, check_out_display: row.dataset.checkOutDisplay,
    guest_count: row.dataset.guests, room_count: Number(row.dataset.roomCount),
    assigned: JSON.parse(row.dataset.rooms),
  };
  reservation.remaining = reservation.room_count - reservation.assigned.length;
  reservation.assignable = reservation.remaining > 0;
  formatReservationRows(reservation);
  try {
    const response = await fetch(`${panelUrl}?date=${encodeURIComponent(dateInput.value)}`, {
      headers: {Accept: "application/json"},
    });
    if (!response.ok) throw new Error(`Reservation selection failed: ${response.status}`);
    const payload = await response.json();
    if (sequence !== selectionSequence) return;
    formatReservationRows(payload, payload.available_numbers);
  } catch (error) {
    if (sequence === selectionSequence) console.error(error);
  }
}

document.querySelectorAll("[data-arrival-row]").forEach(row => {
  row.addEventListener("click", event => {
    if (event.target.closest("input")) return;
    event.preventDefault();
    selectArrival(row);
  });
  row.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      selectArrival(row);
    }
  });
});
document.querySelectorAll("[data-grid-cell]").forEach(cell => {
  cell.addEventListener("click", () => {
    document.querySelector(".block-calendar .is-selected")?.classList.remove("is-selected");
    cell.classList.add("is-selected");
  });
});
document.querySelectorAll("[data-block-date-cell]").forEach(cell => {
  cell.addEventListener("contextmenu", event => {
    event.preventDefault();
    document.querySelector(".block-calendar .is-selected")?.classList.remove("is-selected");
    cell.classList.add("is-selected");
    lockForm.elements.room.value = cell.dataset.room;
    lockForm.elements.stay_date.value = cell.dataset.date;
    lockForm.elements.reservation.value = cell.dataset.reservation || "";
    lockMenu.querySelector("[data-block-lock]").disabled = cell.dataset.locked === "true" || cell.dataset.occupied !== "true";
    lockMenu.querySelector("[data-block-unlock]").disabled = cell.dataset.locked !== "true";
    const link = lockMenu.querySelector("[data-block-new-reservation]");
    link.hidden = cell.dataset.occupied === "true";
    lockForm.hidden = cell.dataset.occupied !== "true";
    const url = new URL(link.href, window.location.href);
    url.searchParams.set("block_room", cell.dataset.room);
    url.searchParams.set("block_date", cell.dataset.date);
    link.href = url.href;
    lockMenu.hidden = false;
    const rect = lockMenu.getBoundingClientRect();
    lockMenu.style.left = `${Math.max(0, Math.min(event.clientX, window.innerWidth - rect.width))}px`;
    lockMenu.style.top = `${Math.max(0, Math.min(event.clientY, window.innerHeight - rect.height))}px`;
    (cell.dataset.occupied === "true"
      ? lockMenu.querySelector(cell.dataset.locked === "true" ? "[data-block-unlock]" : "[data-block-lock]")
      : link).focus();
  });
  cell.addEventListener("dragstart", event => {
    if (cell.dataset.occupied !== "true" || cell.dataset.locked === "true") {
      event.preventDefault();
      return;
    }
    event.dataTransfer.setData("text/plain", JSON.stringify({
      reservation: cell.dataset.reservation, sourceRoom: cell.dataset.room,
      sourceRoomNumber: cell.dataset.roomNumber,
      checkIn: cell.dataset.checkIn, checkOut: cell.dataset.checkOut,
      sourceDate: cell.dataset.date,
    }));
    event.dataTransfer.effectAllowed = "move";
  });
  cell.addEventListener("dragover", event => {
    if (cell.dataset.occupied === "false" && cell.dataset.locked === "false") {
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      cell.classList.add("is-drag-target");
    }
  });
  cell.addEventListener("dragleave", () => cell.classList.remove("is-drag-target"));
  cell.addEventListener("drop", event => {
    event.preventDefault();
    cell.classList.remove("is-drag-target");
    if (cell.dataset.occupied !== "false" || cell.dataset.locked === "true") return;
    let source;
    try { source = JSON.parse(event.dataTransfer.getData("text/plain")); } catch { return; }
    if (!source?.reservation ||
        (source.sourceRoom === cell.dataset.room && source.sourceDate === cell.dataset.date) ||
        cell.dataset.date < source.checkIn || cell.dataset.date >= source.checkOut) return;
    moveForm.elements.reservation.value = source.reservation;
    moveForm.elements.source_room.value = source.sourceRoom;
    moveForm.elements.target_room.value = cell.dataset.room;
    moveForm.elements.target_date.value = cell.dataset.date;
    // Tarih sütunu değişmişse önce tarih onayı istenir.
    // Aynı tarihli oda değişikliklerinde mevcut onay akışı aynen korunur.
    const sourceDate = String(source.sourceDate || "").trim().slice(0, 10);
    const targetDate = String(cell.dataset.date || "").trim().slice(0, 10);
    if (sourceDate === targetDate) {
      askOriginalMoveConfirmation();
      return;
    }
    const dateConfirmation = document.querySelector("[data-move-date-confirmation]");
    const displaySourceDate = sourceDate.includes("-") ? sourceDate.split("-").reverse().join(".") : sourceDate;
    const displayTargetDate = targetDate.includes("-") ? targetDate.split("-").reverse().join(".") : targetDate;
    const dateMessage = "İşleme devam etmek ister misiniz?\\n\\nOda: " +
      (source.sourceRoomNumber || cell.dataset.roomNumber) +
      "\\nTarih: " + displaySourceDate + " → " + displayTargetDate;
    if (!dateConfirmation) {
      if (window.confirm(dateMessage)) askOriginalMoveConfirmation();
      return;
    }
    const message = dateConfirmation.querySelector("[data-move-date-message]");
    if (message) message.textContent = dateMessage;
    try {
      dateConfirmation.showModal();
      dateConfirmation.querySelector("[data-move-date-no]")?.focus();
    } catch (error) {
      if (window.confirm(dateMessage)) askOriginalMoveConfirmation();
    }
  });
});
document.addEventListener("click", event => {
  if (!event.target.closest("[data-block-context-menu]") || event.target.closest("[data-block-new-reservation]")) lockMenu.hidden = true;
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !lockMenu.hidden) lockMenu.hidden = true;
});
document.querySelector("[data-monthly-toggle]")?.addEventListener("change", () => {
  const form = document.querySelector("#block-date-form");
  const hidden = form.querySelector('input[name="monthly"][type="hidden"]');
  hidden?.remove();
  form.requestSubmit();
});
const confirmation = document.querySelector("[data-block-confirmation]");
if (confirmation) {
  confirmation.removeAttribute("open");
  confirmation.showModal();
  window.makeDialogDraggable(confirmation, confirmation.querySelector("[data-drag-handle]"));
  confirmation.addEventListener("cancel", event => {
    event.preventDefault();
    confirmation.close();
    document.querySelector("#block-room-number")?.focus();
  });
  confirmation.querySelector("a").addEventListener("click", event => {
    event.preventDefault();
    confirmation.close();
    document.querySelector("#block-room-number")?.focus();
  });
}

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && event.key.toLowerCase() === "b") {
    event.preventDefault();
    window.location.href = document.querySelector(".block-shortcuts a.active").href;
  }
});

const moveDateConfirmation = document.querySelector("[data-move-date-confirmation]");
const originalMoveConfirmation = document.querySelector("[data-shared-confirmation]");
const askOriginalMoveConfirmation = () => {
  if (!originalMoveConfirmation) {
    if (window.confirm(moveForm.dataset.confirm || "Rezervasyonun odasını değiştirmek istiyor musunuz?")) {
      moveForm.requestSubmit();
    }
    return;
  }
  originalMoveConfirmation.querySelector("[data-confirm-message]").textContent =
    "Oda transfer edilecektir. Onaylıyor musunuz?";
  originalMoveConfirmation.showModal();
  originalMoveConfirmation.querySelector("[data-confirm-no]")?.focus();
};
moveDateConfirmation?.querySelector("[data-move-date-yes]")?.addEventListener("click", () => {
  moveDateConfirmation.close();
  askOriginalMoveConfirmation();
});
moveDateConfirmation?.querySelector("[data-move-date-no]")?.addEventListener("click", () => {
  moveDateConfirmation.close();
});
originalMoveConfirmation?.querySelector("[data-confirm-yes]")?.addEventListener("click", () => {
  originalMoveConfirmation.close();
  moveForm.requestSubmit();
});
originalMoveConfirmation?.querySelector("[data-confirm-no]")?.addEventListener("click", () => {
  originalMoveConfirmation.close();
});
