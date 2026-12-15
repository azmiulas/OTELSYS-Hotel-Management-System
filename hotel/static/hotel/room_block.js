const dateInput = document.querySelector(".block-date-form input[type='date']");
dateInput?.addEventListener("change", () => dateInput.form.requestSubmit());

document.querySelectorAll("[data-block-refresh]").forEach(button => button.addEventListener("click", () => {
  window.location.reload();
}));

document.addEventListener("focusin", event => {
  const input = event.target;
  if (!(input instanceof HTMLInputElement) || !input.closest(".block-room-entry-form") || input.dataset.caretPlaced) return;
  input.dataset.caretPlaced = "true";
  requestAnimationFrame(() => input.setSelectionRange(input.value.length, input.value.length));
});

// Commit a manually entered room number as soon as the room cell loses focus.
 // This lets staff type a room number and tap anywhere else without pressing Enter.
document.addEventListener("change", event => {
  const input = event.target;
  if (!(input instanceof HTMLInputElement) ||
      input.name !== "room_number" ||
      !input.closest(".block-room-entry-form")) return;
  const form = input.closest("form");
  if (!form || !input.value.trim() || form.dataset.submitting === "true") return;
  form.dataset.submitting = "true";
  form.requestSubmit();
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
    const assignmentCount = document.querySelector("[data-block-assignment-count]");
    if (assignmentCount) assignmentCount.textContent = "—";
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
  const assignmentCount = document.querySelector("[data-block-assignment-count]");
  if (assignmentCount) assignmentCount.textContent = `${reservation.assigned.length}/${reservation.room_count} oda`;
  for (const assigned of reservation.assigned) {
    const row = document.createElement("tr");
    row.className = "block-assigned-room";
    row.dataset.roomId = assigned.id;
    const roomCell = document.createElement("td");
    const editForm = document.createElement("form");
    editForm.method = "post";
    editForm.className = "block-room-entry-form";
    for (const [name, value] of [
      ["csrfmiddlewaretoken", csrfToken], ["date", dateInput.value],
      ["reservation", reservation.id], ["replace_room_id", assigned.id],
    ]) {
      const hidden = document.createElement("input");
      hidden.type = "hidden";
      hidden.name = name;
      hidden.value = value || "";
      editForm.append(hidden);
    }
    const roomInput = document.createElement("input");
    roomInput.name = "room_number";
    roomInput.maxLength = 10;
    roomInput.autocomplete = "off";
    roomInput.value = assigned.number;
    roomInput.setAttribute("aria-label", "Atanmış oda numarasını değiştir");
    roomInput.addEventListener("keydown", event => {
      if (event.key === "Enter") { event.preventDefault(); editForm.requestSubmit(); }
    });
    editForm.append(roomInput);
    roomCell.append(editForm);
    row.append(roomCell);
    for (const value of [
      assigned.room_type, reservation.check_in_display,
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
    input.addEventListener("keydown", event => {
      if (event.key === "Enter") { event.preventDefault(); form.requestSubmit(); }
    });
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
 if(window.matchMedia?.("(pointer: coarse)").matches){
  let timer=null,origin=null;
  const cancel=()=>{if(timer)window.clearTimeout(timer);timer=null};
  cell.addEventListener("pointerdown",e=>{if(e.pointerType!=="touch")return;origin={x:e.clientX,y:e.clientY};cancel();timer=window.setTimeout(()=>{cell.dispatchEvent(new MouseEvent("contextmenu",{bubbles:true,cancelable:true,clientX:origin.x,clientY:origin.y}));timer=null},550)});
  cell.addEventListener("pointermove",e=>{if(!origin||Math.hypot(e.clientX-origin.x,e.clientY-origin.y)>12)cancel()});
  ["pointerup","pointercancel","pointerleave"].forEach(t=>cell.addEventListener(t,cancel));
 }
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
document.querySelectorAll("[data-grid-cell], [data-block-date-cell]").forEach(cell => {
  cell.addEventListener("click", () => {
    document.querySelector(".block-calendar tr.is-row-selected")?.classList.remove("is-row-selected");
    document.querySelector(".block-calendar .is-selected")?.classList.remove("is-selected");
    cell.closest("tr")?.classList.add("is-row-selected");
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
    const hasReservation = cell.dataset.occupied === "true";
    const isLocked = cell.dataset.locked === "true";
    const link = lockMenu.querySelector("[data-block-new-reservation]");
    const lockButton = lockMenu.querySelector("[data-block-lock]");
    const unlockButton = lockMenu.querySelector("[data-block-unlock]");

    // Empty cells ask for stay length; occupied cells open their reservation in the same overlay.
    link.hidden = false;
    link.dataset.blockOccupied = hasReservation && Boolean(cell.dataset.reservation) ? "true" : "false";
    if (link.dataset.blockOccupied === "true") {
      const url = new URL(`/reservations/${cell.dataset.reservation}/screen/`, window.location.href);
      url.searchParams.delete("modal");
      link.href = url.href;
    } else {
      const url = new URL(link.href, window.location.href);
      url.searchParams.set("block_room", cell.dataset.room);
      url.searchParams.set("block_date", cell.dataset.date);
      url.searchParams.delete("modal");
      link.href = url.href;
    }

    // Lock actions are available only for a reservation; only the applicable action is enabled.
    lockButton.disabled = !hasReservation || isLocked;
    unlockButton.disabled = !hasReservation || !isLocked;
    lockForm.hidden = false;
    lockMenu.hidden = false;
    const rect = lockMenu.getBoundingClientRect();
    lockMenu.style.left = `${Math.max(0, Math.min(event.clientX, window.innerWidth - rect.width))}px`;
    lockMenu.style.top = `${Math.max(0, Math.min(event.clientY, window.innerHeight - rect.height))}px`;
    link.focus();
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
      guestName: cell.dataset.guestName,
      reservationNumber: cell.dataset.reservationNumber,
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
        (source.sourceRoom === cell.dataset.room && source.sourceDate === cell.dataset.date)) return;
    const sourceDate = String(source.sourceDate || "").slice(0, 10);
    const targetDate = String(cell.dataset.date || "").slice(0, 10);
    const displayDate = value => value && value.includes("-") ? value.split("-").reverse().join(".") : value;
    const shiftDate = value => {
      const d = new Date(value + "T00:00:00Z");
      const delta = (new Date(targetDate + "T00:00:00Z") - new Date(sourceDate + "T00:00:00Z")) / 86400000;
      d.setUTCDate(d.getUTCDate() + delta);
      return d.toISOString().slice(0, 10);
    };
    moveForm.elements.reservation.value = source.reservation;
    moveForm.elements.source_room.value = source.sourceRoom;
    moveForm.elements.target_room.value = cell.dataset.room;
    moveForm.elements.source_date.value = sourceDate;
    moveForm.elements.target_date.value = targetDate;
    const roomChange = source.sourceRoom !== cell.dataset.room;
    const dateChange = sourceDate !== targetDate;
    const lines = [
      "İşleme devam etmek istiyor musunuz?",
      "",
      "Misafir: " + (source.guestName || "Misafir"),
      "Rezervasyon No: " + (source.reservationNumber || source.reservation),
      "Oda: " + (source.sourceRoomNumber || source.sourceRoom) + (roomChange ? " → " + cell.dataset.roomNumber : ""),
      "Giriş: " + displayDate(source.checkIn) + (dateChange ? " → " + displayDate(shiftDate(source.checkIn)) : ""),
      "Çıkış: " + displayDate(source.checkOut) + (dateChange ? " → " + displayDate(shiftDate(source.checkOut)) : "")
    ];
    const message = document.querySelector("[data-move-date-message]");
    if (message) message.textContent = lines.join("\n");
    const dialog = document.querySelector("[data-move-date-confirmation]");
    if (!dialog) {
      if (window.confirm(lines.join("\n"))) moveForm.requestSubmit();
      return;
    }
    try {
      dialog.showModal();
      dialog.querySelector("[data-move-date-no]")?.focus();
    } catch {
      if (window.confirm(lines.join("\n"))) moveForm.requestSubmit();
    }
  });
});
const stayDialog = document.querySelector("[data-block-stay-dialog]");
const stayForm = stayDialog?.querySelector("[data-block-stay-form]");
const stayDaysInput = stayDialog?.querySelector("#block-stay-days");
const newReservationLink = document.querySelector("[data-block-new-reservation]");
newReservationLink?.addEventListener("click", event => {
  event.preventDefault();
  lockMenu.hidden = true;
  if (newReservationLink.dataset.blockOccupied === "true") {
    window.open(newReservationLink.href, "_blank", "noopener");
    return;
  }
  if (!stayDialog?.showModal) return;
  stayDaysInput.value = "1";
  stayDialog.showModal();
  stayDaysInput.focus();
  stayDaysInput.select();
});
stayForm?.addEventListener("submit", event => {
  event.preventDefault();
  if (event.submitter?.value !== "continue") {
    stayDialog.close();
    return;
  }
  const nights = Number(stayDaysInput.value);
  if (!Number.isInteger(nights) || nights < 1 || nights > 365) {
    stayDaysInput.focus();
    return;
  }
  const url = new URL(newReservationLink.href, window.location.href);
  url.searchParams.set("stay_days", String(nights));
  newReservationLink.href = url.href;
  stayDialog.close();
  window.open(url.href, "_blank", "noopener");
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
moveDateConfirmation?.querySelector("[data-move-date-yes]")?.addEventListener("click", () => {
  moveDateConfirmation.close();
  moveForm.requestSubmit();
});
moveDateConfirmation?.querySelector("[data-move-date-no]")?.addEventListener("click", () => {
  moveDateConfirmation.close();
});

// Keep the room grid moving while a reservation is dragged near any edge.
// The calendar itself owns both axes, so off-screen rooms and dates remain reachable.
const blockCalendarScroller = document.querySelector(".block-calendar-wrap");
if (blockCalendarScroller) {
  let dragPoint = null;
  let scrollFrame = 0;
  const edgeSize = 58;
  const maxStep = 22;

  const stopAutoScroll = () => {
    dragPoint = null;
    if (scrollFrame) cancelAnimationFrame(scrollFrame);
    scrollFrame = 0;
  };

  const scrollWhileDragging = () => {
    if (!dragPoint || !blockCalendarScroller.isConnected) {
      stopAutoScroll();
      return;
    }
    const rect = blockCalendarScroller.getBoundingClientRect();
    const edge = 84;
    const speedFor = (position, start, end) => {
      if (position < start + edge) {
        return -maxStep * Math.min(1, (start + edge - position) / edge);
      }
      if (position > end - edge) {
        return maxStep * Math.min(1, (position - (end - edge)) / edge);
      }
      return 0;
    };
    const dx = speedFor(dragPoint.x, rect.left, rect.right);
    const dy = speedFor(dragPoint.y, rect.top, rect.bottom);
    if (dx) {
      const maxLeft = Math.max(0, blockCalendarScroller.scrollWidth - blockCalendarScroller.clientWidth);
      blockCalendarScroller.scrollLeft = Math.max(0, Math.min(maxLeft, blockCalendarScroller.scrollLeft + dx));
    }
    if (dy) {
      const maxTop = Math.max(0, blockCalendarScroller.scrollHeight - blockCalendarScroller.clientHeight);
      blockCalendarScroller.scrollTop = Math.max(0, Math.min(maxTop, blockCalendarScroller.scrollTop + dy));
    }
    scrollFrame = requestAnimationFrame(scrollWhileDragging);
  };

  // Capture drag coordinates at document level so moving across cells or
  // reaching the calendar's right edge cannot interrupt horizontal scrolling.
  const updateDragPoint = event => {
    if (!event.dataTransfer?.types?.includes("text/plain")) return;
    // Some browsers throttle dragover while the pointer crosses table gaps.
    // The source's drag event continues to report the pointer coordinates.
    if (event.clientX < 0 || event.clientY < 0) return;
    dragPoint = {x: event.clientX, y: event.clientY};
    if (!scrollFrame) scrollFrame = requestAnimationFrame(scrollWhileDragging);
  };
  document.addEventListener("dragover", updateDragPoint, true);
  document.addEventListener("drag", updateDragPoint, true);
  // Do not stop on dragleave: it bubbles from every calendar cell and can
  // fire while the pointer is merely moving between adjacent date/room cells.
  blockCalendarScroller.addEventListener("drop", stopAutoScroll);
  document.addEventListener("dragend", stopAutoScroll);
  window.addEventListener("blur", stopAutoScroll);
}


/* Keyboard navigation: arrows move through the calendar and the arrival list. */
const moveCalendarFocus = (current, direction) => {
  const row = current.closest("tr");
  const table = current.closest(".block-calendar");
  if (!row || !table) return false;
  const column = current.cellIndex;
  const rows = [...table.tBodies[0].rows];
  let index = rows.indexOf(row);
  const step = direction === "up" ? -1 : direction === "down" ? 1 : 0;
  if (step) {
    for (index += step; index >= 0 && index < rows.length; index += step) {
      const candidate = rows[index]?.cells[column];
      if (candidate && !rows[index].hidden && candidate.matches("[data-grid-cell], [data-block-date-cell]")) {
        candidate.focus({preventScroll:true});
        candidate.scrollIntoView({block:"nearest",inline:"nearest"});
        return true;
      }
    }
    return false;
  }
  const cells = [...row.cells];
  const cellIndex = cells.indexOf(current);
  const next = cells[cellIndex + (direction === "left" ? -1 : 1)];
  if (next && next.matches("[data-grid-cell], [data-block-date-cell]")) {
    next.focus({preventScroll:true});
    next.scrollIntoView({block:"nearest",inline:"nearest"});
    return true;
  }
  return false;
};
document.querySelector(".block-calendar-wrap")?.addEventListener("keydown", event => {
  if (!["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"].includes(event.key)) return;
  if (event.target.matches("input,select,textarea,button,a,[contenteditable=true]")) return;
  const cell = event.target.closest("[data-grid-cell], [data-block-date-cell]");
  if (!cell) return;
  const direction = ({ArrowUp:"up",ArrowDown:"down",ArrowLeft:"left",ArrowRight:"right"})[event.key];
  if (moveCalendarFocus(cell, direction)) event.preventDefault();
});
document.querySelector(".block-arrivals-table tbody")?.addEventListener("keydown", event => {
  if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
  if (event.target.matches("input,select,textarea,button,a")) return;
  const current = event.target.closest("[data-arrival-row]");
  if (!current) return;
  const rows = [...document.querySelectorAll("[data-arrival-row]:not([hidden])")];
  const index = rows.indexOf(current);
  const next = rows[index + (event.key === "ArrowDown" ? 1 : -1)];
  if (!next) return;
  event.preventDefault();
  next.focus();
  selectArrival(next);
  next.scrollIntoView({block:"nearest"});
});
