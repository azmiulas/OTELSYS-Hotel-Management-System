/* Column filters for Oda Bakım. Filter inputs stay attached to their
   columns when the shared table tool reorders those columns. */
(() => {
  const table = document.querySelector(".housekeeping-table");
  if (!table || table.dataset.housekeepingFiltersReady === "true") return;

  const filterRow = table.tHead?.querySelector("[data-housekeeping-filter-row]");
  const body = table.tBodies?.[0];
  const form = table.closest("form");
  const toolbar = form?.querySelector(".housekeeping-toolbar");
  if (!filterRow || !body || !toolbar) return;

  table.dataset.housekeepingFiltersReady = "true";
  const filters = [...filterRow.querySelectorAll("[data-housekeeping-column-filter]")];
  const count = document.createElement("span");
  count.className = "hk-filter-count";
  count.setAttribute("role", "status");
  count.setAttribute("aria-live", "polite");
  toolbar.appendChild(count);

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
