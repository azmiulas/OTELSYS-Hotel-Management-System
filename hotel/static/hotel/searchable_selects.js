(() => {
  "use strict";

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

  // Native selects stay visible and keep their complete option lists.
  // Enter confirms the highlighted option first, then advances just like Tab.
  // Typing letters while a select is focused continues to use native
  // type-to-select (important for the Agency field and long agency lists).
  form.querySelectorAll("select").forEach((field) => {
    if (field.disabled || field.multiple || field.tabIndex < 0) return;
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "NumpadEnter") return;
      event.preventDefault();
      event.stopPropagation();
      requestAnimationFrame(() => focusNext(field));
    });
  });
})();
