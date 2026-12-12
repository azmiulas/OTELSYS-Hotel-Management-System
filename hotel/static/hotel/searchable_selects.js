(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form], [data-walk-in-form]");
  if (!form) return;

  let nextId = 0;
  const style = document.createElement("style");
  style.textContent = `
    .reservation-searchable-select { width:100%; min-width:0; box-sizing:border-box; }
    .reservation-searchable-select-native {
      position:absolute !important; width:1px !important; height:1px !important;
      padding:0 !important; margin:-1px !important; overflow:hidden !important;
      clip:rect(0,0,0,0) !important; white-space:nowrap !important;
      clip-path:inset(50%) !important; border:0 !important;
    }
  `;
  document.head.appendChild(style);

  const optionLabel = (option) => (option.textContent || "").trim();
  const enabledOptions = (select) => Array.from(select.options).filter(
    (option) => !option.disabled && option.value !== ""
  );

  function focusNext(current) {
    const candidates = Array.from(form.querySelectorAll(
      'input:not([type="hidden"]), textarea, select, button, a[href], [tabindex]'
    ));
    const currentIndex = candidates.indexOf(current);
    for (let i = currentIndex + 1; i < candidates.length; i += 1) {
      const node = candidates[i];
      if (node.disabled || node.tabIndex < 0 || node.closest("[hidden], [inert]")) continue;
      // Checkboxes are intentionally mouse/touch-only in the keyboard flow.
      // Staff can tap them manually without losing the text-entry sequence.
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

  // Reservation description is a textarea, but on mobile its keyboard
  // must expose Next and advance into the lower reservation tabs instead
  // of inserting a newline and trapping the user in the field.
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

  // Make Android/iOS keyboard Next behave like Tab for ordinary entry
  // fields too. Skip tick boxes so the keyboard stays available throughout.
  form.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="date"]):not([type="time"]):not([data-searchable-select-input])').forEach((field) => {
    if (field.disabled || field.readOnly) return;
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "NumpadEnter") return;
      event.preventDefault();
      event.stopPropagation();
      focusNext(field);
    });
  });

  function enhance(select) {
    if (!(select instanceof HTMLSelectElement) || select.dataset.searchableEnhanced === "1") return;
    if (select.multiple || select.size > 1 || select.closest("[data-native-select]")) return;

    select.dataset.searchableEnhanced = "1";
    const input = document.createElement("input");
    const list = document.createElement("datalist");
    const id = "reservation-select-options-" + (++nextId);
    list.id = id;
    input.type = "text";
    input.className = "reservation-searchable-select";
    input.setAttribute("list", id);
    input.setAttribute("autocomplete", "off");
    input.setAttribute("autocapitalize", "off");
    input.setAttribute("spellcheck", "false");
    input.setAttribute("enterkeyhint", "next");
    input.enterKeyHint = "next";
    input.dataset.searchableSelectInput = "1";

    const label = select.getAttribute("aria-label") ||
      (select.labels && select.labels.length ? select.labels[0].textContent.trim() : "") ||
      select.name || "Seçenek";
    input.setAttribute("aria-label", label);
    input.disabled = select.disabled;
    input.required = select.required;
    input.tabIndex = select.tabIndex;
    input.placeholder = select.selectedIndex >= 0 ? "" : "Seçiniz";

    const syncOptions = () => {
      list.replaceChildren();
      for (const option of enabledOptions(select)) {
        const item = document.createElement("option");
        item.value = optionLabel(option);
        list.appendChild(item);
      }
      const selected = select.selectedOptions[0];
      if (document.activeElement !== input) input.value = selected ? optionLabel(selected) : "";
      input.disabled = select.disabled;
      input.required = select.required;
    };

    const commitOption = (match) => {
      if (!match) return null;
      select.value = match.value;
      input.value = optionLabel(match);
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
      return match;
    };

    // A mobile datalist suggestion writes its label into the input and fires
    // an input event. Commit that exact option immediately so tapping a
    // suggestion updates the real select field, not just the visible text.
    const chooseExact = () => {
      const typed = input.value.trim().toLocaleLowerCase();
      if (!typed) return null;
      const match = enabledOptions(select).find((option) =>
        optionLabel(option).toLocaleLowerCase() === typed
      );
      return commitOption(match);
    };

    // Enter can still accept a partially typed prefix and move to the next field.
    const choosePrefix = () => {
      const typed = input.value.trim().toLocaleLowerCase();
      if (!typed) return null;
      const match = enabledOptions(select).find((option) =>
        optionLabel(option).toLocaleLowerCase().startsWith(typed)
      );
      return commitOption(match);
    };

    const restoreSelected = () => {
      const selected = select.selectedOptions[0];
      input.value = selected ? optionLabel(selected) : "";
    };

    select.addEventListener("change", syncOptions);
    input.addEventListener("focus", () => {
      requestAnimationFrame(() => {
        if (document.activeElement === input) input.select();
      });
    });
    input.addEventListener("input", () => {
      chooseExact();
    });
    input.addEventListener("change", () => {
      if (!chooseExact()) restoreSelected();
    });
    input.addEventListener("blur", () => {
      if (!chooseExact()) restoreSelected();
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        event.stopPropagation();
        if (!choosePrefix() && !input.value.trim()) {
          const emptyOption = Array.from(select.options).find((option) => option.value === "" && !option.disabled);
          if (!input.required && emptyOption) {
            select.value = "";
            input.value = "";
            select.dispatchEvent(new Event("input", { bubbles: true }));
            select.dispatchEvent(new Event("change", { bubbles: true }));
          } else {
            restoreSelected();
          }
        }
        focusNext(input);
      } else if (event.key === "Escape") {
        event.preventDefault();
        restoreSelected();
        input.blur();
      }
    });

    select.classList.add("reservation-searchable-select-native");
    select.tabIndex = -1;
    select.required = false;
    select.insertAdjacentElement("afterend", input);
    input.insertAdjacentElement("afterend", list);
    syncOptions();

    new MutationObserver(syncOptions).observe(select, { childList: true, subtree: true, attributes: true });
  }

  const scan = (root) => {
    if (root.matches?.("select")) enhance(root);
    root.querySelectorAll?.("select").forEach(enhance);
  };

  scan(form);
  new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        if (node.nodeType === 1) scan(node);
      }
    }
  }).observe(form, { childList: true, subtree: true });

  form.addEventListener("submit", () => {
    form.querySelectorAll("select[data-searchable-enhanced='1']").forEach((select) => {
      const input = select.nextElementSibling;
      if (input?.matches("[data-searchable-select-input]")) chooseOnSubmit(select, input);
    });
  });

  function chooseOnSubmit(select, input) {
    const typed = input.value.trim().toLocaleLowerCase();
    if (!typed) return;
    const match = enabledOptions(select).find((option) =>
      optionLabel(option).toLocaleLowerCase().startsWith(typed)
    );
    if (match) select.value = match.value;
  }
})();
