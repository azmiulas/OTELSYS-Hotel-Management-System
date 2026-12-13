const movementTable = document.querySelector(".movement-table");
const movementRows = movementTable.querySelector("tbody");
const selectionError = document.querySelector("[data-selection-error]");
const movementMenu = document.querySelector("[data-movement-menu]");
const ledgerBody = document.querySelector(".folio-ledger-body");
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

ledgerBody.addEventListener("contextmenu", (event) => {
  if (!selectedMovements.size) return;
  event.preventDefault();
  activateRow(event.target.closest("tr"));
  const previousFocus = document.activeElement;
  movementMenu.hidden = false;
  const rect = movementMenu.getBoundingClientRect();
  const anchor = event.clientX || event.clientY
    ? { x: event.clientX, y: event.clientY }
    : { x: previousFocus.getBoundingClientRect().left, y: previousFocus.getBoundingClientRect().bottom };
  movementMenu.style.left = `${Math.max(0, Math.min(anchor.x, window.innerWidth - rect.width))}px`;
  movementMenu.style.top = `${Math.max(0, Math.min(anchor.y, window.innerHeight - rect.height))}px`;
  movementMenu.focus({ preventScroll: true });
});

document.addEventListener("pointerdown", (event) => {
  if (!movementMenu.contains(event.target)) movementMenu.hidden = true;
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !movementMenu.hidden) {
    movementMenu.hidden = true;
    movementRows.querySelector(".movement-active")?.focus({ preventScroll: true });
  }
});
window.addEventListener("resize", () => { movementMenu.hidden = true; });
window.addEventListener("scroll", () => { movementMenu.hidden = true; }, true);

const folioSaveForm = document.querySelector("#folio-save-form");
if (folioSaveForm) {
  const saveButton = folioSaveForm.querySelector('button[type="submit"]');
  const original = new FormData(folioSaveForm);
  const changed = () => [...new FormData(folioSaveForm).entries()].some(([key, value]) => original.get(key) !== value);
  const mark = () => { if (saveButton) saveButton.textContent = changed() ? "Kaydet *" : "Kaydet"; };
  folioSaveForm.addEventListener("input", mark);
  folioSaveForm.addEventListener("change", mark);
}
