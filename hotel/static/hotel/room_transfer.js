const toolbar = document.querySelector("#transfer-toolbar");
const dateInput = toolbar?.querySelector('input[type="date"]');
const endDateInput = toolbar?.querySelector("[data-end-date]");
const roomTypeSelect = toolbar?.querySelector("[data-room-type]");
const targetInput = document.querySelector("[data-transfer-target-room]");
const transferButton = document.querySelector("[data-transfer-submit]");
const syncTransferButtons = disabled => document.querySelectorAll("[data-transfer-submit]").forEach(button => { button.disabled = disabled; });
const status = document.querySelector("[data-transfer-selection-status]");
const guestTransferMode = document.querySelector(".transfer-screen")?.dataset.guestTransfer === "true";
const contextMenu = document.querySelector("[data-transfer-context-menu]");
const lockForm = contextMenu?.querySelector("[data-transfer-lock-form]");
const createLink = contextMenu?.querySelector("[data-create-reservation]");
const openLink = contextMenu?.querySelector("[data-open-reservation]");
const otherDialog = document.querySelector("[data-transfer-other-dialog]");
let contextCell = null;


const transferForm = document.querySelector("#room-transfer-form");
const transferDateInput = transferForm?.querySelector("[data-transfer-date]");
const transferConfirmDialog = document.querySelector("[data-transfer-confirm-dialog]");
const confirmTransferButton = transferConfirmDialog?.querySelector("[data-confirm-transfer]");
const cancelTransferButton = transferConfirmDialog?.querySelector("[data-cancel-transfer]");
let transferConfirmed = false;

// Her gönderim yolunda (buton, çift tıklama veya Enter) transfer öncesi onay zorunludur.
transferForm?.addEventListener("submit", event => {
  if (transferConfirmed) {
    transferConfirmed = false;
    return;
  }
  event.preventDefault();
  if (!targetInput?.value) return;
  transferConfirmDialog?.showModal();
});
confirmTransferButton?.addEventListener("click", () => {
  if (!transferForm || !targetInput?.value) {
    transferConfirmDialog?.close();
    return;
  }
  transferConfirmed = true;
  transferConfirmDialog.close();
  HTMLFormElement.prototype.submit.call(transferForm);
});
cancelTransferButton?.addEventListener("click", () => transferConfirmDialog?.close());

// Masaüstü: sağ tuş basılıyken kaynak odayı hedef satıra sürükle.
const sourceRoomInput = transferForm?.querySelector('input[name="source_room"]');
const sourceRoomRow = [...document.querySelectorAll("[data-transfer-room-row]")].find(
  row => row.dataset.roomId === sourceRoomInput?.value,
);
const sourceRoomNumber = sourceRoomRow?.dataset.roomNumber || "";
let rightDragActive = false;
let rightDragPending = false;
let rightDragStart = null;
let rightDragTarget = null;
let rightDragPointerId = null;
let dragSourceLabel = null;
let suppressNextContextMenu = false;

function clearRightDragPreview() {
  document.querySelectorAll(".transfer-calendar tr.is-drag-target").forEach(row => row.classList.remove("is-drag-target"));
  dragSourceLabel?.remove();
  dragSourceLabel = null;
  rightDragTarget = null;
}

function showRightDragTarget(row) {
  clearRightDragPreview();
  if (!rightDragActive || !row || row === sourceRoomRow || row.dataset.available !== "true") return;
  rightDragTarget = row;
  row.classList.add("is-drag-target");
  const numberCell = row.querySelector(".transfer-room-number");
  if (numberCell) {
    dragSourceLabel = document.createElement("strong");
    dragSourceLabel.className = "transfer-drag-source-label";
    dragSourceLabel.textContent = "Kaynak oda: " + sourceRoomNumber;
    numberCell.append(dragSourceLabel);
  }
}

