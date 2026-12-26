/* Oda Bakım table filters, row selection and per-user column layout. */
(() => {
  const table = document.querySelector(".housekeeping-table");
  if (!table || table.dataset.housekeepingFiltersReady === "true") return;

  const filterRow = table.tHead?.querySelector("[data-housekeeping-filter-row]");
  const headerRow = table.tHead?.rows?.[0];
  const body = table.tBodies?.[0];
  const form = table.closest("form");
  const toolbar = form?.querySelector(".housekeeping-toolbar");
  if (!filterRow || !body || !toolbar) return;

  table.dataset.housekeepingFiltersReady = "true";
  const filters = [...filterRow.querySelectorAll("[data-housekeeping-column-filter]")];
  const summaryFilters = [...document.querySelectorAll("[data-housekeeping-status-filter]")];
  let selectedSummaryStatus = "";

  const filterToggleCell = filterRow.cells[0];
  const count = document.createElement("span");
  count.className = "hk-filter-count";
  count.setAttribute("role", "status");
  count.setAttribute("aria-live", "polite");

  const normalize = value => String(value || "").trim().toLocaleLowerCase("tr");
  const dataRows = () => [...body.rows].filter(row => row.dataset.emptyState !== "true");

  function activateRow(selectedRow) {
    dataRows().forEach(row => {
      row.classList.toggle("is-selected", row === selectedRow);
    });
  }

  // Keep a single active-row marker (blue highlight + left arrow) while the
  // existing checkboxes continue to support multi-room bulk actions.
  body.addEventListener("click", event => {
    const row = event.target.closest("tr");
    if (!row || row.hidden || row.dataset.emptyState === "true") return;
    activateRow(row);
  });

  // Column order and visibility are saved per signed-in user and hotel on
  // this browser. The select-checkbox column remains fixed and visible.
  if (headerRow && table.rows) {
    const defaultOrder = [...headerRow.cells].map((cell, index) =>
      cell.dataset.columnKey || "column-" + index
    );
    const preferenceScope = table.dataset.preferenceScope || "default";
    const storageKey = "otelsys:housekeeping:columns:v1:" + preferenceScope;
    const storage = (() => {
      try { return typeof window !== "undefined" ? window.localStorage : null; }
      catch (_) { return null; }
    })();
    let hiddenColumns = new Set();
    let savedOrder = defaultOrder;
    let savedWidths = {};

    try {
      const saved = JSON.parse(storage?.getItem(storageKey) || "{}");
      if (Array.isArray(saved.hidden)) hiddenColumns = new Set(saved.hidden);
      if (saved.widths && typeof saved.widths === "object") savedWidths = saved.widths;
      if (Array.isArray(saved.order)) {
        const valid = saved.order.filter(key => defaultOrder.includes(key));
        savedOrder = [...valid, ...defaultOrder.filter(key => !valid.includes(key))];
      }
    } catch (_) {
      hiddenColumns = new Set();
      savedOrder = defaultOrder;
    }

    function currentOrder() {
      return [...headerRow.cells].map((cell, index) =>
        cell.dataset.columnKey || "column-" + index
      );
    }

    function moveColumn(key, targetIndex) {
      const fromIndex = currentOrder().indexOf(key);
      if (fromIndex < 0 || fromIndex === targetIndex || targetIndex < 0) return;
      [...table.rows].forEach(row => {
        const moving = row.cells[fromIndex];
        const target = row.cells[targetIndex];
        if (!moving || !target) return;
        if (fromIndex < targetIndex) target.after(moving);
        else target.before(moving);
      });
    }

    function applyOrder(order) {
      order.forEach((key, targetIndex) => moveColumn(key, targetIndex));
    }

    function applyHiddenColumns() {
      [...headerRow.cells].forEach((header, index) => {
        const key = header.dataset.columnKey || "column-" + index;
        if (key === "select") return;
        const columnIndex = header.cellIndex;
        [...table.rows].forEach(row => {
          if (row.cells[columnIndex]) row.cells[columnIndex].hidden = hiddenColumns.has(key);
        });
      });
    }

    function savePreferences() {
      try {
        storage?.setItem(storageKey, JSON.stringify({
          order: currentOrder(),
          hidden: [...hiddenColumns],
          widths: Object.fromEntries(
            [...headerRow.cells]
              .filter(header => header.dataset.columnKey && header.dataset.columnWidth)
              .map(header => [header.dataset.columnKey, Number(header.dataset.columnWidth)])
          ),
        }));
      } catch (_) {
        // The table still works for the current visit when storage is blocked.
      }
    }

    applyOrder(savedOrder);

    // Tag every header/body/filter cell with its logical column key. This
    // keeps responsive sizing correct even after the user reorders columns.
    function syncCellColumnKeys() {
      const keys = [...headerRow.cells].map((header, index) =>
        header.dataset.columnKey || "column-" + index
      );
      [...table.rows].forEach(row => {
        keys.forEach((key, index) => {
          if (row.cells[index]) row.cells[index].dataset.columnKey = key;
        });
      });
    }
    syncCellColumnKeys();
    applyHiddenColumns();

    // Every data column can be widened independently. Its initial rendered
    // width is the minimum; there is deliberately no artificial maximum.
    const resizableColumnKeys = new Set(
      [...headerRow.cells]
        .map((cell, index) => cell.dataset.columnKey || "column-" + index)
        .filter(key => key !== "select")
    );
    const minimumColumnWidths = new Map();
    resizableColumnKeys.forEach(key => {
      const header = [...headerRow.cells].find(cell => cell.dataset.columnKey === key);
      if (header) minimumColumnWidths.set(key, Math.ceil(header.getBoundingClientRect().width));
    });

    function setColumnWidth(key, width) {
      const header = [...headerRow.cells].find(cell => cell.dataset.columnKey === key);
      if (!header) return;
      const minimum = minimumColumnWidths.get(key) || 42;
      const safeWidth = Math.max(minimum, Math.round(width));
      header.dataset.columnWidth = String(safeWidth);
      const columnIndex = header.cellIndex;
      [...table.rows].forEach(row => {
        const cell = row.cells[columnIndex];
        if (!cell) return;
        cell.style.setProperty("width", safeWidth + "px", "important");
        cell.style.setProperty("min-width", minimum + "px", "important");
        cell.style.setProperty("max-width", "none", "important");
      });
    }

    resizableColumnKeys.forEach(key => {
      const header = [...headerRow.cells].find(cell => cell.dataset.columnKey === key);
      if (!header) return;
      const minimum = minimumColumnWidths.get(key) || 42;
      if (Number.isFinite(Number(savedWidths[key])) && Number(savedWidths[key]) >= minimum) {
        setColumnWidth(key, savedWidths[key]);
      }
      const handle = document.createElement("span");
      handle.className = "hk-column-resize-handle";
      handle.setAttribute("role", "separator");
      handle.setAttribute("aria-orientation", "vertical");
      handle.setAttribute("aria-label", "Sütun genişliğini ayarla");
      handle.tabIndex = 0;
      handle.addEventListener("pointerdown", event => {
        event.preventDefault();
        event.stopPropagation();
        const startX = event.clientX;
        const startWidth = header.getBoundingClientRect().width;
        handle.setPointerCapture?.(event.pointerId);
        const move = moveEvent => {
          setColumnWidth(key, startWidth + moveEvent.clientX - startX);
        };
        const finish = finishEvent => {
          handle.removeEventListener("pointermove", move);
          handle.removeEventListener("pointerup", finish);
          handle.removeEventListener("pointercancel", finish);
          savePreferences();
        };
        handle.addEventListener("pointermove", move);
        handle.addEventListener("pointerup", finish);
        handle.addEventListener("pointercancel", finish);
      });
      handle.addEventListener("keydown", event => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        const current = header.getBoundingClientRect().width;
        setColumnWidth(key, current + (event.key === "ArrowRight" ? 8 : -8));
        savePreferences();
      });
      header.appendChild(handle);
    });

    const picker = document.createElement("details");
    picker.className = "hk-column-picker";
    const trigger = document.createElement("summary");
    trigger.className = "hk-column-picker-trigger";
    trigger.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5h18l-7 8v5l-4 2v-7L3 5z"/></svg>';
    trigger.setAttribute("aria-label", "Sütunları taşı veya gizle");
    const panel = document.createElement("div");
    panel.className = "hk-column-picker-panel";
    const panelHeader = document.createElement("div");
    panelHeader.className = "hk-column-picker-header";
    const panelTitle = document.createElement("strong");
    panelTitle.className = "hk-column-picker-title";
    panelTitle.textContent = "Görünen sütunlar";
    const closeButton = document.createElement("button");
    closeButton.type = "button";
    closeButton.className = "hk-column-picker-close";
    closeButton.setAttribute("aria-label", "Menüyü kapat");
    closeButton.textContent = "×";
    closeButton.addEventListener("click", () => { picker.open = false; });
    panelHeader.append(panelTitle, closeButton);
    const options = document.createElement("div");
    options.className = "hk-column-picker-options";
    options.setAttribute("role", "group");
    options.setAttribute("aria-label", "Gösterilecek sütunlar");
    const optionInputs = new Map();

    [...headerRow.cells].forEach((header, index) => {
      const key = header.dataset.columnKey || "column-" + index;
      if (key === "select") return;

      const labelText = (header.textContent || "").replace(/\s+/g, " ").trim();
      const label = document.createElement("label");
      label.className = "hk-column-picker-option";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = !hiddenColumns.has(key);
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) hiddenColumns.delete(key);
        else hiddenColumns.add(key);
        applyHiddenColumns();
        savePreferences();
      });
      const caption = document.createElement("span");
      caption.textContent = labelText || key;
      label.append(checkbox, caption);
      options.appendChild(label);
      optionInputs.set(key, checkbox);
      header.addEventListener("dragend", savePreferences);
    });

    const reset = document.createElement("button");
    reset.type = "button";
    reset.className = "hk-column-picker-reset";
    reset.textContent = "Varsayılan düzene dön";
    reset.addEventListener("click", () => {
      hiddenColumns.clear();
      applyOrder(defaultOrder);
      syncCellColumnKeys();
      resizableColumnKeys.forEach(key => {
        const header = [...headerRow.cells].find(cell => cell.dataset.columnKey === key);
        if (header) {
          delete header.dataset.columnWidth;
          const index = header.cellIndex;
          [...table.rows].forEach(row => {
            const cell = row.cells[index];
            if (cell) {
              cell.style.removeProperty("width");
              cell.style.removeProperty("min-width");
              cell.style.removeProperty("max-width");
            }
          });
        }
      });
      applyHiddenColumns();
      optionInputs.forEach(input => { input.checked = true; });
      savePreferences();
    });

    panel.append(panelHeader, options, reset);
    picker.append(trigger, panel);
    if (filterToggleCell) filterToggleCell.appendChild(picker);
    toolbar.appendChild(count);

    // On phones, render the chooser at document level to escape sticky table
    // ancestors, then anchor a compact panel below the funnel button.
    const mobilePicker = window.matchMedia("(max-width: 760px)");
    const placeMobilePanel = () => {
      if (!picker.open || !mobilePicker.matches || panel.parentElement !== document.body) return;
      const anchor = trigger.getBoundingClientRect();
      const width = Math.min(280, Math.max(220, window.innerWidth - 24));
      panel.style.setProperty("position", "fixed", "important");
      panel.style.setProperty("left", Math.max(12, Math.min(anchor.left, window.innerWidth - width - 12)) + "px", "important");
      panel.style.setProperty("right", "auto", "important");
      panel.style.setProperty("width", width + "px", "important");
      panel.style.setProperty("max-width", "calc(100vw - 24px)", "important");
      panel.style.setProperty("max-height", "min(55dvh, 420px)", "important");
      panel.style.setProperty("top", "12px", "important");
      panel.style.setProperty("transform", "none", "important");
      panel.style.setProperty("z-index", "300", "important");
      const height = panel.getBoundingClientRect().height;
      const top = Math.max(12, Math.min(anchor.bottom + 8, window.innerHeight - height - 12));
      panel.style.setProperty("top", top + "px", "important");
    };
    picker.addEventListener("toggle", () => {
      if (picker.open && mobilePicker.matches) {
        document.body.appendChild(panel);
        placeMobilePanel();
      } else if (!picker.open && panel.parentElement !== picker) {
        panel.removeAttribute("style");
        picker.appendChild(panel);
      }
    });
    window.addEventListener("resize", placeMobilePanel, {passive:true});

    // Close on outside taps or Escape, including taps inside the portaled panel.
    document.addEventListener("click", event => {
      if (picker.open && !picker.contains(event.target) && !panel.contains(event.target)) picker.open = false;
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && picker.open) {
        picker.open = false;
        trigger.focus();
      }
    });

    // Save a changed drag order after the shared table helper completes a drop.
    table.addEventListener("dragend", savePreferences);
  } else {
    toolbar.appendChild(count);
  }

  function applyFilters() {
    const activeFilters = filters
      .map(input => ({
        column: input.closest("th")?.cellIndex ?? -1,
        value: normalize(input.value),
      }))
      .filter(filter => filter.column >= 0 && filter.value);

    const rows = dataRows();
    let visible = 0;
    rows.forEach(row => {
      const rowStatus = row.querySelector(".housekeeping-status");
      const matchesSummary = !selectedSummaryStatus || selectedSummaryStatus === "all" ||
        Boolean(rowStatus?.classList.contains(selectedSummaryStatus));
      const matches = matchesSummary && activeFilters.every(filter =>
        normalize(row.cells[filter.column]?.textContent).includes(filter.value)
      );
      row.hidden = !matches;
      if (matches) visible += 1;
      if (!matches && row.classList.contains("is-selected")) {
        row.classList.remove("is-selected");
      }
    });

    const hasFilter = activeFilters.length > 0 || Boolean(selectedSummaryStatus);
    count.textContent = hasFilter
      ? visible + " / " + rows.length + " oda"
      : rows.length + " oda";
    summaryFilters.forEach(button => {
      const active = button.dataset.housekeepingStatusFilter === selectedSummaryStatus;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  }

  filters.forEach(input => input.addEventListener("input", applyFilters));
  summaryFilters.forEach(button => {
    button.addEventListener("click", () => {
      const status = button.dataset.housekeepingStatusFilter || "";
      selectedSummaryStatus = selectedSummaryStatus === status ? "" : status;
      applyFilters();
    });
  });
  document.addEventListener("housekeeping:updated", applyFilters);
  applyFilters();
})();

