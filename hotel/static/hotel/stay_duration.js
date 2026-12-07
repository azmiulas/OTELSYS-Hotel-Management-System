const stayForm = document.querySelector("[data-reservation-form], [data-walk-in-form]");

if (stayForm) {
  const checkIn = stayForm.elements.check_in;
  const checkOut = stayForm.elements.check_out;
  const stayDays = stayForm.querySelector("[data-stay-days]");
  const millisecondsPerDay = 86400000;

  const updateStayDays = () => {
    const start = Date.parse(`${checkIn.value}T00:00:00Z`);
    const end = Date.parse(`${checkOut.value}T00:00:00Z`);
    const nights = (end - start) / millisecondsPerDay;
    stayDays.value = Number.isInteger(nights) && nights > 0 ? String(nights) : "";
  };

  const updateCheckOut = () => {
    const start = Date.parse(`${checkIn.value}T00:00:00Z`);
    const nights = Number(stayDays.value);
    if (!Number.isFinite(start) || !Number.isInteger(nights) || nights < 1) return;

    const end = start + nights * millisecondsPerDay;
    if (!Number.isFinite(end) || Math.abs(end) > 8640000000000000) return;

    const newCheckOut = new Date(end).toISOString().slice(0, 10);
    if (checkOut.value !== newCheckOut) {
      checkOut.value = newCheckOut;
      checkOut.dispatchEvent(new Event("input", { bubbles: true }));
      checkOut.dispatchEvent(new Event("change", { bubbles: true }));
    }
  };

  checkIn.addEventListener("change", updateCheckOut);
  checkOut.addEventListener("change", updateStayDays);
  stayDays.addEventListener("input", updateCheckOut);
  stayDays.addEventListener("change", updateCheckOut);
  updateStayDays();
}
