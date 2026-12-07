const walkInForm = document.querySelector("[data-walk-in-form]");

if (walkInForm.hasAttribute("data-modal")) {
  walkInForm.addEventListener("submit", () => window.parent.postMessage("reservation-submitting", window.location.origin));
  walkInForm.querySelectorAll("[data-walk-in-close]").forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      window.parent.postMessage("walk-in-close", window.location.origin);
    });
  });
}
