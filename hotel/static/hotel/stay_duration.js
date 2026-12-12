const stayForm = document.querySelector("[data-reservation-form], [data-walk-in-form]");

if (stayForm) {
  const checkIn = stayForm.elements.check_in;
  const checkOut = stayForm.elements.check_out;
  const stayDays = stayForm.querySelector("[data-stay-days]");

  // Parse calendar dates as UTC day numbers to avoid local timezone/DST drift.
  const dayNumber = (value) => {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    if (!match) return null;
    const year = Number(match[1]);
    const month = Number(match[2]) - 1;
    const day = Number(match[3]);
    const timestamp = Date.UTC(year, month, day);
    const parsed = new Date(timestamp);
    if (
      parsed.getUTCFullYear() !== year ||
      parsed.getUTCMonth() !== month ||
      parsed.getUTCDate() !== day
    ) return null;
    return Math.floor(timestamp / 86400000);
  };

  const dateValue = (day) => {
    const date = new Date(day * 86400000);
    return [
      date.getUTCFullYear(),
      String(date.getUTCMonth() + 1).padStart(2, "0"),
      String(date.getUTCDate()).padStart(2, "0"),
    ].join("-");
  };

  const updateRoomCheckOutDates = () => {
    // The main reservation checkout date is the default for every room row.
    // Staff can still edit an individual room's date afterwards.
    const roomDateFields = stayForm.querySelectorAll(
      '[data-room-stay] [name="check_out"], [data-room-preview] [name="new_room_check_out"]',
    );
    for (const field of roomDateFields) {
      if (field.value === checkOut.value) continue;
      field.value = checkOut.value;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.dispatchEvent(new Event("change", { bubbles: true }));
    }
    for (const button of stayForm.querySelectorAll("[data-room-daily-rate-open], [data-new-room-daily-rate-open]")) {
      button.dataset.checkOut = checkOut.value;
    }
  };

  const updateStayDays = () => {
    const start = dayNumber(checkIn.value);
    const end = dayNumber(checkOut.value);
    if (start === null || end === null || end < start) return;
    stayDays.value = String(end - start);
  };

  const updateCheckOut = () => {
    const start = dayNumber(checkIn.value);
    const rawDays = stayDays.value.trim();
    if (start === null || !/^\d{1,3}$/.test(rawDays)) return;
    const nights = Number(rawDays);
    if (nights < 0 || nights > 365) return;

    const newCheckOut = dateValue(start + nights);
    if (checkOut.value !== newCheckOut) {
      checkOut.value = newCheckOut;
      checkOut.dispatchEvent(new Event("input", { bubbles: true }));
      checkOut.dispatchEvent(new Event("change", { bubbles: true }));
    }
  };

  // Moving from "Kaç Gün" to the automatically recalculated checkout date
  // should focus the date field without opening its calendar. The user can
  // still open the calendar with a tap/click or Enter on the date field.
  const checkoutDisplay = () => checkOut.closest(".otelsys-date-input-wrap")
    ?.querySelector(".otelsys-date-display");

  stayDays.addEventListener("keydown", (event) => {
    if (event.key !== "Tab" && event.key !== "Enter") return;
    const display = checkoutDisplay();
    if (!display) return;
    display.dataset.skipNextCalendarOpen = "1";
    if (event.key === "Enter") {
      event.preventDefault();
      display.focus();
    }
  });

  // Select the whole value on focus so typing replaces the default (e.g. 1)
  // instead of placing the mobile caret before it. Leaving with Tab keeps it unchanged.
  stayDays.addEventListener("focus", () => {
    requestAnimationFrame(() => {
      if (document.activeElement === stayDays) stayDays.select();
    });
  });

  // Changing the stay length recalculates checkout; changing either date
  // recalculates the displayed number of nights. Applies to new, future,
  // reserved and in-house reservation forms using this shared template.
  stayDays.addEventListener("input", updateCheckOut);
  stayDays.addEventListener("change", updateCheckOut);
  checkIn.addEventListener("input", updateCheckOut);
  checkIn.addEventListener("change", updateCheckOut);
  checkOut.addEventListener("input", () => {
    updateStayDays();
    updateRoomCheckOutDates();
  });
  checkOut.addEventListener("change", () => {
    updateStayDays();
    updateRoomCheckOutDates();
  });
  updateStayDays();
}
