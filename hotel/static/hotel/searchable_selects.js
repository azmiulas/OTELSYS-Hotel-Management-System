(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form], [data-walk-in-form]");
  if (!form) return;

  // Keep the IME attached to a text input at all times. The browser's own
  // datalist supplies suggestions; there is no custom popup and no native
  // <select> picker to dismiss the Android keyboard.
  const style = document.createElement("style");
  style.textContent = `
    .reservation-ime-select { box-sizing:border-box; width:100%; min-width:0; }
    select.reservation-ime-source {
      position:absolute !important; width:1px !important; height:1px !important;
      padding:0 !important; margin:-1px !important; overflow:hidden !important;
      clip:rect(0,0,0,0) !important; clip-path:inset(50%) !important;
      white-space:nowrap !important; border:0 !important;
    }
  `;
  document.head.appendChild(style);

  function visibleFields() {
    return Array.from(form.querySelectorAll(
      'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="button"]):not([type="submit"]):not([type="reset"]):not([type="file"]), textarea, select'
    )).filter((node) => !node.disabled && !node.readOnly && node.tabIndex >= 0 &&
      !node.closest("[hidden], [inert]") &&
      node.getAttribute("aria-hidden") !== "true" &&
      getComputedStyle(node).visibility !== "hidden" &&
      node.getClientRects().length > 0);
  }

  function focusNext(current) {
    const fields = visibleFields();
    const index = fields.indexOf(current);
    const next = fields[index + 1];
    if (!next) return;
    next.focus();
    if (next instanceof HTMLInputElement && next.type === "text") {
      requestAnimationFrame(() => next.select());
    }
  }

  function bindNext(field) {
    if (field.disabled || field.readOnly) return;
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "NumpadEnter") return;
      if (event.isComposing) return;
      event.preventDefault();
      event.stopPropagation();
      focusNext(field);
    });
  }

  form.querySelectorAll("textarea").forEach((field) => {
    if (field.disabled || field.readOnly) return;
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
      event.preventDefault();
      event.stopPropagation();
      focusNext(field);
    });
  });

  form.querySelectorAll(
    'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="date"]):not([type="time"])'
  ).forEach((field) => {
    if (field.dataset.reservationDatalistInput === "1") return;
    bindNext(field);
  });

  let listIndex = 0;
  function enhance(select) {
    if (!(select instanceof HTMLSelectElement) || select.multiple ||
        select.disabled || select.dataset.imeEnhanced === "1") return;
    select.dataset.imeEnhanced = "1";

    const listId = "reservation-ime-options-" + (++listIndex);
    const list = document.createElement("datalist");
    list.id = listId;
    const input = document.createElement("input");
    input.type = "text";
    input.className = (select.className || "") + " reservation-ime-select";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.setAttribute("list", listId);
    input.setAttribute("enterkeyhint", "next");
    input.dataset.reservationDatalistInput = "1";
    input.setAttribute("aria-label",
      select.getAttribute("aria-label") ||
      (select.labels && select.labels.length ? select.labels[0].textContent.trim() : "") ||
      select.name || "Seçenek"
    );
    input.placeholder = "Seçiniz veya yazınız";
    if (select.required) input.required = true;
    if (select.id) input.id = select.id + "-ime";
    const options = Array.from(select.options).filter((option) => !option.disabled);
    options.forEach((option) => {
      const item = document.createElement("option");
      item.value = (option.textContent || "").trim();
      item.dataset.optionValue = option.value;
      list.appendChild(item);
    });

    const selected = () => select.options[select.selectedIndex] || null;
    const syncFromSelect = () => {
      const option = selected();
      input.value = option && option.value !== "" ? (option.textContent || "").trim() : "";
    };
    const commitInput = () => {
      const value = input.value.trim().toLocaleLowerCase("tr-TR");
      const match = options.find((option) =>
        (option.textContent || "").trim().toLocaleLowerCase("tr-TR") === value
      );
      if (!match) return false;
      if (select.value !== match.value) {
        select.value = match.value;
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
      return true;
    };

    // Preserve label activation for the visible text input.
    if (select.id && select.labels) {
      Array.from(select.labels).forEach((label) => label.htmlFor = input.id);
    }
    select.classList.add("reservation-ime-source");
    select.tabIndex = -1;
    select.insertAdjacentElement("afterend", input);
    input.insertAdjacentElement("afterend", list);
    syncFromSelect();

    input.addEventListener("focus", () => requestAnimationFrame(() => input.select()));
    input.addEventListener("input", commitInput);
    input.addEventListener("change", commitInput);
    input.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "NumpadEnter") return;
      if (event.isComposing) return;
      event.preventDefault();
      event.stopPropagation();
      commitInput();
      focusNext(input);
    });
    select.addEventListener("change", () => {
      if (document.activeElement !== input) syncFromSelect();
    });
  }

  // Reservation header dropdowns only. Lower-tab selects stay unchanged.
  form.querySelectorAll(".reservation-columns select").forEach(enhance);
})();