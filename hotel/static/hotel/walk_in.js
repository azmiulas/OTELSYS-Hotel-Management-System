const walkInForm = document.querySelector("[data-walk-in-form]");
const checkIn = walkInForm.elements.check_in;
const checkOut = walkInForm.elements.check_out;
const stayDays = walkInForm.querySelector("[data-stay-days]");

function updateStayDays() {
  const start = Date.parse(`${checkIn.value}T00:00:00Z`);
  const end = Date.parse(`${checkOut.value}T00:00:00Z`);
  const days = (end - start) / 86400000;
  stayDays.textContent = Number.isFinite(days) && days > 0 ? days : "—";
}

checkIn.addEventListener("change", updateStayDays);
checkOut.addEventListener("change", updateStayDays);
updateStayDays();

if (walkInForm.hasAttribute("data-modal")) {
  walkInForm.addEventListener("submit", () => window.parent.postMessage("reservation-submitting", window.location.origin));
  walkInForm.querySelectorAll("[data-walk-in-close]").forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      window.parent.postMessage("walk-in-close", window.location.origin);
    });
  });
}
