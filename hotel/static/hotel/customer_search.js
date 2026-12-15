(() => {
  const rows = [...document.querySelectorAll("[data-customer-row]")];
  const filters = [...document.querySelectorAll("[data-column-filter]")];
  const room = document.querySelector("#room-filter");
  const count = document.querySelector("#customer-count");
  const panels = [...document.querySelectorAll("[data-history-panel]")];
  const selectButton = document.querySelector("#select-customer");
  const newReservationButton = document.querySelector("#new-customer-reservation");
  const creditPanel = document.querySelector(".credit-panel");
  const assignmentForm = document.querySelector("[data-customer-assignment-form]");
  const selectionError = document.querySelector("#customer-selection-error");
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
        if (newReservationButton) { newReservationButton.disabled = true; delete newReservationButton.dataset.url; }
      }
    }
    count.textContent = `${visible} / ${rows.length}`;
  }

  function selectRow(row) {
    rows.forEach(item => item.classList.toggle("selected", item === row));
    panels.forEach(panel => { panel.hidden = panel.id !== row.dataset.history; });
    creditPanel.textContent = row.dataset.credit;
    if (selectButton && row.dataset.selectUrl) {
      selectButton.disabled = false;
      selectButton.dataset.url = row.dataset.selectUrl;
      selectButton.dataset.customerId = row.dataset.customerId;
    }
    if (newReservationButton) {
      newReservationButton.disabled = false;
      newReservationButton.dataset.url = `${newReservationButton.dataset.baseUrl}?customer=${encodeURIComponent(row.dataset.customerId)}`;
    }
  }

  filters.forEach(input => input.addEventListener("input", filterRows));
  room.addEventListener("change", filterRows);
  function visibleRows() {
    return rows.filter(row => !row.hidden);
  }

  function moveSelection(direction) {
    const available = visibleRows();
    if (!available.length) return;
    const current = available.findIndex(row => row.classList.contains("selected"));
    const next = current < 0
      ? (direction > 0 ? 0 : available.length - 1)
      : Math.max(0, Math.min(available.length - 1, current + direction));
    const row = available[next];
    selectRow(row);
    row.focus({preventScroll: true});
    row.scrollIntoView({block: "nearest"});
  }

  document.addEventListener("keydown", event => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const target = event.target;
    if (target && target.matches("input, select, textarea, [contenteditable='true']")) return;
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    moveSelection(event.key === "ArrowDown" ? 1 : -1);
  });

  rows.forEach(row => {
    row.addEventListener("click", () => selectRow(row));
    row.addEventListener("dblclick", () => {
      selectRow(row);
      // Existing guests are reassigned through the authenticated selection
      // POST. Empty guest slots open their detail form prefilled with the
      // selected legacy customer.
      if (assignmentForm && selectButton && !selectButton.disabled) {
        selectButton.click();
      } else {
        const targetUrl = row.dataset.entryUrl || row.dataset.selectUrl;
        if (targetUrl && typeof window.openReservationDialog === "function") {
          const entryLink = document.createElement("a");
          entryLink.href = targetUrl;
          entryLink.setAttribute("data-reservation-modal", "");
          entryLink.setAttribute("data-customer-modal", "");
          window.openReservationDialog(entryLink);
        } else if (targetUrl) {
          window.location.assign(targetUrl);
        }
      }
    });
    row.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        selectRow(row);
      }
    });
  });
  if (newReservationButton) {
    newReservationButton.addEventListener("click", () => {
      const url = newReservationButton.dataset.url;
      if (!url || newReservationButton.disabled) return;
      // Open synchronously from the click gesture so browsers do not block
      // the new tab as a popup. The existing customer-search tab stays open.
      const newTab = window.open(url, "_blank", "noopener,noreferrer");
      if (!newTab) {
        // If the browser blocks new tabs, preserve the selected customer URL
        // and show a clear browser-level fallback rather than silently losing it.
        newReservationButton.title = "Yeni sekme açılamadı. Tarayıcınızın açılır pencere iznini kontrol edin.";
      }
    });
  }
  if (selectButton) {
    selectButton.addEventListener("click", async () => {
      if (!selectButton.dataset.url) return;
      if (!assignmentForm) {
        window.location.assign(selectButton.dataset.url);
        return;
      }
      selectButton.disabled = true;
      selectionError.hidden = true;
      try {
        const body = new URLSearchParams(new FormData(assignmentForm));
        body.set("customer", selectButton.dataset.customerId);
        const response = await fetch(selectButton.dataset.url, {
          method: "POST",
          headers: {"Content-Type": "application/x-www-form-urlencoded"},
          body,
        });
        if (!response.headers.get("content-type")?.includes("application/json")) {
          throw new Error(document.querySelector(".customer-search").dataset.customerError);
        }
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || document.querySelector(".customer-search").dataset.customerError);
        window.location.assign(result.redirect_url);
      } catch (error) {
        selectionError.textContent = error instanceof TypeError || error instanceof SyntaxError
          ? document.querySelector(".customer-search").dataset.customerError
          : error.message;
        selectionError.hidden = false;
        selectButton.disabled = false;
      }
    });
  }
  filterRows();
})();
