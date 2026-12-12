(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form], [data-walk-in-form]");
  if (!form) return;

  const style = document.createElement("style");
  style.textContent = `
    .reservation-select-wrap { position:relative; width:100%; min-width:0; }
    .reservation-select-search { box-sizing:border-box; width:100%; min-width:0; }
    .reservation-select-native {
      position:absolute !important; width:1px !important; height:1px !important;
      padding:0 !important; margin:-1px !important; overflow:hidden !important;
      clip:rect(0,0,0,0) !important; clip-path:inset(50%) !important;
      white-space:nowrap !important; border:0 !important;
    }
    .reservation-select-menu {
      position:absolute; z-index:10050; top:100%; left:0; right:0;
      max-height: min(220px, 35vh); overflow-y:auto; overscroll-behavior:contain;
      border:1px solid #7890ad; background:#fff; color:#111;
      box-shadow:0 3px 8px #0002; display:none;
    }
    .reservation-select-wrap.is-open .reservation-select-menu { display:block; }
    .reservation-select-option {
      display:block; box-sizing:border-box; width:100%; min-height:34px;
      padding:7px 9px; border:0; border-bottom:1px solid #e3e8ef;
      background:#fff; color:#111; text-align:left; font:inherit;
    }
    .reservation-select-option[aria-selected="true"],
    .reservation-select-option.is-active { background:#e5efff; }
    .reservation-select-empty { padding:8px; color:#687386; }
  `;
  document.head.appendChild(style);

  function focusNext(current) {
    // Build the sequence from actual editable controls, not buttons/links.
    // This keeps Enter-as-Tab aligned with the visible reservation form.
    const candidates = Array.from(form.querySelectorAll(
      'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), select:not(.reservation-select-native), textarea'
    )).filter((node) => !node.disabled && !node.readOnly &&
      !node.closest("[hidden], [inert], [aria-hidden=" + '"true"' + "]") &&
      node.getAttribute("aria-hidden") !== "true" &&
      node.getClientRects().length > 0);
    const index = candidates.indexOf(current);
    const next = candidates[index + 1];
    if (!next) return;
    next.focus();
    if (next instanceof HTMLInputElement && next.type === "text") {
      requestAnimationFrame(() => next.select());
    }
  }

  // Enter acts as Tab for every editable field. Native Tab remains untouched.
  form.querySelectorAll("select:not(.reservation-select-native)").forEach((field) => {
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "NumpadEnter") return;
      event.preventDefault();
      event.stopPropagation();
      focusNext(field);
    });
  });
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
    'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])'
  ).forEach((field) => {
    if (field.disabled || field.readOnly || field.dataset.reservationSelectSearch) return;
    field.setAttribute("enterkeyhint", "next");
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "NumpadEnter") return;
      event.preventDefault();
      event.stopPropagation();
      focusNext(field);
    });
  });

  function enhance(select) {
    if (!(select instanceof HTMLSelectElement) || select.dataset.reservationSelectEnhanced === "1") return;
    if (select.multiple || select.disabled || select.closest("[data-native-select]")) return;
    select.dataset.reservationSelectEnhanced = "1";

    const wrap = document.createElement("div");
    wrap.className = "reservation-select-wrap";
    const input = document.createElement("input");
    input.type = "text";
    input.className = "reservation-select-search";
    input.autocomplete = "off";
    input.autocapitalize = "off";
    input.spellcheck = false;
    input.enterKeyHint = "next";
    input.setAttribute("enterkeyhint", "next");
    input.dataset.reservationSelectSearch = "1";
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-label",
      select.getAttribute("aria-label") ||
      (select.labels && select.labels.length ? select.labels[0].textContent.trim() : "") ||
      select.name || "Seçenek"
    );
    input.placeholder = "Seçiniz / yazınız";

    const menu = document.createElement("div");
    menu.className = "reservation-select-menu";
    menu.setAttribute("role", "listbox");
    const selectedOption = () => select.options[select.selectedIndex] || null;
    let activeIndex = -1;
    let filtered = [];

    const label = (option) => (option.textContent || "").trim();
    const options = () => Array.from(select.options).filter((o) => !o.disabled);
    function syncValue() {
      const selected = selectedOption();
      input.value = selected && selected.value !== "" ? label(selected) : "";
    }
    function closeMenu() {
      wrap.classList.remove("is-open");
      input.setAttribute("aria-expanded", "false");
      activeIndex = -1;
    }
    function choose(option, advance) {
      if (!option) return;
      select.value = option.value;
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
      input.value = option.value === "" ? "" : label(option);
      closeMenu();
      if (advance) requestAnimationFrame(() => focusNext(input));
      else input.focus({ preventScroll: true });
    }
    function render(showAll = false) {
      const query = showAll ? "" : input.value.trim().toLocaleLowerCase("tr-TR");
      const matches = options().filter((o) => !query || label(o).toLocaleLowerCase("tr-TR").includes(query));
      // Keep mobile rendering light even when the agency list contains thousands of entries.
      filtered = matches.slice(0, 40);
      menu.replaceChildren();
      activeIndex = filtered.length ? 0 : -1;
      if (!filtered.length) {
        const empty = document.createElement("div");
        empty.className = "reservation-select-empty";
        empty.textContent = "Eşleşen seçenek yok";
        menu.appendChild(empty);
      } else {
        filtered.forEach((option, index) => {
          const item = document.createElement("button");
          item.type = "button";
          item.className = "reservation-select-option";
          item.setAttribute("role", "option");
          item.setAttribute("aria-selected", String(option.value === select.value));
          item.textContent = label(option) || "—";
          if (index === activeIndex) item.classList.add("is-active");
          // Prevent pointer focus transfer: Android keyboard must remain open.
          item.addEventListener("pointerdown", (event) => event.preventDefault());
          item.addEventListener("click", () => choose(option, false));
          menu.appendChild(item);
        });
        if (matches.length > filtered.length) {
          const more = document.createElement("div");
          more.className = "reservation-select-empty";
          more.textContent = `İlk 40 seçenek gösteriliyor. ${matches.length} sonuç var; aramayı daraltın.`;
          menu.appendChild(more);
        }
      }
      wrap.classList.add("is-open");
      input.setAttribute("aria-expanded", "true");
    }
    function moveActive(delta) {
      if (!filtered.length) return;
      activeIndex = Math.max(0, Math.min(filtered.length - 1, activeIndex + delta));
      Array.from(menu.querySelectorAll(".reservation-select-option")).forEach((item, i) => {
        item.classList.toggle("is-active", i === activeIndex);
        if (i === activeIndex) item.scrollIntoView({ block: "nearest" });
      });
    }

    select.classList.add("reservation-select-native");
    select.tabIndex = -1;
    select.insertAdjacentElement("afterend", wrap);
    wrap.append(input, menu);
    syncValue();
    input.addEventListener("focus", () => { input.select(); render(true); });
    input.addEventListener("input", () => render());
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (!wrap.classList.contains("is-open")) render();
        else moveActive(1);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        moveActive(-1);
      } else if (event.key === "Enter" || event.key === "NumpadEnter") {
        event.preventDefault();
        event.stopPropagation();
        const query = input.value.trim().toLocaleLowerCase("tr-TR");
        const exact = filtered.find((o) => label(o).toLocaleLowerCase("tr-TR") === query);
        const choice = exact || (activeIndex >= 0 ? filtered[activeIndex] : null);
        if (choice) choose(choice, true);
        else if (!query && !select.required) {
          const blank = options().find((o) => o.value === "");
          if (blank) choose(blank, true);
          else focusNext(input);
        }
      } else if (event.key === "Escape") {
        event.preventDefault();
        syncValue();
        closeMenu();
      }
    });
    select.addEventListener("change", () => {
      if (document.activeElement !== input) syncValue();
    });
    input.addEventListener("blur", () => {
      // Delay closing so a touch selection can complete without blurring input.
      window.setTimeout(() => {
        if (!wrap.contains(document.activeElement)) {
          closeMenu();
          const match = options().find((o) =>
            label(o).toLocaleLowerCase("tr-TR") === input.value.trim().toLocaleLowerCase("tr-TR")
          );
          if (match) choose(match, false);
          else syncValue();
        }
      }, 120);
    });
  }

  // Only reservation header fields use the persistent-keyboard selector.
  // Room-plan grids and lower-tab operational selects remain native controls.
  form.querySelectorAll(".reservation-columns select").forEach(enhance);
})();
