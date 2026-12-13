(() => {
  const editable = 'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="button"]):not([type="submit"]):not([type="reset"]):not([type="file"]), select, textarea';

  function focusFirstEditable() {
    const root = document.querySelector("[data-initial-focus-root]") || document.querySelector("main") || document.body;
    const fields = [...root.querySelectorAll(editable)].filter(field =>
      !field.matches(":disabled") && !field.readOnly && field.tabIndex >= 0 &&
      !field.closest("[inert], [hidden]") && field.getClientRects().length > 0 &&
      getComputedStyle(field).visibility !== "hidden"
    );
    const first = fields.find(field => field.hasAttribute("data-initial-focus")) || fields[0];
    if (first) {
      first.focus({preventScroll: true});
      if (first.name === "guest_last_name" && first.value.trim().toUpperCase() === "WALKIN" && typeof first.select === "function") {
        first.select();
      }
    }
  }

  window.focusFirstEditable = focusFirstEditable;
  document.addEventListener("DOMContentLoaded", () => {
    // Customer/guest cards are primarily lookup and review screens; do not
    // summon the mobile keyboard just because the popup opened.
    if (document.body.classList.contains("customer-popup") ||
        document.body.classList.contains("folio-modal-view")) return;
    if (document.activeElement === document.body || document.activeElement?.hasAttribute("autofocus")) {
      focusFirstEditable();
    }
  });
})();