if (sourceRoomRow && transferForm && targetInput) {
  sourceRoomRow.classList.add("is-source-room");

  sourceRoomRow.addEventListener("pointerdown", event => {
    if (event.pointerType !== "mouse" || event.button !== 2) return;
    rightDragPending = true;
    rightDragActive = false;
    rightDragStart = {x: event.clientX, y: event.clientY};
    rightDragPointerId = event.pointerId;
  });

  document.addEventListener("pointermove", event => {
    if (event.pointerId !== rightDragPointerId) return;
    if (rightDragPending && rightDragStart) {
      const distance = Math.hypot(event.clientX - rightDragStart.x, event.clientY - rightDragStart.y);
      if (distance < 7) return;
      rightDragPending = false;
      rightDragActive = true;
      sourceRoomRow.classList.add("is-right-dragging");
    }
    if (!rightDragActive) return;
    event.preventDefault();
    const row = document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-transfer-room-row]");
    showRightDragTarget(row);
  }, {capture: true, passive: false});

  document.addEventListener("pointerup", event => {
    if (event.pointerId !== rightDragPointerId) return;

    // Eşik aşılmadıysa bu normal bir sağ tıktır; oda menüsü engellenmez.
    if (rightDragPending && !rightDragActive) {
      rightDragPending = false;
      rightDragStart = null;
      rightDragPointerId = null;
      return;
    }
    if (!rightDragActive) return;

    event.preventDefault();
    // Son konumu pointermove beklemeden yeniden oku; hızlı bırakmalarda hedef kaçmasın.
    const releasedRow = document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-transfer-room-row]");
    const target = releasedRow || rightDragTarget;

    rightDragActive = false;
    rightDragPending = false;
    rightDragStart = null;
    rightDragPointerId = null;
    sourceRoomRow.classList.remove("is-right-dragging");

    if (!target || target === sourceRoomRow || target.dataset.available !== "true") {
      clearRightDragPreview();
      status.textContent = "Bu oda konaklamanın tamamında müsait değil veya transfer için uygun değil.";
      return;
    }

    selectTargetRow(target);
    suppressNextContextMenu = true;
    window.setTimeout(() => { suppressNextContextMenu = false; }, 700);
    clearRightDragPreview();
    // Var olan onay penceresi ve sunucu tarafındaki tüm kontroller korunur.
    if (!transferButton?.disabled) transferForm.requestSubmit();
  }, {capture: true});

  document.addEventListener("pointercancel", event => {
    if (event.pointerId !== rightDragPointerId) return;
    rightDragActive = false;
    rightDragPending = false;
    rightDragStart = null;
    rightDragPointerId = null;
    sourceRoomRow.classList.remove("is-right-dragging");
    clearRightDragPreview();
  }, {capture: true});

  document.addEventListener("contextmenu", event => {
    if (suppressNextContextMenu || rightDragActive || sourceRoomRow.classList.contains("is-right-dragging")) {
      event.preventDefault();
      suppressNextContextMenu = false;
    }
  }, {capture: true});
}

// Mobilde sağ tuş/drag yok: hedef odaya dokun, sonra Transfer Et'e bas.
if (window.matchMedia?.("(pointer: coarse)").matches && status) {
  status.textContent = "Mobil kullanım: Hedef odaya dokunun, ardından Transfer Et düğmesine basın.";
}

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
  if (transferButton) syncTransferButtons(true);
};
// Satır seçildiğinde, konaklamanın tamamında müsaitse doğrudan hedef oda olarak belirlenir.
const selectTargetRow = row => {
  selectRow(row);
  document.querySelector(".transfer-calendar .is-selected")?.classList.remove("is-selected");
  document.querySelector(".transfer-calendar tr.is-target-room")?.classList.remove("is-target-room");

  const sourceRoomId = document.querySelector("#room-transfer-form input[name='source_room']")?.value;
  const isSource = row?.dataset.roomId === sourceRoomId;
  const canTransfer = row?.dataset.available === "true" && !isSource;

  if (!canTransfer) {
    if (targetInput) targetInput.value = "";
    if (transferButton) transferButton.disabled = true;
    status.textContent = isSource
      ? "Mevcut oda hedef oda olarak seçilemez."
      : "Bu oda konaklamanın tamamında müsait değil veya transfer için uygun değil.";
    return;
  }

  row.classList.add("is-target-room");
  targetInput.value = row.dataset.roomId;
  syncTransferButtons(false);
  status.textContent = `Hedef oda seçildi: ${row.dataset.roomNumber}. Transfer Et düğmesine basabilirsiniz.`;
};

