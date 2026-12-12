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
    input.setAttribute("enterkeyhint", "done");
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
      for (const option of select.options) {
        if (option.disabled || option.value === "") continue;
        const item = document.createElement("option");
        item.value = optionLabel(option);
        list.appendChild(item);
      }
      const selected = select.selectedOptions[0];
      input.value = selected ? optionLabel(selected) : "";
      input.disabled = select.disabled;
      input.required = select.required;
    };

    const chooseTypedValue = () => {
      const typed = input.value.trim();
      const match = Array.from(select.options).find((option) =>
        !option.disabled && option.value !== "" && optionLabel(option).toLocaleLowerCase() === typed.toLocaleLowerCase()
      );
      if (match) {
        select.value = match.value;
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
      } else {
        const blank = Array.from(select.options).find((option) => option.value === "");
        if (!typed && blank) select.value = "";
        else {
          const selected = select.selectedOptions[0];
          input.value = selected ? optionLabel(selected) : "";
        }
      }
    };

    select.addEventListener("change", syncOptions);
    input.addEventListener("focus", () => {
      requestAnimationFrame(() => {
        if (document.activeElement === input) input.select();
      });
    });
    input.addEventListener("change", chooseTypedValue);
    input.addEventListener("blur", chooseTypedValue);
    input.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        const selected = select.selectedOptions[0];
        input.value = selected ? optionLabel(selected) : "";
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
      if (input?.matches("[data-searchable-select-input]")) {
        const typed = input.value.trim();
        const match = Array.from(select.options).find((option) =>
          !option.disabled && option.value !== "" && optionLabel(option).toLocaleLowerCase() === typed.toLocaleLowerCase()
        );
        if (match) select.value = match.value;
      }
    });
  });
})();
