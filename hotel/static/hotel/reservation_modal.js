const reservationForm = document.querySelector("[data-reservation-form]");
reservationForm?.addEventListener("submit", () => {
  window.parent.postMessage("reservation-submitting", window.location.origin);
});
if (reservationForm) {
  const checkIn = reservationForm.elements.check_in;
  const checkOut = reservationForm.elements.check_out;
  const stayDays = reservationForm.querySelector("[data-stay-days]");
  const updateStayDays = () => {
    const start = Date.parse(`${checkIn.value}T00:00:00Z`);
    const end = Date.parse(`${checkOut.value}T00:00:00Z`);
    const days = (end - start) / 86400000;
    stayDays.textContent = Number.isFinite(days) && days > 0 ? days : "—";
  };
  checkIn.addEventListener("change", updateStayDays);
  checkOut.addEventListener("change", updateStayDays);
  updateStayDays();
  reservationForm.querySelector("[data-window-minimize]")?.addEventListener("click", () => {
    if (window.parent !== window) {
      window.parent.postMessage("reservation-minimize", window.location.origin);
    } else {
      reservationForm.hidden = true;
      document.querySelector("[data-window-restore]").hidden = false;
      document.querySelector("[data-window-restore]").focus();
    }
  });
  reservationForm.querySelector("[data-window-maximize]")?.addEventListener("click", () => {
    if (window.parent !== window) {
      window.parent.postMessage("reservation-maximize", window.location.origin);
    } else {
      reservationForm.classList.toggle("is-maximized");
    }
  });
  document.querySelector("[data-window-restore]")?.addEventListener("click", (event) => {
    event.currentTarget.hidden = true;
    reservationForm.hidden = false;
    reservationForm.querySelector("[data-window-minimize]").focus();
  });
}
document.querySelectorAll("[data-reservation-close]").forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    window.parent.postMessage("walk-in-close", window.location.origin);
  });
});
