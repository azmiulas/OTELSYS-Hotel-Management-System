const dateInput = document.querySelector(".transfer-date-form input[type='date']");
dateInput?.addEventListener("change", () => dateInput.form.requestSubmit());

const targetInput = document.querySelector("[data-transfer-target-room]");
const transferButton = document.querySelector("[data-transfer-submit]");
const status = document.querySelector("[data-transfer-selection-status]");
const sourceRow = document.querySelector(".is-source-room");
document.querySelectorAll("[data-transfer-cell]").forEach(cell => {
  cell.addEventListener("click", () => {
    const roomId = cell.dataset.roomId;
    const roomNumber = cell.closest("[data-transfer-room-row]")?.dataset.roomNumber;
    const sameRoom = roomId === sourceRow?.dataset.roomId;
    const row = cell.closest("[data-transfer-room-row]");
    const unavailable = row?.dataset.available !== "true" || cell.dataset.stayDate !== "true";
    document.querySelector(".transfer-calendar .is-selected")?.classList.remove("is-selected");
    document.querySelector(".transfer-calendar tr.is-target-room")?.classList.remove("is-target-room");
    if (sameRoom || unavailable) {
      targetInput.value = "";
      transferButton.disabled = true;
      status.textContent = sameRoom
        ? "Mevcut oda hedef oda olarak seçilemez."
        : "Oda, konaklama süresinin tamamında müsait değil veya seçilen tarih konaklama aralığında değil.";
      return;
    }
    cell.classList.add("is-selected");
    cell.closest("[data-transfer-room-row]")?.classList.add("is-target-room");
    targetInput.value = roomId;
    transferButton.disabled = false;
    status.textContent = `Hedef oda seçildi: ${roomNumber}. Transfer etmek için üstteki Transfer Et düğmesine basın.`;
  });
});
