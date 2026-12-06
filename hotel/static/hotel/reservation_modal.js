document.querySelector("[data-reservation-form]")?.addEventListener("submit", () => {
  window.parent.postMessage("reservation-submitting", window.location.origin);
});
document.querySelectorAll("[data-reservation-close]").forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    window.parent.postMessage("walk-in-close", window.location.origin);
  });
});
