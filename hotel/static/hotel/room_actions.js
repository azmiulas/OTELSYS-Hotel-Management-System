window.addEventListener("message", event => {
  if (event.data?.type !== "otelsys-walkin-close") return;
  const dialog = document.querySelector("[data-walkin-popup]");
  if (!dialog?.open) return;
  dialog.close();
  const frame = dialog.querySelector("iframe");
  if (frame) frame.src = "about:blank";
});
const roomMenus = () => document.querySelectorAll(".room-actions");
const menuPanel = menu => menu?.querySelector(".room-actions-menu");
function closeRoomMenu(menu) {
  if (!menu) return;
  menu.open = false;
  const submenu = menuPanel(menu)?.querySelector("[data-room-status-submenu]");
  if (submenu) submenu.open = false;
}
const roomSelectionStatus = document.querySelector("[data-room-selection-status]");
const roomBlockDialog = document.querySelector("[data-room-block-dialog]");

// Close the Gün Sayısı dialog from its title-bar X (capture phase avoids
// interference from the draggable title bar or form-level click handlers).
document.addEventListener("click", event => {
  const closeButton = event.target instanceof Element
    ? event.target.closest("[data-room-block-close]")
    : null;
  if (!closeButton) return;
  const dialog = closeButton.closest("[data-room-block-dialog]");
  if (!dialog || !dialog.open) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  dialog.close();
}, true);

const roomBlockForm = roomBlockDialog?.querySelector("[data-room-block-form]");
const roomBlockError = roomBlockDialog?.querySelector("[data-room-block-error]");
let lastTouchCard = null;

let touchTapTimer = null;

// Odalar ekranında sol fare tuşuyla oda transferi.
const roomTransferDropForm = document.querySelector("[data-room-transfer-drop-form]");
const roomTransferSourceInput = roomTransferDropForm?.querySelector('input[name="source_room"]');
const roomTransferTargetInput = roomTransferDropForm?.querySelector('input[name="target_room"]');
const roomTransferTypeConfirmInput = roomTransferDropForm?.querySelector('input[name="confirm_room_type"]');
const roomTransferTypeDialog = document.querySelector("[data-room-transfer-type-dialog]");
const roomTransferTypeMessage = roomTransferTypeDialog?.querySelector("[data-room-transfer-type-message]");
const roomTransferTypeYes = roomTransferTypeDialog?.querySelector("[data-room-transfer-type-yes]");
const roomTransferTypeNo = roomTransferTypeDialog?.querySelector("[data-room-transfer-type-no]");
let roomDragPending = false;
let roomDragActive = false;
let roomDragPointerType = "mouse";
let roomTouchHoldTimer = null;
let roomDragStart = null;
let roomDragSource = null;
let roomDragTarget = null;
let roomDragLabel = null;
let roomDocumentGhost = null;
let pendingRoomTransfer = null;
let roomTransferConfirmStage = "type";

let roomAutoScrollFrame = 0;
let roomAutoScrollLastTime = 0;
let roomTouchX = 0;
let roomTouchY = 0;
const ROOM_AUTO_SCROLL_EDGE = 82;
const ROOM_AUTO_SCROLL_MAX = 17;

function stopRoomAutoScroll() {
  if (roomAutoScrollFrame) cancelAnimationFrame(roomAutoScrollFrame);
  roomAutoScrollFrame = 0;
  roomAutoScrollLastTime = 0;
}

function roomAutoScrollStep(time) {
  roomAutoScrollFrame = 0;
  if (roomDragPointerType !== "touch" || !roomDragActive || !roomDragSource) return;
  const elapsed = roomAutoScrollLastTime ? Math.min(32, time - roomAutoScrollLastTime) : 16;
  roomAutoScrollLastTime = time;
  const height = window.innerHeight;
  let direction = 0;
  let intensity = 0;

  if (roomTouchY < ROOM_AUTO_SCROLL_EDGE) {
    direction = -1;
    intensity = Math.min(1, (ROOM_AUTO_SCROLL_EDGE - roomTouchY) / ROOM_AUTO_SCROLL_EDGE);
  } else if (roomTouchY > height - ROOM_AUTO_SCROLL_EDGE) {
    direction = 1;
    intensity = Math.min(1, (roomTouchY - (height - ROOM_AUTO_SCROLL_EDGE)) / ROOM_AUTO_SCROLL_EDGE);
  }

  if (direction) {
    const before = window.scrollY;
    window.scrollBy(0, direction * Math.max(2, ROOM_AUTO_SCROLL_MAX * intensity) * elapsed / 16);
    if (window.scrollY !== before) updateRoomDragTarget(roomTouchX, roomTouchY);
  }
  roomAutoScrollFrame = requestAnimationFrame(roomAutoScrollStep);
}

