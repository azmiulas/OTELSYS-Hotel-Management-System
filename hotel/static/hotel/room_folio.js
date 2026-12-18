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


const transferPostingsButton = document.querySelector("[data-transfer-postings]");
if (transferPostingsButton && movementMenu.dataset.transferUrl) {
  transferPostingsButton.addEventListener("click", () => {
    const selected = [...selectedMovements];
    if (!selected.length || selected.some((value) => !value.startsWith("posting-"))) {
      window.alert("Posting transferi için yalnızca posting hareketlerini seçin.");
      return;
    }
    const targetFolio = window.prompt("Hedef 5 haneli Folyo No:");
    if (targetFolio === null) return;
    if (!/^\\d{5}$/.test(targetFolio.trim())) {
      window.alert("Hedef Folyo No 5 haneli olmalıdır.");
      return;
    }
    const csrf = document.querySelector('input[name="csrfmiddlewaretoken"]')?.value;
    if (!csrf) {
      window.alert("Güvenlik anahtarı bulunamadı. Sayfayı yenileyin.");
      return;
    }
    const form = document.createElement("form");
    form.method = "POST";
    form.action = movementMenu.dataset.transferUrl;
    const add = (name, value) => {
      const input = document.createElement("input");
      input.type = "hidden";
      input.name = name;
      input.value = value;
      form.append(input);
    };
    add("csrfmiddlewaretoken", csrf);
    add("target_folio_number", targetFolio.trim());
    selected.forEach((value) => add("posting_ids", value.slice("posting-".length)));
    document.body.append(form);
    form.submit();
  });
}

const folioSaveForm = document.querySelector("#folio-save-form");
if (folioSaveForm) {
  const saveButton = folioSaveForm.querySelector('button[type="submit"]');
  const original = new FormData(folioSaveForm);
  const changed = () => [...new FormData(folioSaveForm).entries()].some(([key, value]) => original.get(key) !== value);
  const mark = () => { if (saveButton) saveButton.textContent = changed() ? "Kaydet *" : "Kaydet"; };
  folioSaveForm.addEventListener("input", mark);
  folioSaveForm.addEventListener("change", mark);
}
