const movementTable = document.querySelector(".movement-table");
const movementRows = movementTable.querySelector("tbody");
const selectionError = document.querySelector("[data-selection-error]");
const storageKey = movementTable.dataset.selectionKey;
let selectedMovements = new Set();
let storageAvailable = true;

try {
  const saved = JSON.parse(sessionStorage.getItem(storageKey) || "[]");
  if (!Array.isArray(saved) || !saved.every((value) => typeof value === "string")) {
    throw new Error("Geçersiz hareket seçimi");
  }
  selectedMovements = new Set(saved);
} catch (error) {
  storageAvailable = false;
  selectionError.hidden = false;
  console.error("Hareket seçimleri yüklenemedi:", error);
}

movementRows.querySelectorAll(".movement-select").forEach((input) => {
  input.checked = selectedMovements.has(input.value);
});

function activateRow(row) {
  if (!row?.querySelector(".movement-select")) return;
  movementRows.querySelector(".movement-active")?.classList.remove("movement-active");
  row.classList.add("movement-active");
}

movementRows.addEventListener("click", (event) => {
  activateRow(event.target.closest("tr"));
});

movementRows.addEventListener("keydown", (event) => {
  if (event.target.matches("tr") && (event.key === "Enter" || event.key === " ")) {
    event.preventDefault();
    activateRow(event.target);
  }
});

movementRows.addEventListener("change", (event) => {
  const input = event.target;
  if (!input.matches(".movement-select")) return;
  if (input.checked) selectedMovements.add(input.value);
  else selectedMovements.delete(input.value);
  if (storageAvailable) {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify([...selectedMovements]));
    } catch (error) {
      storageAvailable = false;
      selectionError.hidden = false;
      console.error("Hareket seçimleri saklanamadı:", error);
    }
  }
});
