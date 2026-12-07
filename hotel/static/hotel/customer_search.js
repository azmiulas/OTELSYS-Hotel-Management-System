(() => {
  const rows = [...document.querySelectorAll("[data-customer-row]")];
  const filters = [...document.querySelectorAll("[data-column-filter]")];
  const room = document.querySelector("#room-filter");
  const count = document.querySelector("#customer-count");
  const panels = [...document.querySelectorAll("[data-history-panel]")];
  const selectButton = document.querySelector("#select-customer");
  const creditPanel = document.querySelector(".credit-panel");
  const normalize = value => value.toLocaleLowerCase("tr-TR").trim();

  function filterRows() {
    let visible = 0;
    for (const row of rows) {
      const matchesRoom = !room.value || row.dataset.rooms.split("|").includes(room.value);
      const matchesFields = filters.every(input =>
        normalize(row.cells[Number(input.dataset.columnFilter)].textContent).includes(normalize(input.value))
      );
      row.hidden = !(matchesRoom && matchesFields);
      if (!row.hidden) visible++;
      if (row.hidden && row.classList.contains("selected")) {
        row.classList.remove("selected");
        panels.forEach(panel => { panel.hidden = true; });
        creditPanel.textContent = "";
        if (selectButton) selectButton.disabled = true;
      }
    }
    count.textContent = `${visible} / ${rows.length}`;
  }

  function selectRow(row) {
    rows.forEach(item => item.classList.toggle("selected", item === row));
    panels.forEach(panel => { panel.hidden = panel.id !== row.dataset.history; });
    creditPanel.textContent = row.dataset.credit;
    if (selectButton) {
      selectButton.disabled = false;
      selectButton.dataset.url = row.dataset.selectUrl;
    }
  }

  filters.forEach(input => input.addEventListener("input", filterRows));
  room.addEventListener("change", filterRows);
  rows.forEach(row => {
    row.addEventListener("click", () => selectRow(row));
    row.addEventListener("dblclick", () => {
      if (row.dataset.selectUrl) window.location.assign(row.dataset.selectUrl);
    });
    row.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        selectRow(row);
      }
    });
    if (selectButton) selectButton.addEventListener("click", () => window.location.assign(selectButton.dataset.url));
  });
  filterRows();
})();
