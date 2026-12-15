(() => {
  const rows = [...document.querySelectorAll("[data-guest-row]")];
  const selectAll = document.querySelector("[data-select-all]");
  const updateSelectAll = () => {
    if (!selectAll) return;
    const boxes = rows.map(row => row.querySelector("[data-guest-select]")).filter(Boolean);
    selectAll.checked = boxes.length > 0 && boxes.every(box => box.checked);
    selectAll.indeterminate = boxes.some(box => box.checked) && !selectAll.checked;
  };
  rows.forEach(row => {
    row.addEventListener("click", event => {
      if (event.target.closest("a, input")) return;
      rows.forEach(item => item.classList.remove("is-selected"));
      row.classList.add("is-selected");
    });
    row.addEventListener("dblclick", event => {
      if (event.target.closest("a, input")) return;
      if (row.dataset.detailUrl) window.open(row.dataset.detailUrl, "_blank", "noopener");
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
  if (rows.length) rows[0].classList.add("is-selected");
})();
