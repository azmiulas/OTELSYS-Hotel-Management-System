(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form], [data-walk-in-form]");
  if (!form) return;

  function focusNext(current) {
    // Only move through real, visible form fields. Never include toolbar
    // buttons, links, hidden tab panels or checkbox controls in the sequence.
    const candidates = Array.from(form.querySelectorAll(
      'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="button"]):not([type="submit"]):not([type="reset"]):not([type="file"]), textarea, select'
    )).filter((node) => !node.disabled && !node.readOnly && node.tabIndex >= 0 &&
      !node.closest("[hidden], [inert]") &&
      node.getAttribute("aria-hidden") !== "true" &&
      getComputedStyle(node).visibility !== "hidden" &&
      node.getClientRects().length > 0);
    const index = candidates.indexOf(current);
    const next = candidates[index + 1];
    if (!next) return;
    next.focus({ preventScroll: false });
    if (next instanceof HTMLInputElement && next.type === "text") {
      requestAnimationFrame(() => next.select());
    }
  }

  // Text fields and notes: Enter behaves like Tab; Shift+Enter keeps newline.
  form.querySelectorAll("textarea").forEach((field) => {
    if (field.disabled || field.readOnly) return;
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || event.shiftKey) return;
      event.preventDefault();
      event.stopPropagation();
      focusNext(field);
    });
  });

  form.querySelectorAll(
    'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="date"]):not([type="time"])'
  ).forEach((field) => {
    if (field.disabled || field.readOnly) return;
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "NumpadEnter") return;
      event.preventDefault();
      event.stopPropagation();
      focusNext(field);
    });
  });

  // Native Android select: do not replace its picker or intercept its choice.
  // The change event is a direct user gesture; move focus synchronously so
  // Android can reopen the soft keyboard on the next text field.
  form.querySelectorAll("select").forEach((field) => {
    if (field.disabled || field.multiple || field.tabIndex < 0) return;
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("change", () => {
      focusNext(field);
    });
    // If the select itself receives the IME Next/Enter action (for example
    // when it has no value), advance without requiring a value change.
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "NumpadEnter") return;
      if (event.isComposing) return;
      event.preventDefault();
      event.stopPropagation();
      focusNext(field);
    });
  });
})();
