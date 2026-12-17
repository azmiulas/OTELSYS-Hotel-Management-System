(() => {
  const rows = [...document.querySelectorAll("[data-guest-row]")];
  const selectAll = document.querySelector("[data-select-all]");

  const selectRow = (row, focus = false) => {
    rows.forEach(item => item.classList.toggle("is-selected", item === row));
    if (focus) {
      row.focus({ preventScroll: true });
      row.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  };

  const openGuest = row => {
    if (row.dataset.detailUrl) window.open(row.dataset.detailUrl, "_blank", "noopener");
  };

  const updateSelectAll = () => {
    if (!selectAll) return;
    const boxes = rows.map(row => row.querySelector("[data-guest-select]")).filter(Boolean);
    selectAll.checked = boxes.length > 0 && boxes.every(box => box.checked);
    selectAll.indeterminate = boxes.some(box => box.checked) && !selectAll.checked;
  };

  rows.forEach((row, index) => {
    row.addEventListener("click", event => {
      if (event.target.closest("a, input, button, select, textarea")) return;
      selectRow(row, true);
      openGuest(row);
    });
    row.addEventListener("focus", () => selectRow(row));
    row.addEventListener("dblclick", event => {
      if (event.target.closest("a, input, button, select, textarea")) return;
      openGuest(row);
    });
    row.addEventListener("keydown", event => {
      if (event.altKey || event.ctrlKey || event.metaKey ||
          event.target.closest("a, input, button, select, textarea")) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const direction = event.key === "ArrowDown" ? 1 : -1;
        const next = rows[Math.max(0, Math.min(rows.length - 1, index + direction))];
        if (next && next !== row) selectRow(next, true);
      } else if (event.key === "Home" || event.key === "End") {
        event.preventDefault();
        const next = event.key === "Home" ? rows[0] : rows[rows.length - 1];
        if (next) selectRow(next, true);
      } else if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openGuest(row);
      }
    });
    row.querySelector("[data-guest-select]")?.addEventListener("change", updateSelectAll);
  });

  selectAll?.addEventListener("change", () => {
    rows.forEach(row => {
      const box = row.querySelector("[data-guest-select]");
      if (box) box.checked = selectAll.checked;
    });
    updateSelectAll();
  });

  if (rows.length) selectRow(rows[0]);
})();