function scheduleRoomAutoScroll(x, y) {
  roomTouchX = x;
  roomTouchY = y;
  if (roomDragActive && !roomAutoScrollFrame) {
    roomAutoScrollFrame = requestAnimationFrame(roomAutoScrollStep);
  }
}

document.addEventListener("dragstart", event => {
  const card = event.target instanceof Element ? event.target.closest(".room-card") : null;
  if (card?.closest(".room-card-wrap")?.dataset.transferUrl) event.preventDefault();
}, true);

function clearRoomDragPreview() {
  document.querySelectorAll(".room-card-wrap.is-transfer-drop-target")
    .forEach(room => room.classList.remove("is-transfer-drop-target"));
  roomDragLabel?.remove();
  roomDragLabel = null;
  roomDocumentGhost?.remove();
  roomDocumentGhost = null;
  roomDragTarget = null;
}

function createRoomDocumentGhost() {
  const sourceDocument = roomDragSource?.querySelector(".room-folder-document");
  if (!sourceDocument) return;
  const rect = sourceDocument.getBoundingClientRect();
  roomDocumentGhost = sourceDocument.cloneNode(true);
  roomDocumentGhost.classList.add("room-transfer-document-ghost");
  roomDocumentGhost.removeAttribute("aria-hidden");
  const sourceNumber = document.createElement("span");
  sourceNumber.className = "room-transfer-document-number";
  sourceNumber.textContent = roomDragSource.dataset.roomNumber || "";
  roomDocumentGhost.prepend(sourceNumber);
  roomDocumentGhost.style.width = `${rect.width}px`;
  roomDocumentGhost.style.height = `${rect.height}px`;
  roomDocumentGhost.style.left = `${rect.left}px`;
  roomDocumentGhost.style.top = `${rect.top}px`;
  document.body.append(roomDocumentGhost);
}

function moveRoomDocumentGhost(x, y) {
  if (!roomDocumentGhost) return;
  const width = roomDocumentGhost.offsetWidth;
  const height = roomDocumentGhost.offsetHeight;
  roomDocumentGhost.style.left = `${x - width / 2}px`;
  roomDocumentGhost.style.top = `${y - height / 2}px`;
}

function submitRoomTransfer(source, target, confirmDifferentType = false) {
  roomTransferDropForm.action = source.dataset.transferUrl;
  roomTransferSourceInput.value = source.dataset.roomId;
  roomTransferTargetInput.value = target.dataset.roomId;
  roomTransferTypeConfirmInput.value = confirmDifferentType ? "yes" : "";
  roomTransferDropForm.requestSubmit();
}

roomTransferTypeYes?.addEventListener("click", () => {
  if (!pendingRoomTransfer) return;
  if (roomTransferConfirmStage === "type") {
    roomTransferConfirmStage = "transfer";
    const title = roomTransferTypeDialog.querySelector("#room-transfer-type-title");
    const followup = roomTransferTypeDialog.querySelector("[data-room-transfer-type-message]")?.nextElementSibling;
    if (title) title.textContent = "Onay Ekranı";
    if (roomTransferTypeMessage) {
      roomTransferTypeMessage.textContent = "Oda transfer edilecektir. Onaylıyor musunuz?";
    }
    if (followup) followup.hidden = true;
    roomTransferTypeYes.focus();
    return;
  }
  const {source, target} = pendingRoomTransfer;
  pendingRoomTransfer = null;
  roomTransferConfirmStage = "type";
  roomTransferTypeDialog.close();
  submitRoomTransfer(source, target, true);
});
roomTransferTypeNo?.addEventListener("click", () => {
  pendingRoomTransfer = null;
  roomTransferConfirmStage = "type";
  const title = roomTransferTypeDialog.querySelector("#room-transfer-type-title");
  const followup = roomTransferTypeDialog.querySelector("[data-room-transfer-type-message]")?.nextElementSibling;
  if (title) title.textContent = "Oda tipleri farklı";
  if (followup) followup.hidden = false;
  roomTransferTypeDialog.close();
});

function activateRoomDrag() {
  if (!roomDragPending || !roomDragSource) return;
  roomDragActive = true;
  roomDragPending = false;
  roomDragSource.classList.add("is-room-transfer-dragging");
  createRoomDocumentGhost();
  roomMenus().forEach(closeRoomMenu);
  document.querySelectorAll(".room-info").forEach(info => { info.hidden = true; });
}

