(() => {
const roomPicker = document.querySelector("[data-room-search-dialog]");
const reservationForm = document.querySelector("[data-reservation-form]");

if (roomPicker && reservationForm) {
  const roomField = reservationForm.elements.room;
  const roomCell = reservationForm.querySelector("[data-room-picker-cell]");
  const roomNumberDisplay = roomCell.querySelector("[data-room-number-display]");
  const openButton = roomCell.querySelector("[data-room-picker-open]");
  const checkIn = reservationForm.elements.check_in;
  const checkOut = reservationForm.elements.check_out;
  const roomType = reservationForm.elements.room_type;
  const results = roomPicker.querySelector("[data-room-search-results]");
  const status = roomPicker.querySelector("[data-room-search-status]");
  let selectedRoom = null;
  let showAllRooms = false;

  const openRoomSearch = () => {
    selectedRoom = null;
    showAllRooms = false;
    roomPicker.showModal();
    loadRooms();
  };

  const selectRoom = (room) => {
    roomField.value = room.id;
    roomCell.dataset.roomNumber = room.number;
    roomNumberDisplay.textContent = room.number;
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
    if (!checkIn.value || !checkOut.value) {
      status.textContent = roomPicker.dataset.errorMessage;
      return;
    }

    const url = new URL(roomPicker.dataset.searchUrl, window.location.href);
    url.searchParams.set("check_in", checkIn.value);
    url.searchParams.set("check_out", checkOut.value);
    if (roomPicker.dataset.reservationId) {
      url.searchParams.set("reservation", roomPicker.dataset.reservationId);
    }
    if (showAllRooms) {
      url.searchParams.set("all", "1");
    } else {
      url.searchParams.set("room_type", roomType.value);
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

  roomCell.addEventListener("click", (event) => {
    if (event.target !== openButton && openButton.hidden && !openButton.disabled) {
      openButton.hidden = false;
    }
  });
  roomCell.addEventListener("dblclick", (event) => {
    if (event.target !== openButton && openButton.hidden && !openButton.disabled) {
      openButton.hidden = false;
    }
  });
  openButton.addEventListener("dblclick", openRoomSearch);
  openButton.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      openRoomSearch();
    }
  });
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
}
})();
