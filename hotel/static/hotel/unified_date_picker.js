(() => {
  "use strict";

  const MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
  const WEEKDAYS = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"];
  let activeInput = null;
  let activeDisplay = null;
  let view = "days";
  let shownYear = new Date().getFullYear();
  let shownMonth = new Date().getMonth();
  let yearPageStart = Math.floor(shownYear / 12) * 12;
  let popup;

  const pad = (n) => String(n).padStart(2, "0");
  const toISO = (y, m, d) => y + "-" + pad(m + 1) + "-" + pad(d);
  const toDisplay = (value) => {
    const date = parseISO(value);
    return date ? pad(date.getDate()) + "." + pad(date.getMonth() + 1) + "." + date.getFullYear() : "";
  };
  const parseDisplay = (value) => {
    const match = /^(\d{1,2})[./](\d{1,2})[./](\d{4})$/.exec((value || "").trim());
    if (!match) return null;
    const day = Number(match[1]), month = Number(match[2]), year = Number(match[3]);
    const date = new Date(year, month - 1, day);
    return date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day
      ? toISO(year, month - 1, day) : null;
  };
  const parseISO = (value) => {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    if (!match) return null;
    const y = Number(match[1]), m = Number(match[2]) - 1, d = Number(match[3]);
    const date = new Date(y, m, d);
    return date.getFullYear() === y && date.getMonth() === m && date.getDate() === d ? date : null;
  };
  const dateOnly = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const bound = (name) => activeInput && activeInput[name] ? parseISO(activeInput[name]) : null;
  const businessDay = () => {
    const value = document.querySelector('meta[name="otelsys-business-day"]')?.content;
    return parseISO(value) || new Date();
  };
  const isDisabled = (y, m, d) => {
    const date = new Date(y, m, d);
    const min = bound("min"), max = bound("max");
    return (min && date < dateOnly(min)) || (max && date > dateOnly(max));
  };

  function ensurePopup() {
    if (popup) return popup;
    popup = document.createElement("div");
    popup.className = "otelsys-date-picker";
    popup.setAttribute("role", "dialog");
    popup.setAttribute("aria-label", "Tarih seç");
    popup.hidden = true;
    document.body.appendChild(popup);
    return popup;
  }

  function positionPopup() {
    const rect = activeDisplay.getBoundingClientRect();
    const width = 292, height = popup.offsetHeight || 340;
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8));
    const below = rect.bottom + 8;
    const top = below + height <= window.innerHeight ? below : Math.max(8, rect.top - height - 8);
    popup.style.left = left + "px";
    popup.style.top = top + "px";
  }

  function render() {
    if (!activeInput) return;
    const selected = parseISO(activeInput.value);
    const today = selected || businessDay();
    const title = '<div class="otelsys-date-picker-heading">' +
      '<button type="button" data-action="prev" aria-label="Önceki">‹</button>' +
      '<div class="otelsys-date-picker-title">' +
      '<button type="button" data-action="months">' + MONTHS[shownMonth] + '</button>' +
      '<button type="button" data-action="years">' + shownYear + '</button>' +
      '</div><button type="button" data-action="next" aria-label="Sonraki">›</button></div>';
    let body = "";
    if (view === "days") {
      const firstDay = (new Date(shownYear, shownMonth, 1).getDay() + 6) % 7;
      const daysInMonth = new Date(shownYear, shownMonth + 1, 0).getDate();
      const cells = WEEKDAYS.map((day) => '<span class="otelsys-date-weekday">' + day + '</span>');
      for (let i = 0; i < firstDay; i++) cells.push('<span class="otelsys-date-empty"></span>');
      for (let day = 1; day <= daysInMonth; day++) {
        const iso = toISO(shownYear, shownMonth, day);
        const chosen = activeInput.value === iso;
        const disabled = isDisabled(shownYear, shownMonth, day);
        cells.push('<button type="button" class="otelsys-date-day' + (chosen ? ' is-selected' : '') + '" data-day="' + day + '"' + (disabled ? ' disabled' : '') + '>' + day + '</button>');
      }
      body = '<div class="otelsys-date-grid">' + cells.join("") + '</div>';
    } else if (view === "months") {
      body = '<div class="otelsys-date-month-grid">' + MONTHS.map((month, index) =>
        '<button type="button" data-month="' + index + '"' + (index === shownMonth ? ' class="is-selected"' : '') + '>' + month + '</button>'
      ).join("") + '</div>';
    } else {
      body = '<div class="otelsys-date-year-grid">' + Array.from({length: 12}, (_, index) => yearPageStart + index).map((year) =>
        '<button type="button" data-year="' + year + '"' + (year === shownYear ? ' class="is-selected"' : '') + '>' + year + '</button>'
      ).join("") + '</div>';
    }
    popup.innerHTML = title + body + '<div class="otelsys-date-picker-footer"><button type="button" data-action="today">Bugüne git</button><button type="button" data-action="close">Kapat</button></div>';
    popup.querySelector('[data-action="today"]').disabled = isDisabled(today.getFullYear(), today.getMonth(), today.getDate());
    positionPopup();
  }

  function open(input, display) {
    if (input.disabled || input.readOnly) return;
    activeInput = input;
    activeDisplay = display;
    const value = parseISO(input.value);
    const reference = value || bound("min") || businessDay();
    shownYear = reference.getFullYear();
    shownMonth = reference.getMonth();
    yearPageStart = Math.floor(shownYear / 12) * 12;
    view = "days";
    popup = ensurePopup();
    popup.hidden = false;
    render();
    display.setAttribute("aria-expanded", "true");
  }

  function close() {
    if (popup) popup.hidden = true;
    if (activeDisplay) activeDisplay.setAttribute("aria-expanded", "false");
    activeInput = null;
    activeDisplay = null;
  }

  function commitISO(iso) {
    if (!activeInput || !activeDisplay) return;
    activeInput.value = iso;
    activeDisplay.value = toDisplay(iso);
    activeInput.dispatchEvent(new Event("input", {bubbles: true}));
    activeInput.dispatchEvent(new Event("change", {bubbles: true}));
    close();
  }

  function handleClick(event) {
    const target = event.target.closest("button");
    if (!target || !popup.contains(target) || !activeInput) return;
    if (target.dataset.day) {
      if (!isDisabled(shownYear, shownMonth, Number(target.dataset.day))) {
        commitISO(toISO(shownYear, shownMonth, Number(target.dataset.day)));
      }
    } else if (target.dataset.month !== undefined) {
      shownMonth = Number(target.dataset.month); view = "days"; render();
    } else if (target.dataset.year) {
      shownYear = Number(target.dataset.year); view = "months"; render();
    } else {
      switch (target.dataset.action) {
        case "prev":
          if (view === "days") { shownMonth--; if (shownMonth < 0) { shownMonth = 11; shownYear--; } }
          else if (view === "months") shownYear--;
          else yearPageStart -= 12;
          render(); break;
        case "next":
          if (view === "days") { shownMonth++; if (shownMonth > 11) { shownMonth = 0; shownYear++; } }
          else if (view === "months") shownYear++;
          else yearPageStart += 12;
          render(); break;
        case "months": view = "months"; render(); break;
        case "years": view = "years"; yearPageStart = Math.floor(shownYear / 12) * 12; render(); break;
        case "today": {
          const now = businessDay();
          if (!isDisabled(now.getFullYear(), now.getMonth(), now.getDate())) {
            commitISO(toISO(now.getFullYear(), now.getMonth(), now.getDate()));
          }
          break;
        }
        case "close": close(); break;
      }
    }
  }

  function enhance(input) {
    if (input.dataset.otelsysDatePicker === "1" || input.type !== "date") return;
    input.dataset.otelsysDatePicker = "1";
    const display = document.createElement("input");
    display.type = "text";
    display.className = (input.className || "") + " otelsys-date-display";
    display.placeholder = "GG.AA.YYYY";
    display.autocomplete = "off";
    display.readOnly = true;
    display.setAttribute("aria-readonly", "true");
    display.inputMode = "none";
    display.value = toDisplay(input.value);
    display.required = input.required;
    // Mirror the native date field state on the visible text control.
    // In-house check-in dates are disabled in the room row and must not
    // become editable after the custom picker replaces the native control.
    display.disabled = input.disabled;
    // The visible field is always calendar-only; the hidden source field may remain editable internally.
    display.readOnly = true;
    if (display.disabled) display.setAttribute("aria-disabled", "true");
    else display.removeAttribute("aria-disabled");
    display.setAttribute("aria-label", input.getAttribute("aria-label") || input.labels?.[0]?.textContent || "Tarih");
    display.setAttribute("aria-haspopup", "dialog");
    display.setAttribute("aria-expanded", "false");
    const wrapper = document.createElement("span");
    wrapper.className = "otelsys-date-input-wrap";
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(display);
    if (input.dataset.otelsysCalendarButton === "1") {
      const trigger = document.createElement("button");
      trigger.type = "button";
      trigger.className = "otelsys-date-trigger";
      trigger.setAttribute("aria-label", "Takvimi aç");
      trigger.setAttribute("title", "Takvimi aç");
      trigger.textContent = "▦";
      trigger.addEventListener("click", () => open(input, display));
      wrapper.appendChild(trigger);
    }
    wrapper.appendChild(input);
    input.classList.add("otelsys-date-source");
    input.required = false;
    input.tabIndex = -1;

    const syncDisplay = () => { display.value = toDisplay(input.value); };
    input.addEventListener("input", syncDisplay);
    input.addEventListener("change", syncDisplay);
    display.addEventListener("input", () => {
      const iso = parseDisplay(display.value);
      if (iso) {
        const min = input.min ? parseISO(input.min) : null;
        const max = input.max ? parseISO(input.max) : null;
        const parsed = parseISO(iso);
        if ((!min || parsed >= min) && (!max || parsed <= max)) {
          input.value = iso;
          input.dispatchEvent(new Event("input", {bubbles: true}));
          input.dispatchEvent(new Event("change", {bubbles: true}));
        }
      } else if (display.value.trim() === "") {
        input.value = "";
        input.dispatchEvent(new Event("input", {bubbles: true}));
        input.dispatchEvent(new Event("change", {bubbles: true}));
      }
    });
    // Keyboard tabbing into a date field only focuses it; it must not
    // open the calendar. Open the picker by tapping/clicking or pressing Enter.
    display.addEventListener("focus", () => {
      if (display.dataset.skipNextCalendarOpen === "1") {
        delete display.dataset.skipNextCalendarOpen;
      }
    });
    display.addEventListener("click", () => open(input, display));
    display.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(input, display); }
      if (event.key === "Escape" && activeInput === input) close();
    });
    input.addEventListener("change", syncDisplay);
    input.addEventListener("input", syncDisplay);
  }

  document.addEventListener("DOMContentLoaded", () => {
    ensurePopup();
    document.querySelectorAll('input[type="date"]').forEach(enhance);
    document.addEventListener("click", handleClick);
    document.addEventListener("pointerdown", (event) => {
      if (popup && !popup.hidden && !popup.contains(event.target) && event.target !== activeDisplay) close();
    });
    document.addEventListener("keydown", (event) => { if (event.key === "Escape" && activeInput) close(); });
    window.addEventListener("resize", () => { if (activeInput && popup && !popup.hidden) positionPopup(); });
    window.addEventListener("scroll", () => { if (activeInput && popup && !popup.hidden) positionPopup(); }, true);
    new MutationObserver((records) => records.forEach((record) => record.addedNodes.forEach((node) => {
      if (node.nodeType !== 1) return;
      if (node.matches && node.matches('input[type="date"]')) enhance(node);
      node.querySelectorAll && node.querySelectorAll('input[type="date"]').forEach(enhance);
    }))).observe(document.body, {childList: true, subtree: true});
  });
})();