function updateRoomDragTarget(x, y) {
  moveRoomDocumentGhost(x, y);
  const hit = document.elementFromPoint(x, y);
  const target = hit instanceof Element ? hit.closest(".room-card-wrap") : null;
  document.querySelectorAll(".room-card-wrap.is-transfer-drop-target")
    .forEach(room => room.classList.remove("is-transfer-drop-target"));
  roomDragTarget = null;
  if (target && target !== roomDragSource) {
    roomDragTarget = target;
    target.classList.add("is-transfer-drop-target");
  }
}

function finishRoomDrag(x, y) {
  clearTimeout(roomTouchHoldTimer);
  stopRoomAutoScroll();
  if (roomDragPending && !roomDragActive) {
    roomDragPending = false;
    roomDragStart = null;
    roomDragSource = null;
    return;
  }
  const hit = document.elementFromPoint(x, y);
  const releasedTarget = hit instanceof Element ? hit.closest(".room-card-wrap") : null;
  const source = roomDragSource;
  const target = releasedTarget && releasedTarget !== source ? releasedTarget : roomDragTarget;
  const wasDragging = roomDragActive;
  roomDragPending = false;
  roomDragActive = false;
  roomDragStart = null;
  source?.classList.remove("is-room-transfer-dragging");
  clearRoomDragPreview();
  roomDragSource = null;
  if (source && wasDragging) {
    source.dataset.suppressTransferClick = "1";
    window.setTimeout(() => { source.dataset.suppressTransferClick = "0"; }, 500);
  }
  if (!source || !target || target === source) return;
  const sourceType = (source.dataset.roomType || "").trim();
  const targetType = (target.dataset.roomType || "").trim();
  if (sourceType.toLocaleLowerCase("tr") !== targetType.toLocaleLowerCase("tr")) {
    pendingRoomTransfer = {source, target};
    roomTransferConfirmStage = "type";
    const title = roomTransferTypeDialog.querySelector("#room-transfer-type-title");
    const followup = roomTransferTypeMessage?.nextElementSibling;
    if (title) title.textContent = "Oda tipleri farklı";
    if (followup) followup.hidden = false;
    roomTransferTypeMessage.textContent =
      source.dataset.roomNumber + " numaralı oda (" + sourceType + ") ile " +
      target.dataset.roomNumber + " numaralı oda (" + targetType + ") farklı oda tipinde.";
    roomTransferTypeDialog.showModal();
    roomTransferTypeNo?.focus();
    return;
  }
  if (!window.confirm("Oda transfer edilecektir. Onaylıyor musunuz?")) return;
  submitRoomTransfer(source, target, false);
}

// Mouse: klasik sürükle-bırak.
document.addEventListener("pointerdown", event => {
  if (event.pointerType === "touch" || event.button !== 0 || !roomTransferDropForm) return;
  const card = event.target instanceof Element ? event.target.closest(".room-card") : null;
  const source = card?.closest(".room-card-wrap");
  if (!source?.dataset.transferUrl) return;
  roomDragPending = true;
  roomDragActive = false;
  roomDragPointerType = "mouse";
  roomDragStart = {x: event.clientX, y: event.clientY};
  roomDragSource = source;
}, true);

document.addEventListener("pointermove", event => {
  if (event.pointerType === "touch" || (!roomDragPending && !roomDragActive)) return;
  if (!roomDragActive) {
    if (!roomDragStart) return;
    if (Math.hypot(event.clientX - roomDragStart.x, event.clientY - roomDragStart.y) < 8) return;
    activateRoomDrag();
    event.preventDefault();
  }
  updateRoomDragTarget(event.clientX, event.clientY);
}, {capture: true, passive: false});

document.addEventListener("pointerup", event => {
  if (event.pointerType === "touch" || event.button !== 0 || (!roomDragPending && !roomDragActive)) return;
  finishRoomDrag(event.clientX, event.clientY);
}, true);

// Touch: sayfa kaydırması uzun basma başlamadan önce serbesttir.
// Uzun basma başladıktan sonra touchmove engellenerek gerçek sürükle-bırak yapılır.
document.addEventListener("touchstart", event => {
  if (!roomTransferDropForm || event.touches.length !== 1) return;
  const touch = event.touches[0];
  const card = event.target instanceof Element ? event.target.closest(".room-card") : null;
  const source = card?.closest(".room-card-wrap");
  if (!source?.dataset.transferUrl) return;
  roomDragPending = true;
  roomDragActive = false;
  roomDragPointerType = "touch";
  roomDragStart = {x: touch.clientX, y: touch.clientY};
  roomDragSource = source;
  clearTimeout(roomTouchHoldTimer);
  roomTouchHoldTimer = window.setTimeout(activateRoomDrag, 380);
}, {capture: true, passive: true});

