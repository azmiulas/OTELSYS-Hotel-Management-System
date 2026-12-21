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
    // A selected physical room may have a different type from the reservation
    // plan. Never silently change the booked type: ask first, then synchronize
    // the matching room-type plan only when the user confirms.
    const selectedRow = activeCell.closest("tr");
    const planRows = [...reservationForm.querySelectorAll("[data-room-type-plan-row]")];
    const linkedPlan = selectedRow?.dataset.typePlanId
      ? planRows.find((item) => item.dataset.planId === selectedRow.dataset.typePlanId)
      : selectedRow?.dataset.sourceKey
        ? planRows.find((item) => item.dataset.previewKey === selectedRow.dataset.sourceKey)
        : planRows[0];
    const plannedTypeField = linkedPlan?.querySelector('[data-room-type-plan-field="room_type"]');
    const plannedType = plannedTypeField?.value || reservationForm.elements.room_type?.value;
    if (plannedType && room.room_type && plannedType !== room.room_type) {
      const accepted = window.confirm(
        `Seçtiğiniz ${room.number} numaralı oda ${room.room_type} tipindedir. Rezervasyon oda tipi ${plannedType} olarak kayıtlı. Oda tipini ${room.room_type} olarak değiştirmek istiyor musunuz?`
      );
      if (!accepted) return;
      if (plannedTypeField) {
        plannedTypeField.value = room.room_type;
        plannedTypeField.dispatchEvent(new Event("change", { bubbles: true }));
      }
      const roomTypeSelect = selectedRow?.querySelector('select[name="room_type"][form="room-options-form"]');
      if (roomTypeSelect) roomTypeSelect.value = room.room_type;
      if (reservationForm.elements.room_type) {
        reservationForm.elements.room_type.value = room.room_type;
        reservationForm.elements.room_type.dispatchEvent(new Event("change", { bubbles: true }));
      }
      const typeCell = selectedRow?.querySelector('[data-room-value="room-type"]');
      if (typeCell) typeCell.textContent = room.room_type;
      if (selectedRow) selectedRow.dataset.roomType = room.room_type;
    }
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
    const pickerButton = activeCell.querySelector("[data-room-picker-open]");
    if (display) {
      display.textContent = room.number;
      display.dataset.roomId = String(room.id);
      display.hidden = false;
      display.setAttribute("role", "button");
      display.setAttribute("tabindex", "0");
      display.setAttribute("aria-label", `Oda ${room.number}; değiştirmek için seçin`);
    }
    if (pickerButton) pickerButton.hidden = true;
    // Notify the Customers tab so its room-number column immediately mirrors
    // the room selected for this position in the Rooms tab.
    const position = activeCell.closest("[data-position]")?.dataset.position;
    reservationForm.dispatchEvent(new CustomEvent("room-assignment-updated", {
      detail: {position, roomId: room.id, roomNumber: room.number},
    }));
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
          row.focus({ preventScroll: true });
        });
        row.addEventListener("dblclick", () => selectRoom(room));
        row.addEventListener("keydown", (event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            const rows = [...results.querySelectorAll("tr[data-room-id]")];
            const currentIndex = rows.indexOf(row);
            const nextIndex = Math.max(0, Math.min(rows.length - 1,
              currentIndex + (event.key === "ArrowDown" ? 1 : -1)));
            const nextRow = rows[nextIndex];
            if (nextRow) {
              results.querySelector(".is-selected")?.classList.remove("is-selected");
              nextRow.classList.add("is-selected");
              selectedRoom = payload.rooms.find((item) => String(item.id) === nextRow.dataset.roomId) || null;
              nextRow.focus({ preventScroll: true });
              nextRow.scrollIntoView({ block: "nearest" });
            }
          } else if (event.key === "Enter") {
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

  // Keep the Customers tab's room column synchronized with the room
  // assigned to the same room-plan position in the Rooms tab.
  reservationForm.addEventListener("room-assignment-updated", (event) => {
    const position = String(event.detail?.position || "");
    if (!position) return;
    for (const row of reservationForm.querySelectorAll("[data-customer-room-position]")) {
      if (row.dataset.customerRoomPosition !== position) continue;
      const cell = row.querySelector("[data-customer-room-picker-cell]");
      if (cell) {
        cell.textContent = event.detail.roomNumber || "";
        cell.dataset.roomId = String(event.detail.roomId || "");
      }
    }
  });

  reservationForm.addEventListener("reservation-tab-activated", (event) => {
    if (event.detail?.name === "rooms") updateAssignmentValues();
  });

  // Render existing assignments as clickable room numbers instead of ellipses.
  for (const cell of roomRows.querySelectorAll("[data-room-picker-cell]")) {
    const field = cell.querySelector("[data-room-picker-value]")
      || cell.querySelector('[name="assigned_room_id"]')
      || (cell.closest("[data-primary-room]") ? roomField : null);
    const selected = field?.selectedOptions?.[0];
    const display = cell.querySelector("[data-room-number-display]");
    const button = cell.querySelector("[data-room-picker-open]");
    if (selected && selected.value) {
      if (display) {
        display.textContent = selected.textContent.trim();
        display.dataset.roomId = selected.value;
        display.hidden = false;
        display.setAttribute("role", "button");
        display.setAttribute("tabindex", "0");
        display.setAttribute("aria-label", `Oda ${selected.textContent.trim()}; değiştirmek için seçin`);
      }
      if (button) button.hidden = true;
    }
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
    const display = cell.querySelector("[data-room-number-display]");
    // The assigned room number replaces the ellipsis visually, but remains
    // an interactive room-picker trigger so the assignment can be changed.
    if ((event.target === button || event.target === display) && button && !button.disabled) {
      openRoomSearch(cell);
    }
  });
  // Customer rows inherit their room from the room-plan position.
  // Deliberately do not bind a room picker in the Customers tab.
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
  roomRows.addEventListener("keydown", (event) => {
    const display = event.target.closest("[data-room-number-display]");
    if (!display || !["Enter", " "].includes(event.key)) return;
    const cell = display.closest("[data-room-picker-cell]");
    const button = cell?.querySelector("[data-room-picker-open]");
    if (!button || button.disabled) return;
    event.preventDefault();
    openRoomSearch(cell);
  });

  for (const name of ["room_type", "check_in", "check_out", "board", "guest_count", "price", "currency", "credit_type", "payment_type"]) {
    reservationForm.elements[name]?.addEventListener("change", updateAssignmentValues);
  }
  updateAssignmentValues();

}
})();
