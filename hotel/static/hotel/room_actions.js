const roomMenus = () => document.querySelectorAll(".room-actions");
const roomSelectionStatus = document.querySelector("[data-room-selection-status]");
const roomBlockDialog = document.querySelector("[data-room-block-dialog]");
const roomBlockForm = roomBlockDialog?.querySelector("[data-room-block-form]");
const roomBlockError = roomBlockDialog?.querySelector("[data-room-block-error]");
let lastTouchCard = null;
let lastTouchTime = 0;
let touchTapTimer = null;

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
    button.closest(".room-actions").open = false;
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
      window.location.assign(payload.redirect_url);
    } catch (error) {
      roomBlockError.textContent = error.message;
      roomBlockError.hidden = false;
    } finally {
      roomBlockSubmitting = false;
      submit.disabled = false;
      cancel.disabled = false;
    }
  });
}

function selectRoom(card) {
  document.querySelector(".room-card.is-selected")?.classList.remove("is-selected");
  card.classList.add("is-selected");
  const postingShortcut = document.querySelector("[data-posting-shortcut]");
  if (postingShortcut) {
    const postingLink = card.closest(".room-card-wrap").querySelector("[data-room-posting]");
    postingShortcut.disabled = !postingLink;
    postingShortcut.title = postingLink
      ? ""
      : postingShortcut.dataset.unavailableTitle;
  }
  roomSelectionStatus.textContent = roomSelectionStatus.dataset.message.replace("{number}", card.querySelector(".room-card-top strong").textContent);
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
  const panel = menu.querySelector(".room-actions-menu");
  const wrap = menu.closest(".room-card-wrap");
  const room = wrap.getBoundingClientRect();
  const gap = 8;
  const margin = 8;

  // Keep the room card completely visible: the menu must open beside it,
  // never fall back on top of the room when the preferred side is narrow.
  panel.style.position = "fixed";
  panel.style.maxHeight = "none";
  panel.style.overflow = "hidden";
  panel.style.setProperty("--room-menu-scale", "1");

  const rightSpace = Math.max(0, window.innerWidth - room.right - gap - margin);
  const leftSpace = Math.max(0, room.left - gap - margin);
  const openRight = rightSpace >= leftSpace;
  const sideSpace = openRight ? rightSpace : leftSpace;
  const menuWidth = Math.max(72, Math.min(260, sideSpace));
  panel.style.width = `${menuWidth}px`;
  panel.style.maxWidth = `${menuWidth}px`;

  const naturalHeight = panel.scrollHeight;
  const availableHeight = Math.max(120, window.innerHeight - margin * 2);
  const scale = Math.min(1, availableHeight / naturalHeight);
  panel.style.setProperty("--room-menu-scale", String(scale));
  const box = panel.getBoundingClientRect();
  const left = openRight ? room.right + gap : room.left - box.width - gap;
  panel.style.left = `${Math.max(margin, Math.min(left, window.innerWidth - box.width - margin))}px`;
  const top = room.top + box.height + margin <= window.innerHeight
    ? room.top
    : room.bottom - box.height >= margin
      ? room.bottom - box.height
      : Math.max(margin, Math.min(room.top, window.innerHeight - box.height - margin));
  panel.style.top = `${top}px`;
}

function showRoomInfo(room) {
  const menu = room.querySelector(".room-actions");
  if (menu.open) return;
  const info = room.querySelector(".room-info");
  if (!info) return;
  const card = room.querySelector(".room-card").getBoundingClientRect();
  info.hidden = false;

  // Measure the compact panel, then place it away from the room card.
  const box = info.getBoundingClientRect();
  const gap = 8;
  const margin = 8;
  const placeLeft = card.left + card.width / 2 > window.innerWidth / 2;
  const placeAbove = card.top + card.height / 2 > window.innerHeight / 2;

  const preferredLeft = placeLeft ? card.left - box.width - gap : card.right + gap;
  const alternateLeft = placeLeft ? card.right + gap : card.left - box.width - gap;
  const preferredTop = placeAbove ? card.top - box.height - gap : card.bottom + gap;
  const alternateTop = placeAbove ? card.bottom + gap : card.top - box.height - gap;

  const fitsHorizontally = (left) => left >= margin && left + box.width <= window.innerWidth - margin;
  const fitsVertically = (top) => top >= margin && top + box.height <= window.innerHeight - margin;
  const left = fitsHorizontally(preferredLeft) ? preferredLeft
    : fitsHorizontally(alternateLeft) ? alternateLeft
    : Math.max(margin, Math.min(preferredLeft, window.innerWidth - box.width - margin));
  const top = fitsVertically(preferredTop) ? preferredTop
    : fitsVertically(alternateTop) ? alternateTop
    : Math.max(margin, Math.min(preferredTop, window.innerHeight - box.height - margin));

  info.style.left = `${left}px`;
  info.style.top = `${top}px`;
}