document.addEventListener("touchmove", event => {
  if (roomDragPointerType !== "touch" || (!roomDragPending && !roomDragActive) || event.touches.length !== 1) return;
  const touch = event.touches[0];
  if (!roomDragActive) {
    if (!roomDragStart || Math.hypot(touch.clientX - roomDragStart.x, touch.clientY - roomDragStart.y) > 10) {
      clearTimeout(roomTouchHoldTimer);
      roomDragPending = false;
      roomDragStart = null;
      roomDragSource = null;
    }
    return;
  }
  event.preventDefault();
  scheduleRoomAutoScroll(touch.clientX, touch.clientY);
  updateRoomDragTarget(touch.clientX, touch.clientY);
}, {capture: true, passive: false});

document.addEventListener("touchend", event => {
  if (roomDragPointerType !== "touch" || (!roomDragPending && !roomDragActive)) return;
  const touch = event.changedTouches[0];
  finishRoomDrag(touch.clientX, touch.clientY);
  roomDragPointerType = "mouse";
}, true);

document.addEventListener("touchcancel", () => {
  if (roomDragPointerType !== "touch") return;
  clearTimeout(roomTouchHoldTimer);
  stopRoomAutoScroll();
  roomDragPending = false;
  roomDragActive = false;
  roomDragStart = null;
  roomDragSource?.classList.remove("is-room-transfer-dragging");
  roomDragSource = null;
  roomDragPointerType = "mouse";
  clearRoomDragPreview();
}, true);

document.addEventListener("pointercancel", event => {
  if (event.pointerType === "touch") return;
  clearTimeout(roomTouchHoldTimer);
  roomDragPending = false;
  roomDragActive = false;
  roomDragStart = null;
  roomDragSource?.classList.remove("is-room-transfer-dragging");
  roomDragSource = null;
  clearRoomDragPreview();
}, true);

