const roomMenus = () => document.querySelectorAll(".room-actions");
const menuPanel = menu => menu?._floatingPanel || menu?.querySelector(".room-actions-menu");
function portalRoomMenu(menu) {
  const panel = menuPanel(menu);
  if (!panel || menu._menuPlaceholder) return panel;
  menu._menuPlaceholder = document.createComment("room actions menu");
  panel.before(menu._menuPlaceholder);
  document.body.append(panel);
  menu._floatingPanel = panel;
  panel.classList.add("room-actions-floating");
  return panel;
}
function restoreRoomMenu(menu) {
  const panel = menuPanel(menu);
  if (!panel) return;
  if (menu._menuPlaceholder?.parentNode) menu._menuPlaceholder.replaceWith(panel);
  panel.classList.remove("room-actions-floating");
  panel.style.removeProperty("position");
  panel.style.removeProperty("left");
  panel.style.removeProperty("top");
  panel.style.removeProperty("width");
  panel.style.removeProperty("max-width");
  panel.style.removeProperty("max-height");
  menu._menuPlaceholder = null;
  menu._floatingPanel = null;
}
function closeRoomMenu(menu) {
  if (!menu) return;
  menu.open = false;
  const submenu = menuPanel(menu)?.querySelector("[data-room-status-submenu]");
  if (submenu) submenu.open = false;
  restoreRoomMenu(menu);
}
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
  const panel = menuPanel(menu);
  const wrap = menu._roomWrap || menu.closest(".room-card-wrap");
  if (!panel || !wrap) return;
  const room = wrap.getBoundingClientRect();
  const gap = 8;
  const margin = 8;

  // Keep the room card completely visible: the menu must open beside it,
  // never fall back on top of the room when the preferred side is narrow.
  panel.style.position = "fixed";
  panel.style.overflowY = "auto";
  panel.style.overscrollBehavior = "contain";
  panel.style.setProperty("--room-menu-scale", "1");

  const isMobile = window.matchMedia("(max-width: 760px)").matches;
  const menuWidth = Math.min(280, window.innerWidth - margin * 2);
  panel.style.width = `${menuWidth}px`;
  panel.style.maxWidth = `${menuWidth}px`;

  let left;
  let top;
  if (isMobile) {
    // Open in the free horizontal lane beside the selected room, never
    // over the selected card and without changing the room-grid layout.
    const rightSpace = window.innerWidth - room.right - gap - margin;
    const leftSpace = room.left - gap - margin;
    const openRight = rightSpace >= leftSpace;
    const sideSpace = Math.max(rightSpace, leftSpace);
    const floatingWidth = Math.min(260, Math.max(160, sideSpace));
    panel.style.width = `${floatingWidth}px`;
    panel.style.maxWidth = `${floatingWidth}px`;
    panel.style.maxHeight = "min(68dvh, 620px)";
    left = openRight
      ? Math.max(margin, Math.min(room.right + gap, window.innerWidth - floatingWidth - margin))
      : Math.max(margin, room.left - floatingWidth - gap);
    top = Math.max(margin, Math.min(room.top, window.innerHeight - 140));
  } else {
    panel.style.maxHeight = "min(68dvh, 620px)";
    const rightSpace = window.innerWidth - room.right - gap - margin;
    const leftSpace = room.left - gap - margin;
    left = rightSpace >= menuWidth || rightSpace >= leftSpace
      ? Math.min(room.right + gap, window.innerWidth - menuWidth - margin)
      : Math.max(margin, room.left - menuWidth - gap);
    top = Math.max(margin, Math.min(room.top, window.innerHeight - 120));
  }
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
      positionStatusSubmenu(menuPanel(menu)?.querySelector("[data-room-status-submenu]"));
    }
  });
});
// Any page scroll closes all room action menus. The menu itself is not scrollable.
function closeAllRoomMenus() {
  roomMenus().forEach((menu) => {
    if (menu.open) closeRoomMenu(menu);
  });
}
window.addEventListener("scroll", closeAllRoomMenus, {capture: true, passive: true});
document.addEventListener("scroll", closeAllRoomMenus, true);
// On touch devices, dismiss as soon as the user starts a page swipe outside the menu.
document.addEventListener("touchmove", (event) => {
  const target = event.target instanceof Element ? event.target : null;
  if (!target?.closest(".room-actions-floating")) closeAllRoomMenus();
}, {capture: true, passive: true});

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
    portalRoomMenu(menu);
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
    closeRoomMenu(menu);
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
      menuPanel(menu)?.querySelector("a, button")?.focus();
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
