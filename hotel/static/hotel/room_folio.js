document.querySelector(".movement-table tbody").addEventListener("click", (event) => {
  const row = event.target.closest("tr");
  const selection = row?.querySelector(".movement-select");
  if (selection) {
    selection.checked = true;
    selection.focus({ preventScroll: true });
  }
});