if (roomBlockDialog) {
  let roomBlockSubmitting = false;
  window.makeDialogDraggable?.(
    roomBlockDialog, roomBlockDialog.querySelector("[data-room-block-drag-handle]"),
  );
  roomBlockDialog.addEventListener("cancel", event => {
    if (roomBlockSubmitting) event.preventDefault();
  });
  roomBlockDialog.querySelector("[data-room-block-cancel]").addEventListener("click", () => {
    roomBlockDialog.close();
  });
  // Delegate this action so it also works after the room grid is refreshed.
  document.addEventListener("click", event => {
    const button = event.target instanceof Element
      ? event.target.closest("[data-room-block-launch]")
      : null;
    if (!button) return;
    event.preventDefault();
    const ownerMenu = [...roomMenus()].find(menu => menuPanel(menu)?.contains(button));
    if (ownerMenu) closeRoomMenu(ownerMenu);
    roomBlockForm.dataset.blockUrl = button.dataset.blockUrl;
    roomBlockError.hidden = true;
    roomBlockDialog.showModal();
    const nights = roomBlockForm.querySelector("[data-room-block-nights]");
    nights.focus();
    nights.select();
  });
  roomBlockForm.addEventListener("submit", async event => {
    event.preventDefault();
    const nights = roomBlockForm.querySelector("[data-room-block-nights]");
    if (!nights.reportValidity()) return;
    roomBlockError.hidden = true;
    const submit = roomBlockForm.querySelector('[type="submit"]');
    const cancel = roomBlockForm.querySelector("[data-room-block-cancel]");
    roomBlockSubmitting = true;
    submit.disabled = true;
    cancel.disabled = true;
    // Open the new reservation tab within the user's submit gesture so the
    // browser does not block it after the asynchronous availability check.
    const reservationTab = window.open("about:blank", "_blank");
    try {
      const response = await fetch(roomBlockForm.dataset.blockUrl, {
        method: "POST",
        body: new FormData(roomBlockForm),
        headers: {Accept: "application/json"},
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || `Check-in failed: ${response.status}`);
      roomBlockSubmitting = false;
      roomBlockDialog.close();
      if (reservationTab) {
        reservationTab.location.href = payload.redirect_url;
      } else {
        window.location.assign(payload.redirect_url);
      }
    } catch (error) {
      reservationTab?.close();
      roomBlockError.textContent = error.message;
      roomBlockError.hidden = false;
    } finally {
      roomBlockSubmitting = false;
      submit.disabled = false;
      cancel.disabled = false;
    }
  });
}


// Double-click opens every room workflow in a separate browser tab.
// Keep the modal query off check-in URLs so the new tab receives a full page.
function openRoomOnDoubleClick(card) {
  const room = card?.closest(".room-card-wrap");
  if (!room) return;
  if (card.dataset.workOrderRoomOpen === "" && card.dataset.roomOpenUrl) {
    window.open(card.dataset.roomOpenUrl, "_blank", "noopener");
    return;
  }

  // An in-house room opens its own room folio, never the reservation editor.
  const folioUrl = room.dataset.folioUrl;
  if (folioUrl) {
    window.open(folioUrl, "_blank", "noopener");
    return;
  }

  const checkInUrl = room.dataset.checkInUrl;
  if (checkInUrl) {
    const standaloneCheckInUrl = checkInUrl
      .replace(/([?&])modal=1(&?)/, (match, prefix, suffix) => {
        if (prefix === "?" && suffix) return "?";
        if (prefix === "&" && suffix) return "&";
        return "";
      })
      .replace(/[?&]$/, "");
    window.open(standaloneCheckInUrl, "_blank", "noopener");
    return;
  }

  const reservationUrl = room.dataset.reservationUrl;
  if (reservationUrl) {
    if (reservationUrl.includes("/reservations/new") || reservationUrl.includes("reservation_create")) {
      openWalkInPopup(reservationUrl);
    } else {
      window.open(reservationUrl, "_blank", "noopener");
    }
  }
}

document.addEventListener("click", event => {
  const button = event.target instanceof Element ? event.target.closest("[data-walkin-open]") : null;
  if (!button) return;
  event.preventDefault();
  const menu = button.closest(".room-actions");
  if (menu) closeRoomMenu(menu);
  openWalkInPopup(button.dataset.walkinUrl);
});

function openWalkInPopup(url) {
  let dialog = document.querySelector("[data-walkin-popup]");
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.className = "walkin-popup-dialog";
    dialog.dataset.walkinPopup = "";
    dialog.innerHTML = `
      <div class="walkin-popup-frame">
        <iframe title="Walk-in ekranı" data-walkin-popup-frame></iframe>
      </div>`;
    document.body.append(dialog);
    dialog.addEventListener("click", event => {
      if (event.target === dialog) {
        dialog.close();
        dialog.querySelector("iframe").src = "about:blank";
      }
    });
    dialog.addEventListener("close", () => {
      dialog.querySelector("iframe").src = "about:blank";
    });
  }
  const frame = dialog.querySelector("iframe");
  frame.src = url;
  dialog.showModal();
}

function animateRoomFile(card) {
  const file = card.querySelector(".room-folder-document") || card.querySelector(".room-folder-face");
  if (!file || typeof file.animate !== "function") return;
  file.animate(
    [{transform: "translateY(8px)", opacity: 0.72}, {transform: "translateY(-5px)", opacity: 1}],
    {duration: 230, easing: "ease-out"}
  );
}

function selectRoom(card) {
  document.querySelectorAll(".room-card.is-selected").forEach(selected => selected.classList.remove("is-selected"));
  card.classList.add("is-selected");
  const roomWrap = card.closest(".room-card-wrap");
  const postingShortcut = document.querySelector("[data-posting-shortcut]");
  if (postingShortcut) {
    const postingLink = roomWrap.querySelector("[data-room-posting]");
    postingShortcut.disabled = !postingLink;
    postingShortcut.title = postingLink ? "" : postingShortcut.dataset.unavailableTitle;
  }
  const paymentShortcut = document.querySelector("[data-payment-shortcut]");
  if (paymentShortcut) {
    const paymentLink = roomWrap.querySelector("[data-room-payment]");
    if (paymentLink) {
      paymentShortcut.href = paymentLink.href;
      paymentShortcut.removeAttribute("aria-disabled");
      paymentShortcut.removeAttribute("tabindex");
      paymentShortcut.setAttribute("data-payment-modal", "");
      paymentShortcut.dataset.modalTitle = paymentLink.dataset.modalTitle || "Ödeme penceresi";
      paymentShortcut.title = "";
    } else {
      paymentShortcut.href = "#";
      paymentShortcut.setAttribute("aria-disabled", "true");
      paymentShortcut.tabIndex = -1;
      paymentShortcut.removeAttribute("data-payment-modal");
      paymentShortcut.title = paymentShortcut.dataset.unavailableTitle;
    }
  }
  roomSelectionStatus.textContent = roomSelectionStatus.dataset.message.replace("{number}", card.querySelector(".room-card-top strong").textContent);
}