window.addEventListener("resize", () => {
  roomMenus().forEach((menu) => {
    if (menu.open) {
      positionMenu(menu);
      positionStatusSubmenu(menu.querySelector("[data-room-status-submenu]"));
    }
  });
});
window.addEventListener("scroll", () => {
  roomMenus().forEach((menu) => {
    if (menu.open) {
      positionMenu(menu);
      positionStatusSubmenu(menu.querySelector("[data-room-status-submenu]"));
    }
  });
});

function initializeRoomCards(root = document) {
  root.querySelectorAll(".room-card-wrap").forEach((room) => {
  const card = room.querySelector(".room-card");
  const info = room.querySelector(".room-info");
  const menu = room.querySelector(".room-actions");
  const menuTrigger = menu.querySelector("summary");
  const statusSubmenu = room.querySelector("[data-room-status-submenu]");
  let touchClick = false;

  function openMenu() {
    roomMenus().forEach((other) => {
      if (other !== menu) {
        other.open = false;
        const otherInfo = other.closest(".room-card-wrap").querySelector(".room-info");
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
      menu.open = false;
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
  card.addEventListener("focus", () => {
    if (!touchClick) showRoomInfo(room);
  });
  card.addEventListener("blur", () => { if (info && !menu.open) info.hidden = true; });
  card.addEventListener("pointerdown", (event) => {
    touchClick = event.pointerType === "touch";
  });
  card.addEventListener("click", (event) => {
    if (event.detail === 0 || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    selectRoom(card);
    menu.open = false;
    if (touchClick) {
      const now = Date.now();
      clearTimeout(touchTapTimer);
      if (lastTouchCard === card && now - lastTouchTime <= 700) {
        lastTouchCard = null;
        if (card.hasAttribute("data-reservation-modal")) window.openReservationDialog(card);
        else window.location.assign(card.href);
      } else {
        lastTouchCard = card;
        lastTouchTime = now;
        showRoomInfo(room);
        touchTapTimer = setTimeout(() => {
          lastTouchCard = null;
        }, 700);
      }
      return;
    }
    showRoomInfo(room);
  });
  card.addEventListener("dblclick", (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (touchClick) return;
    if (card.hasAttribute("data-reservation-modal")) window.openReservationDialog(card);
    else window.open(card.href, "_blank", "noopener");
  });
  room.addEventListener("contextmenu", (event) => {
    event.preventDefault();
    if (!touchClick) openMenu();
  });
  card.addEventListener("keydown", (event) => {
    if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
      event.preventDefault();
      openMenu();
      menu.querySelector(".room-actions-menu a")?.focus();
    }
  });
  });
}

initializeRoomCards();
document.addEventListener("rooms:updated", (event) => initializeRoomCards(event.detail || document));

document.addEventListener("click", (event) => {
  if (lastTouchCard && !lastTouchCard.contains(event.target)) {
    clearTimeout(touchTapTimer);
    lastTouchCard = null;
  }
  roomMenus().forEach((menu) => {
    if (!menu.contains(event.target)) {
      menu.open = false;
      if (!menu.closest(".room-card-wrap").contains(event.target)) {
        const info = menu.closest(".room-card-wrap").querySelector(".room-info");
        if (info) info.hidden = true;
      }
      const submenu = menu.querySelector("[data-room-status-submenu]");
      if (submenu) submenu.open = false;
    }
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    clearTimeout(touchTapTimer);
    lastTouchCard = null;
    roomMenus().forEach((menu) => {
      if (menu.open) {
        menu.open = false;
        const submenu = menu.querySelector("[data-room-status-submenu]");
        if (submenu) submenu.open = false;
        const trigger = menu.querySelector("summary");
        const card = menu.closest(".room-card-wrap").querySelector(".room-card");
        (trigger.getClientRects().length ? trigger : card).focus();
      }
    });
    document.querySelectorAll(".room-info").forEach((info) => { info.hidden = true; });
  }
});
