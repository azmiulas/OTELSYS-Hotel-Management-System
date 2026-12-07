const roomPicker = document.querySelector("[data-room-search-dialog]");
const reservationForm = document.querySelector("[data-reservation-form]");

if (roomPicker && reservationForm) {
  const display = reservationForm.querySelector("[data-room-display]");
  const roomField = reservationForm.elements.room;
  const openButton = reservationForm.querySelector("[data-room-picker-open]");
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
    display.value = room.number;
    roomPicker.close();
  };

  const loadRooms = async () => {
    results.replaceChildren();
    status.textContent = "";
    if (!checkIn.value || !checkOut.value) {
      status.textContent = roomPicker.dataset.errorMessage;
      return;
    }

    const url = new URL(roomPicker.dataset.searchUrl, window.location.href);
    url.searchParams.set("check_in", checkIn.value);
    url.searchParams.set("check_out", checkOut.value);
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
        for (const value of [room.number, room.room_type, room.floor, room.status]) {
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

  display.addEventListener("click", () => {
    openButton.hidden = false;
  });
  display.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openButton.hidden = false;
      openButton.focus();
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
}
