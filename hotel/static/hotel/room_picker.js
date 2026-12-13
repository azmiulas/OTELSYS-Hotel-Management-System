(() => {
const roomPicker = document.querySelector("[data-room-search-dialog]");
const reservationForm = document.querySelector("[data-reservation-form]");

if (roomPicker && reservationForm) {
  const roomField = reservationForm.elements.room;
  const roomCell = reservationForm.querySelector("[data-room-picker-cell]");
  const roomRows = reservationForm.querySelector("[data-room-assignment-rows]");
  const checkIn = reservationForm.elements.check_in;
  const checkOut = reservationForm.elements.check_out;
  const roomType = reservationForm.elements.room_type;
  const results = roomPicker.querySelector("[data-room-search-results]");
  const status = roomPicker.querySelector("[data-room-search-status]");
  let selectedRoom = null;
  let showAllRooms = false;
  let activeCell = roomCell;

  const openRoomSearch = (cell) => {
    activeCell = cell;
    selectedRoom = null;
    showAllRooms = false;
    roomPicker.showModal();
    loadRooms();
  };

  const setRoomField = (field, room) => {
    if (!field) return;
    if (field.tagName === "SELECT") {
      let option = [...field.options].find((item) => item.value === String(room.id));
      // Search results are authoritative; keep the selected room even if the
      // select was rendered with an out-of-date or incomplete option list.
      if (!option) {
        option = document.createElement("option");
        option.value = String(room.id);
        option.textContent = room.number;
        field.append(option);
      } else {
        option.textContent = room.number;
      }
      field.value = String(room.id);
    } else {
      field.value = room.id;
    }
    field.dispatchEvent(new Event("change", { bubbles: true }));
  };

  const selectRoom = (room) => {
    // The first row of a not-yet-saved reservation is saved through the main
    // ReservationForm.room field. Extra new rows use their hidden assignment;
    // saved, unassigned room-plan rows use the room-options select.
    const primaryNewRow = activeCell.closest("[data-primary-room]");
    const field = primaryNewRow
      ? roomField
      : activeCell.querySelector("[data-room-picker-value]")
        || activeCell.querySelector('[name="new_room_assigned_room_id"]')
        || activeCell.querySelector('[name="assigned_room_id"]')
        || activeCell.querySelector('[name="room_plan_room_id"]')
        || roomField;
    setRoomField(field, room);
    // For a new primary row, also keep its row-specific POST value in sync
    // when present. The primary room itself remains owned by form.room.
    if (primaryNewRow) {
      const rowAssignment = activeCell.querySelector('[name="new_room_assigned_room_id"]');
      if (rowAssignment) rowAssignment.value = "";
    }
    activeCell.dataset.roomNumber = room.number;
    const display = activeCell.querySelector("[data-room-number-display]");
    if (display) {
      display.textContent = room.number;
      if (display.tagName !== "A") display.hidden = false;
    }
    roomPicker.close();
  };

  const updateAssignmentValues = () => {
    for (const [key, name] of [
      ["room-type", "room_type"],
      ["check-in", "check_in"],
      ["check-out", "check_out"],
      ["board", "board"],
      ["guests", "guest_count"],
      ["price", "price"],
      ["currency", "currency"],
      ["credit", "credit_type"],
      ["payment", "payment_type"],
    ]) {
      const field = reservationForm.elements[name];
      const value = reservationForm.querySelector(`[data-room-value="${key}"]`);
      if (field && value) {
        value.textContent = field.value;
      }
    }
  };

  const loadRooms = async () => {
    results.replaceChildren();
    status.textContent = roomPicker.dataset.loadingMessage;
    const row = activeCell.closest("tr");
    const rowCheckIn = row.querySelector('[name="new_room_check_in"]')
      || row.querySelector('[name="check_in"]') || checkIn;
    const rowCheckOut = row.querySelector('[name="new_room_check_out"]')
      || row.querySelector('[name="check_out"]') || checkOut;
    // Search by the currently selected room-type plan, not the room's old
    // assigned type. An ECO room can remain assigned while its plan is changed to TWN.
    const planRows = [...reservationForm.querySelectorAll("[data-room-type-plan-row]")];
    const linkedPlan = row.dataset.typePlanId
      ? planRows.find((item) => item.dataset.planId === row.dataset.typePlanId)
      : row.dataset.sourceKey
        ? planRows.find((item) => item.dataset.previewKey === row.dataset.sourceKey)
        : planRows[0];
    const selectedPlanType = linkedPlan?.querySelector('[data-room-type-plan-field="room_type"]')?.value;
    const rowType = selectedPlanType
      || row.querySelector('[data-preview-value="room_type"]')?.textContent?.trim()
      || roomType.value
      || row.dataset.roomType;
    if (!rowCheckIn.value || !rowCheckOut.value) {
      status.textContent = roomPicker.dataset.errorMessage;
      return;
    }

    const url = new URL(roomPicker.dataset.searchUrl, window.location.href);
    url.searchParams.set("check_in", rowCheckIn.value);
    url.searchParams.set("check_out", rowCheckOut.value);
    if (roomPicker.dataset.reservationId) {
      url.searchParams.set("reservation", roomPicker.dataset.reservationId);
    }
    if (showAllRooms) {
      url.searchParams.set("all", "1");
    } else {
      url.searchParams.set("room_type", rowType);
    }

    try {
      const response = await fetch(url, { headers: { Accept: "application/json" } });
      const payload = await response.json();
      if (!response.ok) {
        status.textContent = payload.error || roomPicker.dataset.errorMessage;
        return;
      }

      for (const room of payload.rooms) {
        const row = document.createElement("tr");
        row.tabIndex = 0;
        row.dataset.roomId = room.id;
        for (const value of [
          room.number,
          room.room_type,
          room.floor,
          room.dirty_days ?? "",
          room.person_count,
          room.status,
        ]) {
          const cell = document.createElement("td");
          cell.textContent = value;
          row.append(cell);
        }
        row.addEventListener("click", () => {
          roomPicker.querySelector("[data-room-search-results] .is-selected")?.classList.remove("is-selected");
          row.classList.add("is-selected");
          selectedRoom = room;
        });
        row.addEventListener("dblclick", () => selectRoom(room));
        row.addEventListener("keydown", (event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            selectRoom(room);
          }
        });
        results.append(row);
      }
      if (!payload.rooms.length) {
        status.textContent = roomPicker.dataset.emptyMessage;
      }
    } catch {
      status.textContent = roomPicker.dataset.errorMessage;
    }
  };

  for (const tab of reservationForm.querySelectorAll("[data-reservation-tab]")) {
    tab.addEventListener("click", () => {
      for (const candidate of reservationForm.querySelectorAll("[data-reservation-tab]")) {
        candidate.setAttribute("aria-selected", String(candidate === tab));
      }
      for (const panel of reservationForm.querySelectorAll("[data-reservation-panel]")) {
        panel.hidden = panel.dataset.reservationPanel !== tab.dataset.reservationTab;
      }
      if (tab.dataset.reservationTab === "rooms") {
        updateAssignmentValues();
      }
    });
  }
  if (reservationForm.dataset.initialTab) {
    reservationForm.querySelector(`[data-reservation-tab="${reservationForm.dataset.initialTab}"]:not(:disabled)`)?.click();
  }

  roomRows.querySelector("tr:not([hidden])")?.classList.add("is-selected");
  roomRows.addEventListener("click", (event) => {
    const row = event.target.closest("tr");
    if (!row || !roomRows.contains(row)) return;
    roomRows.querySelector("tr.is-selected")?.classList.remove("is-selected");
    row.classList.add("is-selected");
    row.querySelector('input[type="date"]:not(:disabled)')?.focus();
    const cell = event.target.closest("[data-room-picker-cell]");
    if (!cell) return;
    const button = cell.querySelector("[data-room-picker-open]");
    if (event.target === button && !button.disabled) {
      openRoomSearch(cell);
    } else if (button && !button.disabled) {
      button.hidden = false;
    }
  });
  const customerTable = reservationForm.querySelector('[data-reservation-panel="customers"] .reservation-customer-table');
  customerTable?.addEventListener("click", (event) => {
    const cell = event.target.closest("[data-customer-room-picker-cell]");
    if (!cell || !customerTable.contains(cell)) return;
    const customerRow = cell.closest("[data-customer-room-position]");
    const position = customerRow?.dataset.customerRoomPosition;
    if (!position) return;
    const roomRow = [...roomRows.querySelectorAll("[data-room-preview], [data-room-stay], [data-room-assignment-row]")]
      .find((candidate) => candidate.dataset.position === position);
    const roomCell = roomRow?.querySelector("[data-room-picker-cell]");
    if (!roomCell) return;
    const button = cell.querySelector("[data-customer-room-picker-open]");
    if (event.target === button) {
      if (!button.disabled) openRoomSearch(roomCell);
    } else if (button && !button.disabled) {
      button.hidden = false;
    }
  });
  for (const field of reservationForm.querySelectorAll("[data-single-room-field], [data-single-room-date]")) {
    const name = field.dataset.singleRoomField || field.dataset.singleRoomDate;
    const source = reservationForm.elements[name];
    if (!source) continue;
    if (field.tagName === "SELECT" && source.tagName === "SELECT") {
      field.replaceChildren(...[...source.options].map((option) => option.cloneNode(true)));
    }
    const sync = () => { field.value = source.value; };
    sync();
    source.addEventListener("change", sync);
    field.disabled = source.disabled;
    const applyValue = () => {
      source.value = field.value;
      source.dispatchEvent(new Event("change", { bubbles: true }));
      if (name === "price" || name === "currency") {
        const planField = reservationForm.querySelector(`[data-room-type-plan-field="${name}"]`);
        if (planField) {
          planField.value = field.value;
          planField.dispatchEvent(new Event("input", { bubbles: true }));
        }
      }
    };
    field.addEventListener("change", applyValue);
    if (name === "price") field.addEventListener("input", applyValue);
  }
  roomPicker.querySelector("[data-room-search-all]").addEventListener("click", () => {
    showAllRooms = true;
    selectedRoom = null;
    loadRooms();
  });
  roomPicker.querySelector("[data-room-search-confirm]").addEventListener("click", () => {
    if (selectedRoom) {
      selectRoom(selectedRoom);
    }
  });
  roomPicker.querySelector("[data-room-search-close]").addEventListener("click", () => {
    roomPicker.close();
  });

  for (const name of ["room_type", "check_in", "check_out", "board", "guest_count", "price", "currency", "credit_type", "payment_type"]) {
    reservationForm.elements[name]?.addEventListener("change", updateAssignmentValues);
  }
  updateAssignmentValues();

  const combinedSaveButton = reservationForm.querySelector("[data-save-reservation-and-rooms]");
  if (combinedSaveButton) {
    combinedSaveButton.addEventListener("click", async () => {
      const roomOptionsForm = document.getElementById("room-options-form");
      if (!roomOptionsForm) {
        reservationForm.action = combinedSaveButton.dataset.saveAction || reservationForm.action;
        reservationForm.requestSubmit();
        return;
      }
      combinedSaveButton.disabled = true;
      try {
        const response = await fetch(roomOptionsForm.action, {
          method: "POST",
          body: new FormData(roomOptionsForm),
          credentials: "same-origin",
          headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
        });
        const result = await response.json();
        if (!response.ok || !result.success) {
          window.alert(result.message || "Oda bilgileri kaydedilemedi.");
          combinedSaveButton.disabled = false;
          return;
        }
        reservationForm.action = combinedSaveButton.dataset.saveAction || reservationForm.action;
        reservationForm.requestSubmit();
      } catch {
        window.alert("Oda bilgileri kaydedilemedi. Bağlantıyı kontrol edip tekrar deneyin.");
        combinedSaveButton.disabled = false;
      }
    });
  }
}
})();
