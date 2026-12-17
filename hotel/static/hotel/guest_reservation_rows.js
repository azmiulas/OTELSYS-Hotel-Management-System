document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-row-href]").forEach((row) => {
    const openRow = (event) => {
      if (event.target.closest("a, button, input, select, textarea, form")) return;
      window.open(row.dataset.rowHref, "_blank", "noopener");
    };
    row.addEventListener("click", openRow);
    row.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      window.open(row.dataset.rowHref, "_blank", "noopener");
    });
  });
});
