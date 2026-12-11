const toolbar = document.querySelector("#transfer-toolbar");
const dateInput = toolbar?.querySelector('input[type="date"]');
const endDateInput = toolbar?.querySelector("[data-end-date]");
const roomTypeSelect = toolbar?.querySelector("[data-room-type]");
const targetInput = document.querySelector("[data-transfer-target-room]");
const transferButton = document.querySelector("[data-transfer-submit]");
const status = document.querySelector("[data-transfer-selection-status]");
const contextMenu = document.querySelector("[data-transfer-context-menu]");
const lockForm = contextMenu?.querySelector("[data-transfer-lock-form]");
const createLink = contextMenu?.querySelector("[data-create-reservation]");
const openLink = contextMenu?.querySelector("[data-open-reservation]");
const otherDialog = document.querySelector("[data-transfer-other-dialog]");
let contextCell = null;

const submitToolbar = () => toolbar?.requestSubmit();
dateInput?.addEventListener("change", submitToolbar);
endDateInput?.addEventListener("change", submitToolbar);
toolbar?.querySelectorAll("[data-long-date], [data-monthly-toggle], input[name='show_price'], input[name='simple']")
  .forEach(control => control.addEventListener("change", submitToolbar));
roomTypeSelect?.addEventListener("change", submitToolbar);
toolbar?.querySelectorAll("[data-type-step]").forEach(button => {
  button.addEventListener("click", () => {
    const options = [...roomTypeSelect.options];
    const current = Math.max(0, options.findIndex(option => option.value === roomTypeSelect.value));
    const next = (current + Number(button.dataset.typeStep) + options.length) % options.length;
    roomTypeSelect.selectedIndex = next;
    submitToolbar();
  });
});

const clearRowSelection = () => {
  document.querySelector(".transfer-calendar tr.is-row-selected")?.classList.remove("is-row-selected");
};
const selectRow = row => {
  clearRowSelection();
  row?.classList.add("is-row-selected");
};
const clearTarget = () => {
  document.querySelector(".transfer-calendar .is-selected")?.classList.remove("is-selected");
  document.querySelector(".transfer-calendar tr.is-target-room")?.classList.remove("is-target-room");
  if (targetInput) targetInput.value = "";
  if (transferButton) transferButton.disabled = true;
};
// Satırın bütün hücreleri (Tip, Oda, Kişi ve tüm tarihler) aynı seçimi yapar.
document.querySelectorAll("[data-transfer-room-row]").forEach(row => {
  row.addEventListener("click", event => {
    if (event.target.closest("button, a, input, select, form")) return;
    selectRow(row);
  });
});
// Tip, Oda ve Kişi hücreleri klavyeyle de seçilebilir.
document.querySelectorAll(".transfer-room-type, .transfer-room-number, .transfer-person-count").forEach(labelCell => {
  labelCell.addEventListener("click", () => {
    selectRow(labelCell.closest("[data-transfer-room-row]"));
    contextMenu.hidden = true;
  });
  labelCell.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      selectRow(labelCell.closest("[data-transfer-room-row]"));
      contextMenu.hidden = true;
    }
  });
});
document.querySelectorAll("[data-transfer-cell]").forEach(cell => {
  cell.addEventListener("click", () => {
    const row = cell.closest("[data-transfer-room-row]");
    const sameRoom = row?.classList.contains("is-source-room");
    selectRow(row);
    const unavailable = row?.dataset.available !== "true" || cell.dataset.stayDate !== "true" ||
      cell.dataset.occupied === "true" || cell.dataset.locked === "true";
    document.querySelector(".transfer-calendar .is-selected")?.classList.remove("is-selected");
    document.querySelector(".transfer-calendar tr.is-target-room")?.classList.remove("is-target-room");
    if (sameRoom || unavailable) {
      clearTarget();
      status.textContent = sameRoom
        ? "Mevcut oda hedef oda olarak seçilemez."
        : "Hedef oda konaklamanın tamamında müsait değil veya seçilen tarih uygun değil.";
      return;
    }
    cell.classList.add("is-selected");
    row.classList.add("is-target-room");
    targetInput.value = cell.dataset.roomId;
    transferButton.disabled = false;
    status.textContent = `Hedef oda seçildi: ${row.dataset.roomNumber}. Transfer için üstteki Transfer Et düğmesine basın.`;
  });

  cell.addEventListener("contextmenu", event => {
    event.preventDefault();
    contextCell = cell;
    document.querySelector(".transfer-calendar .is-selected")?.classList.remove("is-selected");
    const row = cell.closest("[data-transfer-room-row]");
    selectRow(row);
    cell.classList.add("is-selected");
    const occupied = cell.dataset.occupied === "true";
    const locked = cell.dataset.locked === "true";
    const reservationId = cell.dataset.reservationId || "";
    const roomId = cell.dataset.roomId;
    const day = cell.dataset.date;

    createLink.hidden = occupied;
    openLink.hidden = !occupied;
    if (occupied) openLink.href = cell.dataset.reservationUrl;
    lockForm.hidden = !occupied;
    lockForm.elements.room.value = roomId;
    lockForm.elements.reservation.value = reservationId;
    lockForm.elements.stay_date.value = day;
    lockForm.querySelector("[data-lock-room]").disabled = !occupied || locked;
    lockForm.querySelector("[data-unlock-room]").disabled = !occupied || !locked;

    const createUrl = new URL(createLink.href, window.location.href);
    createUrl.searchParams.set("room", row.dataset.roomNumber);
    createUrl.searchParams.set("date", day);
    createLink.href = createUrl.href;

    contextMenu.hidden = false;
    const rect = contextMenu.getBoundingClientRect();
    contextMenu.style.left = `${Math.max(0, Math.min(event.clientX, window.innerWidth - rect.width))}px`;
    contextMenu.style.top = `${Math.max(0, Math.min(event.clientY, window.innerHeight - rect.height))}px`;
    (occupied ? (locked ? lockForm.querySelector("[data-unlock-room]") : lockForm.querySelector("[data-lock-room]")) : createLink).focus();
  });
});

document.querySelector("[data-grid-color]")?.addEventListener("click", () => {
  const current = Number(document.body.dataset.transferPalette || "0");
  const next = (current + 1) % 3;
  document.body.dataset.transferPalette = String(next);
  status.textContent = ["Standart grid renkleri etkin.", "Yumuşak grid renkleri etkin.", "Yüksek kontrast grid renkleri etkin."][next];
  contextMenu.hidden = true;
});
document.querySelector("[data-other-view]")?.addEventListener("click", () => {
  if (!contextCell || !otherDialog) return;
  const row = contextCell.closest("[data-transfer-room-row]");
  const reservation = contextCell.dataset.reservationId
    ? `Rezervasyon kaydı: ${contextCell.dataset.reservationId}. ${contextCell.dataset.guestName || ""}`
    : "Bu tarih için rezervasyon kaydı yok.";
  document.querySelector("[data-transfer-other-content]").textContent =
    `Oda: ${row.dataset.roomNumber} · Tip: ${row.dataset.roomType} · Tarih: ${contextCell.dataset.date}. ${reservation}`;
  otherDialog.showModal();
  contextMenu.hidden = true;
});
document.querySelector("[data-close-other]")?.addEventListener("click", () => otherDialog?.close());

document.addEventListener("click", event => {
  if (!event.target.closest("[data-transfer-context-menu]")) contextMenu.hidden = true;
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape") contextMenu.hidden = true;
});
