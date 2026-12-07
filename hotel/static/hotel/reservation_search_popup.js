const rows = [...document.querySelectorAll("[data-search-row]")];
const detail = document.querySelector("[data-search-detail]");
const selectRow = (row) => {
  document.querySelector("[data-search-row].is-selected")?.classList.remove("is-selected");
  row.classList.add("is-selected");
  detail.href = row.dataset.detailUrl;
  detail.removeAttribute("aria-disabled");
};
for (const row of rows) {
  row.addEventListener("click", () => selectRow(row));
  row.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      selectRow(row);
    }
  });
}
if (rows.length) selectRow(rows[0]);
const filterRow = document.querySelector("[data-search-filters]");
const headers = [...document.querySelectorAll("thead tr:first-child th")];
const filters = headers.map((header, index) => {
  const cell = document.createElement("th");
  filterRow.append(cell);
  if (index === 0) return null;
  const input = document.createElement("input");
  input.type = "search";
  input.setAttribute("aria-label", header.textContent.trim());
  cell.append(input);
  return input;
});
const normalize = (text) => text.toLocaleLowerCase("tr");
for (const filter of filters) {
  filter?.addEventListener("input", () => {
    for (const row of rows) {
      row.hidden = filters.some((input, index) =>
        input && !normalize(row.cells[index].textContent).includes(normalize(input.value.trim()))
      );
    }
    const selected = rows.find((row) => row.classList.contains("is-selected") && !row.hidden);
    if (!selected) {
      const firstVisible = rows.find((row) => !row.hidden);
      if (firstVisible) selectRow(firstVisible);
      else {
        document.querySelector("[data-search-row].is-selected")?.classList.remove("is-selected");
        detail.removeAttribute("href");
        detail.setAttribute("aria-disabled", "true");
      }
    }
  });
}
document.querySelectorAll("[data-search-close]").forEach((button) => {
  button.addEventListener("click", () => window.parent.postMessage("reservation-search-close", window.location.origin));
});
document.querySelector("[data-search-new]").addEventListener("click", (event) => {
  event.preventDefault();
  window.parent.postMessage("reservation-search-new", window.location.origin);
});
