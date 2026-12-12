(() => {
  "use strict";

  // Keep native HTML select controls visible and tappable on mobile.
  // The previous datalist replacement hid the real select and many mobile
  // browsers do not open datalist suggestions when the field is tapped.
  const form = document.querySelector("[data-reservation-form], [data-walk-in-form]");
  if (!form) return;

  function focusNext(current) {
    const candidates = Array.from(form.querySelectorAll(
      'input:not([type="hidden"]), textarea, select, button, a[href], [tabindex]'
    ));
    const currentIndex = candidates.indexOf(current);
    for (let i = currentIndex + 1; i < candidates.length; i += 1) {
      const node = candidates[i];
      if (node.disabled || node.tabIndex < 0 || node.closest("[hidden], [inert]")) continue;
      if (node instanceof HTMLInputElement && ["checkbox", "radio"].includes(node.type)) continue;
      if (node.getAttribute("aria-hidden") === "true") continue;
      const rect = node.getBoundingClientRect();
      if (!rect.width && !rect.height) continue;
      node.focus();
      if (node instanceof HTMLInputElement && node.type === "text") {
        requestAnimationFrame(() => node.select());
      }
      return;
    }
  }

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

  // Do not hide, replace, or rewrite native selects: tapping one must open
  // the browser's normal option picker with every server-rendered choice.
})();