// Satırın Tip, Oda, Kişi veya tarih hücresine tıklamak aynı hedef oda seçimini yapar.
document.querySelectorAll("[data-transfer-room-row]").forEach(row => {
  row.addEventListener("click", event => {
    if (event.target.closest("button, a, input, select, form")) return;
    if (guestTransferMode) {
      if (event.target.closest("[data-transfer-cell]")) return;
      const preferredDate = dateInput?.value || "";
      const eligibleCells = [...row.querySelectorAll("[data-transfer-cell]")].filter(cell =>
        cell.dataset.guestTransferTarget === "true" &&
        cell.dataset.stayDate === "true"
      );
      const targetCell = eligibleCells.find(cell => cell.dataset.date === preferredDate) || eligibleCells[0];
      if (targetCell) targetCell.click();
      else {
        clearTarget();
        status.textContent = "Bu odada kişi transferi için uygun bir tarih bulunamadı.";
      }
      return;
    }
    selectTargetRow(row);
  });

  // Tek/çift tıklama aynı hedef seçimini kullanır; çift tıklama onay penceresini açar.
  row.addEventListener("dblclick", event => {
    if (event.target.closest("button, a, input, select, form")) return;
    if (guestTransferMode) {
      const clickedCell = event.target.closest("[data-transfer-cell]");
      const preferredDate = dateInput?.value || "";
      const eligibleCells = [...row.querySelectorAll("[data-transfer-cell]")].filter(cell =>
        cell.dataset.guestTransferTarget === "true" && cell.dataset.stayDate === "true"
      );
      const targetCell = clickedCell && eligibleCells.includes(clickedCell)
        ? clickedCell
        : (eligibleCells.find(cell => cell.dataset.date === preferredDate) || eligibleCells[0]);
      if (!targetCell) {
        clearTarget();
        status.textContent = "Bu odada kişi transferi için uygun bir tarih bulunamadı.";
        return;
      }
      targetCell.click();
    } else {
      selectTargetRow(row);
    }
    if (!transferButton?.disabled) transferForm?.requestSubmit();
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
 if(window.matchMedia?.("(pointer: coarse)").matches){
  let timer=null,origin=null;
  const cancel=()=>{if(timer)window.clearTimeout(timer);timer=null};
  cell.addEventListener("pointerdown",e=>{if(e.pointerType!=="touch")return;origin={x:e.clientX,y:e.clientY};cancel();timer=window.setTimeout(()=>{cell.dispatchEvent(new MouseEvent("contextmenu",{bubbles:true,cancelable:true,clientX:origin.x,clientY:origin.y}));timer=null},550)});
  cell.addEventListener("pointermove",e=>{if(!origin||Math.hypot(e.clientX-origin.x,e.clientY-origin.y)>12)cancel()});
  ["pointerup","pointercancel","pointerleave"].forEach(t=>cell.addEventListener(t,cancel));
 }
  cell.addEventListener("click", () => {
    const row = cell.closest("[data-transfer-room-row]");
    const sameRoom = row?.classList.contains("is-source-room");
    selectRow(row);
    const unavailable = row?.dataset.available !== "true" || cell.dataset.stayDate !== "true" ||
      (guestTransferMode ? cell.dataset.guestTransferTarget !== "true" : cell.dataset.occupied === "true") ||
      (!guestTransferMode && cell.dataset.locked === "true");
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
    if (transferDateInput) transferDateInput.value = cell.dataset.date;
    syncTransferButtons(false);
    if (guestTransferMode) {
      const confirmationMessage = document.querySelector("[data-transfer-confirm-message]");
      if (confirmationMessage) {
        const guestName = document.querySelector(".transfer-room-caption strong:nth-child(2)")?.textContent.replace(/^Kişi:\s*/, "").trim() || "Seçilen misafir";
        confirmationMessage.textContent = `${guestName}, ${row.dataset.roomNumber} numaralı odaya transfer edilecektir. Onaylıyor musunuz?`;
      }
    }
    status.textContent = `Hedef oda seçildi: ${row.dataset.roomNumber}. Transfer için Transfer Et düğmesine basın.`;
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

    createLink.hidden = false;
    openLink.hidden = !occupied;
    if (occupied) openLink.href = cell.dataset.reservationUrl;
    lockForm.hidden = !occupied;
    lockForm.elements.room.value = roomId;
    lockForm.elements.reservation.value = reservationId;
    lockForm.elements.stay_date.value = day;
    lockForm.querySelector("[data-lock-room]").disabled = !occupied || locked;
    lockForm.querySelector("[data-unlock-room]").disabled = !occupied || !locked;

    const createUrl = new URL(createLink.href, window.location.href);
    createUrl.searchParams.set("block_room", roomId);
    createUrl.searchParams.set("block_date", day);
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