function selectReservationRooms(room) {
  const reservationId = room?.dataset.reservationId;
  if (!reservationId) return;
  const matchingRooms = [...document.querySelectorAll(".room-card-wrap")]
    .filter(candidate => candidate.dataset.reservationId === reservationId);
  const cards = matchingRooms.map(candidate => candidate.querySelector(".room-card")).filter(Boolean);
  if (!cards.length) return;
  // Keep the clicked room as the active operational context, while extending
  // the existing gray selection to every room in the same reservation.
  selectRoom(room.querySelector(".room-card") || cards[0]);
  cards.forEach(card => card.classList.add("is-selected"));
  roomSelectionStatus.textContent = (roomSelectionStatus.dataset.groupMessage || "Rezervasyondaki {number} oda seçildi.")
    .replace("{number}", String(cards.length));
}

function positionStatusSubmenu(submenu) {
  if (!submenu) return;
  const form = submenu.querySelector("[data-room-status-options]");
  const summary = submenu.querySelector("summary");
  if (!submenu.open || !form) return;
  form.hidden = false;
  const trigger = summary.getBoundingClientRect();
  const panel = form.getBoundingClientRect();
  const roomMenu = submenu.closest(".room-actions-menu").getBoundingClientRect();
  const canOpenRight = roomMenu.right + panel.width <= window.innerWidth;
  const left = canOpenRight
    ? roomMenu.right
    : roomMenu.left >= panel.width
      ? roomMenu.left - panel.width
      : window.innerWidth - panel.width - 4;
  form.style.left = `${Math.max(4, left)}px`;
  form.style.top = `${Math.max(4, Math.min(trigger.top, window.innerHeight - panel.height - 4))}px`;
}

function positionMenu(menu) {
  const panel = menuPanel(menu);
  const wrap = menu._roomWrap || menu.closest(".room-card-wrap");
  if (!panel || !wrap) return;
  const room = wrap.getBoundingClientRect();
  const gap = 8;
  const margin = 8;
  panel.style.position = "fixed";
  const box = panel.getBoundingClientRect();
  const leftSpace = room.left - gap - margin;
  const rightSpace = window.innerWidth - room.right - gap - margin;

  // Place the menu outside the room card: right-side rooms open left,
  // left-side rooms open right; central rooms use whichever side has more room.
  const openRight = rightSpace >= leftSpace;
  const preferredLeft = openRight
    ? room.right + gap
    : room.left - box.width - gap;
  const left = Math.max(margin, Math.min(preferredLeft, window.innerWidth - box.width - margin));
  const top = Math.max(margin, Math.min(room.top, window.innerHeight - box.height - margin));

  panel.style.left = `${left}px`;
  panel.style.top = `${top}px`;
}

function showRoomInfo(room) {
  const menu = room.querySelector(".room-actions");
  if (menu.open) return;
  const info = room.querySelector(".room-info");
  if (!info) return;
  const card = room.querySelector(".room-card").getBoundingClientRect();
  info.hidden = false;

  const gap = 8;
  const margin = 8;
  const isMobile = window.matchMedia("(max-width: 760px)").matches;
  // The fixed OTELSYS header is not part of the viewport's usable popup area.
  const headerBottom = isMobile
    ? (document.querySelector(".topbar")?.getBoundingClientRect().bottom || 0)
    : 0;
  const topLimit = Math.max(margin, headerBottom + (isMobile ? 8 : 0));
  if (isMobile && !info.classList.contains("room-info-empty")) {
    info.style.maxHeight = `${Math.max(120, window.innerHeight - topLimit - margin)}px`;
  } else {
    info.style.maxHeight = "";
  }

  // Measure after applying the mobile height limit, then keep the panel inside
  // the usable viewport instead of allowing it to cover the fixed header.
  const box = info.getBoundingClientRect();
  const placeLeft = card.left + card.width / 2 > window.innerWidth / 2;
  const placeAbove = card.top + card.height / 2 > (topLimit + window.innerHeight) / 2;

  const preferredLeft = placeLeft ? card.left - box.width - gap : card.right + gap;
  const alternateLeft = placeLeft ? card.right + gap : card.left - box.width - gap;
  const preferredTop = placeAbove ? card.top - box.height - gap : card.bottom + gap;
  const alternateTop = placeAbove ? card.bottom + gap : card.top - box.height - gap;

  const fitsHorizontally = (left) => left >= margin && left + box.width <= window.innerWidth - margin;
  const fitsVertically = (top) => top >= topLimit && top + box.height <= window.innerHeight - margin;
  const left = fitsHorizontally(preferredLeft) ? preferredLeft
    : fitsHorizontally(alternateLeft) ? alternateLeft
    : Math.max(margin, Math.min(preferredLeft, window.innerWidth - box.width - margin));
  const top = fitsVertically(preferredTop) ? preferredTop
    : fitsVertically(alternateTop) ? alternateTop
    : Math.max(topLimit, Math.min(preferredTop, window.innerHeight - box.height - margin));

  info.style.left = `${left}px`;
  info.style.top = `${top}px`;
}