/* Mobile pull-to-refresh: the room list is the only scroll viewport while
   the page chrome stays fixed. Allow a deliberate downward pull at the very
   top of that viewport to refresh the current screen. */
(() => {
  const viewport = document.querySelector(".housekeeping-table-wrap");
  if (!viewport || !window.matchMedia("(max-width: 760px)").matches) return;

  let startY = 0;
  let startX = 0;
  let startScrollTop = 0;
  let tracking = false;
  const threshold = 96;

  viewport.addEventListener("touchstart", (event) => {
    if (event.touches.length !== 1) {
      tracking = false;
      return;
    }
    startY = event.touches[0].clientY;
    startX = event.touches[0].clientX;
    startScrollTop = viewport.scrollTop;
    tracking = startScrollTop <= 1;
  }, { passive: true });

  viewport.addEventListener("touchend", (event) => {
    if (!tracking || !event.changedTouches.length) return;
    const touch = event.changedTouches[0];
    const deltaY = touch.clientY - startY;
    const deltaX = Math.abs(touch.clientX - startX);
    tracking = false;

    if (
      deltaY >= threshold &&
      deltaY > deltaX * 1.25 &&
      viewport.scrollTop <= 1
    ) {
      window.location.reload();
    }
  }, { passive: true });

  viewport.addEventListener("touchcancel", () => {
    tracking = false;
  }, { passive: true });
})();
