(() => {
  "use strict";

  const MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
  const WEEKDAYS = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"];
  let activeInput = null;
  let view = "days";
  let shownYear = new Date().getFullYear();
  let shownMonth = new Date().getMonth();
  let yearPageStart = Math.floor(shownYear / 12) * 12;
  let popup;

  const pad = (n) => String(n).padStart(2, "0");
  const toISO = (y, m, d) => y + "-" + pad(m + 1) + "-" + pad(d);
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

  function positionPopup(input) {
    const rect = input.getBoundingClientRect();
    const width = 292;
    const height = popup.offsetHeight || 340;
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
    if (!selected && view === "days" && !popup.dataset.initialized) {
      shownYear = today.getFullYear();
      shownMonth = today.getMonth();
      popup.dataset.initialized = "1";
    }
    const title = '<div class="otelsys-date-picker-heading">' +
      '<button type="button" data-action="prev" aria-label="Önceki">' +
      (view === "years" ? "‹" : "‹") + '</button>' +
      '<div class="otelsys-date-picker-title">' +
      '<button type="button" data-action="months">' + MONTHS[shownMonth] + '</button>' +
      '<button type="button" data-action="years">' + shownYear + '</button>' +
      '</div><button type="button" data-action="next" aria-label="Sonraki">›</button></div>';
    let body = "";
    if (view === "days") {
      const firstDay = (new Date(shownYear, shownMonth, 1).getDay() + 6) % 7;
      const daysInMonth = new Date(shownYear, shownMonth + 1, 0).getDate();
      const cells = [];
      WEEKDAYS.forEach((day) => cells.push('<span class="otelsys-date-weekday">' + day + '</span>'));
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
    popup.innerHTML = title + body + '<div class="otelsys-date-picker-footer"><button type="button" data-action="today">İşaretli tarihi seç</button><button type="button" data-action="close">Kapat</button></div>';
    const footerToday = popup.querySelector('[data-action="today"]');
    footerToday.textContent = selected ? "Seçili tarihi kullan" : "Bugüne git";
    footerToday.disabled = !selected && isDisabled(new Date().getFullYear(), new Date().getMonth(), new Date().getDate());
    positionPopup(activeInput);
  }

  function open(input) {
    if (input.disabled || input.readOnly) return;
    activeInput = input;
    const value = parseISO(input.value);
    const reference = value || bound("min") || new Date();
    shownYear = reference.getFullYear();
    shownMonth = reference.getMonth();
    yearPageStart = Math.floor(shownYear / 12) * 12;
    view = "days";
    popup = ensurePopup();
    popup.hidden = false;
    delete popup.dataset.initialized;
    render();
  }

  function close() {
    if (popup) popup.hidden = true;
    const previousInput = activeInput;
    if (previousInput) {
      previousInput.removeAttribute("aria-expanded");
      // Release focus from the date field when the user clicks another control.
      previousInput.blur();
    }
    activeInput = null;
  }

  function chooseDay(day) {
    if (!activeInput || isDisabled(shownYear, shownMonth, day)) return;
    activeInput.value = toISO(shownYear, shownMonth, day);
    activeInput.dispatchEvent(new Event("input", {bubbles: true}));
    activeInput.dispatchEvent(new Event("change", {bubbles: true}));
    close();
  }

  function handleClick(event) {
    const target = event.target.closest("button");
    if (!target || !popup.contains(target) || !activeInput) return;
    if (target.dataset.day) chooseDay(Number(target.dataset.day));
    else if (target.dataset.month !== undefined) { shownMonth = Number(target.dataset.month); view = "days"; render(); }
    else if (target.dataset.year) { shownYear = Number(target.dataset.year); view = "months"; render(); }
    else {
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
          const chosen = parseISO(activeInput.value);
          if (chosen) chooseDay(chosen.getDate());
          else {
            const now = new Date();
            shownYear = now.getFullYear(); shownMonth = now.getMonth(); view = "days"; render();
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
    input.setAttribute("aria-haspopup", "dialog");
    input.setAttribute("aria-expanded", "false");
    input.addEventListener("pointerdown", (event) => {
      if (input.disabled || input.readOnly) return;
      event.preventDefault();
      open(input);
      input.setAttribute("aria-expanded", "true");
    });
    // Prevent the browser's native date popup from opening after our custom picker.
    input.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (activeInput !== input) {
        open(input);
        input.setAttribute("aria-expanded", "true");
      }
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        open(input);
        input.setAttribute("aria-expanded", "true");
      }
      if (event.key === "Escape" && activeInput === input) close();
    });
    input.addEventListener("change", () => {
      if (activeInput === input) {
        const value = parseISO(input.value);
        if (value) { shownYear = value.getFullYear(); shownMonth = value.getMonth(); render(); }
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    ensurePopup();
    document.querySelectorAll('input[type="date"]').forEach(enhance);
    document.addEventListener("click", handleClick);
    document.addEventListener("pointerdown", (event) => {
      if (popup && !popup.hidden && !popup.contains(event.target) && event.target !== activeInput) close();
    });
    document.addEventListener("keydown", (event) => { if (event.key === "Escape" && activeInput) close(); });
    window.addEventListener("resize", () => { if (activeInput && popup && !popup.hidden) positionPopup(activeInput); });
    window.addEventListener("scroll", () => { if (activeInput && popup && !popup.hidden) positionPopup(activeInput); }, true);
    new MutationObserver((records) => records.forEach((record) => record.addedNodes.forEach((node) => {
      if (node.nodeType !== 1) return;
      if (node.matches && node.matches('input[type="date"]')) enhance(node);
      node.querySelectorAll && node.querySelectorAll('input[type="date"]').forEach(enhance);
    }))).observe(document.body, {childList: true, subtree: true});
  });
})();