window.addEventListener("resize", () => {
  roomMenus().forEach((menu) => {
    if (menu.open) {
      positionMenu(menu);
      positionStatusSubmenu(menuPanel(menu)?.querySelector("[data-room-status-submenu]"));
    }
  });
});
window.addEventListener("scroll", () => {
  roomMenus().forEach((menu) => {
    if (menu.open) {
      positionMenu(menu);
      positionStatusSubmenu(menuPanel(menu)?.querySelector("[data-room-status-submenu]"));
    }
  });
});

// Room activation is deliberately owned here in capture phase. Room cards are
// anchors, so this must run before any folio/walk-in click handler or navigation.
let lastRoomPointerType = "mouse";
let lastTouchPointerAt = 0;
document.addEventListener("pointerdown", event => {
  const now = Date.now();
  if (event.pointerType === "touch") {
    lastRoomPointerType = "touch";
    lastTouchPointerAt = now;
  } else if (now - lastTouchPointerAt > 900) {
    lastRoomPointerType = event.pointerType || "mouse";
  }
}, true);

document.addEventListener("click", event => {
  const card = event.target instanceof Element ? event.target.closest(".room-card") : null;
  if (!card) return;
  const room = card.closest(".room-card-wrap");
  if (!room) return;

  if (room.dataset.suppressTransferClick === "1") {
    event.preventDefault();
    event.stopImmediatePropagation();
    room.dataset.suppressTransferClick = "0";
    return;
  }

  // Never allow the room anchor's href or another click listener to activate
  // on a single click/tap.
  event.preventDefault();
  event.stopImmediatePropagation();
  selectRoom(card);
  document.querySelectorAll(".room-actions[open]").forEach(closeRoomMenu);

  const now = Date.now();
  const isTouch = lastRoomPointerType === "touch" || now - lastTouchPointerAt <= 900;
  if (isTouch) {
    // Mobile: one tap only selects the room and shows its blue reservation
    // information panel. A second tap on the same card opens the room workflow.
    if (lastTouchCard === card && touchTapTimer) {
      clearTimeout(touchTapTimer);
      touchTapTimer = null;
      lastTouchCard = null;
      openRoomOnDoubleClick(card);
      return;
    }
    clearTimeout(touchTapTimer);
    lastTouchCard = card;
    animateRoomFile(card);
    showRoomInfo(room);
    touchTapTimer = setTimeout(() => {
      touchTapTimer = null;
      lastTouchCard = null;
    }, 450);
    return;
  }

  // Mouse/trackpad: click one only animates; click two is handled by dblclick.
  animateRoomFile(card);
}, true);

document.addEventListener("dblclick", event => {
  const card = event.target instanceof Element ? event.target.closest(".room-card") : null;
  if (!card) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  // Touch browsers can synthesize a dblclick after taps. Touch activation is
  // handled exclusively by the two-tap timer above.
  if (Date.now() - lastTouchPointerAt > 900) openRoomOnDoubleClick(card);
}, true);

