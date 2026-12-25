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

  // The compact funnel control lives in the first filter-row cell; it replaces
  // a separate toolbar button and preserves room-table width on mobile.
  const filterToggleCell = filterRow.cells[0];
  if (filterToggleCell && !filterToggleCell.querySelector("[data-toggle-housekeeping-filters]")) {
    const filterToggle = document.createElement("button");
    filterToggle.type = "button";
    filterToggle.className = "hk-filter-icon-button";
    filterToggle.setAttribute("data-toggle-housekeeping-filters", "");
    filterToggle.setAttribute("aria-label", "Filtreleri göster veya gizle");
    filterToggle.setAttribute("aria-expanded", "true");
    filterToggle.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5h18l-7 8v5l-4 2v-7L3 5z"/></svg>';
    filterToggle.addEventListener("click", () => {
      const collapsed = filterRow.classList.toggle("filters-collapsed");
      filterToggle.setAttribute("aria-expanded", String(!collapsed));
      filterToggle.setAttribute("aria-label", collapsed ? "Filtreleri göster" : "Filtreleri gizle");
    });
    filterToggleCell.appendChild(filterToggle);
  }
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

    try {
      const saved = JSON.parse(storage?.getItem(storageKey) || "{}");
      if (Array.isArray(saved.hidden)) hiddenColumns = new Set(saved.hidden);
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
        }));
      } catch (_) {
        // The table still works for the current visit when storage is blocked.
      }
    }

    applyOrder(savedOrder);
    applyHiddenColumns();

    const picker = document.createElement("details");
    picker.className = "hk-column-picker";
    const trigger = document.createElement("summary");
    trigger.className = "button secondary hk-column-picker-trigger";
    trigger.textContent = "Sütunları düzenle";
    trigger.setAttribute("aria-label", "Sütunları taşı veya gizle");
    const panel = document.createElement("div");
    panel.className = "hk-column-picker-panel";
    const panelTitle = document.createElement("strong");
    panelTitle.className = "hk-column-picker-title";
    panelTitle.textContent = "Görünen sütunlar";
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
      applyHiddenColumns();
      optionInputs.forEach(input => { input.checked = true; });
      savePreferences();
    });

    panel.append(panelTitle, options, reset);
    picker.append(trigger, panel);
    toolbar.append(picker, count);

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
      const matches = activeFilters.every(filter =>
        normalize(row.cells[filter.column]?.textContent).includes(filter.value)
      );
      row.hidden = !matches;
      if (matches) visible += 1;
      if (!matches && row.classList.contains("is-selected")) {
        row.classList.remove("is-selected");
      }
    });

    count.textContent = activeFilters.length
      ? visible + " / " + rows.length + " oda"
      : rows.length + " oda";
  }

  filters.forEach(input => input.addEventListener("input", applyFilters));
  document.addEventListener("housekeeping:updated", applyFilters);
  applyFilters();
})();