function initializeRoomCards(root = document) {
  root.querySelectorAll(".room-card-wrap").forEach((room) => {
  const card = room.querySelector(".room-card");
  const info = room.querySelector(".room-info");
  const menu = room.querySelector(".room-actions");
  const menuTrigger = menu.querySelector("summary");
  const statusSubmenu = room.querySelector("[data-room-status-submenu]");
  let touchClick = false;

  menu._roomWrap = room;
  function openMenu() {
    roomMenus().forEach((other) => {
      if (other !== menu) {
        closeRoomMenu(other);
        const otherWrap = other._roomWrap || other.closest(".room-card-wrap");
        const otherInfo = otherWrap?.querySelector(".room-info");
        if (otherInfo) otherInfo.hidden = true;
      }
    });
    document.querySelectorAll("[data-room-status-submenu]").forEach((submenu) => { submenu.open = false; });
    if (info) info.hidden = true;
    menu.open = true;
    positionMenu(menu);
  }

  menuTrigger.addEventListener("click", (event) => {
    event.preventDefault();
    clearTimeout(touchTapTimer);
    lastTouchCard = null;
    selectRoom(card);
    if (menu.open) {
      closeRoomMenu(menu);
      if (statusSubmenu) statusSubmenu.open = false;
    } else {
      openMenu();
    }
  });

  if (statusSubmenu) {
    statusSubmenu.addEventListener("mouseenter", () => {
      statusSubmenu.open = true;
      positionStatusSubmenu(statusSubmenu);
    });
    statusSubmenu.addEventListener("mouseleave", () => {
      if (!statusSubmenu.contains(document.activeElement)) statusSubmenu.open = false;
    });
    statusSubmenu.addEventListener("toggle", () => positionStatusSubmenu(statusSubmenu));
  }

  card.addEventListener("pointerenter", (event) => {
    if (event.pointerType !== "touch") showRoomInfo(room);
  });
  card.addEventListener("pointerleave", (event) => {
    if (event.pointerType !== "touch" && info && !menu.open) info.hidden = true;
  });
  card.addEventListener("focus", (event) => {
    // Mobile browsers may restore focus to the last room card after a
    // navigation/refresh. Do not reopen the blue room-info popup for that
    // restored touch focus; keep focus details for keyboard/desktop users.
    const isTouchDevice = window.matchMedia("(hover: none), (pointer: coarse)").matches;
    if (!touchClick && !isTouchDevice && event.target === card) showRoomInfo(room);
  });
  card.addEventListener("blur", () => { if (info && !menu.open) info.hidden = true; });
  card.addEventListener("pointerdown", (event) => {
    touchClick = event.pointerType === "touch";
  });
  room.addEventListener("contextmenu", (event) => {
    event.preventDefault();
    if (!touchClick) openMenu();
  });
  card.addEventListener("keydown", (event) => {
    if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
      event.preventDefault();
      openMenu();
      menuPanel(menu)?.querySelector("a, button")?.focus();
    }
  });
  });
}

initializeRoomCards();
document.addEventListener("rooms:updated", (event) => initializeRoomCards(event.detail || document));

document.addEventListener("click", event => {
  const button = event.target instanceof Element
    ? event.target.closest("[data-select-reservation-rooms]")
    : null;
  if (!button) return;
  event.preventDefault();
  const room = button.closest(".room-card-wrap");
  selectReservationRooms(room);
  const menu = button.closest(".room-actions");
  if (menu) closeRoomMenu(menu);
});

// Dismiss an open room context menu as soon as the user interacts with
// the page outside that menu (including empty dashboard space).
function dismissRoomMenusOutside(event) {
  const target = event.target instanceof Element ? event.target : null;
  if (target?.closest(".room-actions")) return;
  roomMenus().forEach((menu) => {
    if (!menu.open) return;
    closeRoomMenu(menu);
    const wrap = menu._roomWrap || menu.closest(".room-card-wrap");
    const info = wrap?.querySelector(".room-info");
    if (info) info.hidden = true;
  });
}
document.addEventListener("pointerdown", dismissRoomMenusOutside, true);
document.addEventListener("contextmenu", dismissRoomMenusOutside, true);

document.addEventListener("click", (event) => {
  const unavailablePayment = event.target instanceof Element
    ? event.target.closest("[data-payment-shortcut][aria-disabled='true']")
    : null;
  if (unavailablePayment) {
    event.preventDefault();
    return;
  }
  if (lastTouchCard && !lastTouchCard.contains(event.target)) {
    clearTimeout(touchTapTimer);
    lastTouchCard = null;
  }
  roomMenus().forEach((menu) => {
    const panel = menuPanel(menu);
    if (!menu.contains(event.target) && !panel?.contains(event.target)) {
      const wrap = menu._roomWrap || menu.closest(".room-card-wrap");
      closeRoomMenu(menu);
      if (!wrap?.contains(event.target)) {
        const info = wrap?.querySelector(".room-info");
        if (info) info.hidden = true;
      }
    }
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    clearTimeout(touchTapTimer);
    lastTouchCard = null;
    roomMenus().forEach((menu) => {
      if (menu.open) {
        closeRoomMenu(menu);
        const trigger = menu.querySelector("summary");
        const card = (menu._roomWrap || menu.closest(".room-card-wrap"))?.querySelector(".room-card");
        (trigger.getClientRects().length ? trigger : card).focus();
      }
    });
    document.querySelectorAll(".room-info").forEach((info) => { info.hidden = true; });
  }
});
