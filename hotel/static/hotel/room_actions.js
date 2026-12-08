const roomMenus = document.querySelectorAll(".room-actions");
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
  document.querySelectorAll("[data-room-block-launch]").forEach(button => {
    button.addEventListener("click", () => {
      button.closest(".room-actions").open = false;
      roomBlockForm.dataset.blockUrl = button.dataset.blockUrl;
      roomBlockError.hidden = true;
      roomBlockDialog.showModal();
      const nights = roomBlockForm.querySelector("[data-room-block-nights]");
      nights.focus();
      nights.select();
    });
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
      const editLink = document.createElement("a");
      editLink.href = payload.edit_url;
      window.openReservationDialog(editLink);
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
  panel.style.position = "fixed";
  const info = wrap.querySelector(".room-info");
  if (menu.dataset.touchInfo === "true" && info && !info.hidden) {
    const panelBox = panel.getBoundingClientRect();
    const gap = 8;
    const verticalGap = 4;
    const preferRight = room.left + room.width / 2 < window.innerWidth / 2;
    const rightPosition = room.right + gap;
    const leftPosition = room.left - panelBox.width - gap;
    const left = preferRight
      ? rightPosition + panelBox.width <= window.innerWidth - gap ? rightPosition : leftPosition
      : leftPosition >= gap ? leftPosition : rightPosition;
    const panelLeft = Math.max(gap, Math.min(left, window.innerWidth - panelBox.width - gap));
    info.style.width = `${panelBox.width}px`;
    info.style.maxHeight = `${Math.max(80, window.innerHeight * 0.225)}px`;
    const infoHeight = info.getBoundingClientRect().height;
    const menuHeight = Math.min(240, window.innerHeight * 0.35, panelBox.height);
    const stackHeight = infoHeight + verticalGap + menuHeight;
    const fitsBelowRoom = room.top + stackHeight + gap <= window.innerHeight;
    const infoTop = fitsBelowRoom
      ? room.top
      : Math.max(gap, room.top - stackHeight - gap);
    info.style.left = `${panelLeft}px`;
    info.style.top = `${infoTop}px`;
    const infoBox = info.getBoundingClientRect();
    const top = infoBox.bottom + verticalGap;
    const availableHeight = window.innerHeight - top - gap;
    panel.style.maxHeight = `${Math.max(48, Math.min(240, window.innerHeight * 0.35, availableHeight))}px`;
    panel.style.left = `${panelLeft}px`;
    panel.style.top = `${top}px`;
    return;
  }
  if (info) {
    info.style.width = "";
    info.style.maxHeight = "";
  }
  panel.style.maxHeight = "";
  const box = panel.getBoundingClientRect();
  panel.style.left = `${Math.max(8, Math.min(room.right, window.innerWidth - box.width - 8))}px`;
  const belowTop = room.top;
  const top = belowTop + box.height + 8 <= window.innerHeight
    ? belowTop
    : room.top - box.height - 8;
  panel.style.top = `${Math.max(8, Math.min(top, window.innerHeight - box.height - 8))}px`;
}

function showRoomInfo(room, allowOpenMenu = false) {
  const menu = room.querySelector(".room-actions");
  if (menu.open && !allowOpenMenu) return;
  const info = room.querySelector(".room-info");
  if (!info) return;
  const card = room.querySelector(".room-card").getBoundingClientRect();
  info.hidden = false;
  const box = info.getBoundingClientRect();
  info.style.left = `${Math.max(8, Math.min(card.right + 4, window.innerWidth - box.width - 8))}px`;
  info.style.top = `${Math.max(8, Math.min(card.top, window.innerHeight - box.height - 8))}px`;
}

window.addEventListener("resize", () => {
  roomMenus.forEach((menu) => {
    if (menu.open) {
      positionMenu(menu);
      positionStatusSubmenu(menu.querySelector("[data-room-status-submenu]"));
    }
  });
});
window.addEventListener("scroll", () => {
  roomMenus.forEach((menu) => {
    if (menu.open) {
      positionMenu(menu);
      positionStatusSubmenu(menu.querySelector("[data-room-status-submenu]"));
    }
  });
});

document.querySelectorAll(".room-card-wrap").forEach((room) => {
  const card = room.querySelector(".room-card");
  const info = room.querySelector(".room-info");
  const menu = room.querySelector(".room-actions");
  const statusSubmenu = room.querySelector("[data-room-status-submenu]");
  let touchClick = false;

  function openMenu(showTouchInfo = false) {
    roomMenus.forEach((other) => {
      if (other !== menu) {
        other.open = false;
        const otherInfo = other.closest(".room-card-wrap").querySelector(".room-info");
        if (otherInfo) otherInfo.hidden = true;
      }
    });
    document.querySelectorAll("[data-room-status-submenu]").forEach((submenu) => { submenu.open = false; });
    menu.dataset.touchInfo = String(showTouchInfo);
    if (info && !showTouchInfo) info.hidden = true;
    menu.open = true;
    if (showTouchInfo) showRoomInfo(room, true);
    positionMenu(menu);
  }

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
        openMenu(true);
        touchTapTimer = setTimeout(() => {
          lastTouchCard = null;
        }, 700);
      }
      event.stopPropagation();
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
    openMenu();
  });
  card.addEventListener("keydown", (event) => {
    if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
      event.preventDefault();
      openMenu();
      menu.querySelector(".room-actions-menu a")?.focus();
    }
  });
});

document.addEventListener("click", (event) => {
  if (lastTouchCard && !lastTouchCard.contains(event.target)) {
    clearTimeout(touchTapTimer);
    lastTouchCard = null;
  }
  roomMenus.forEach((menu) => {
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
    roomMenus.forEach((menu) => {
      if (menu.open) {
        menu.open = false;
        const submenu = menu.querySelector("[data-room-status-submenu]");
        if (submenu) submenu.open = false;
        menu.closest(".room-card-wrap").querySelector(".room-card").focus();
      }
    });
    document.querySelectorAll(".room-info").forEach((info) => { info.hidden = true; });
  }
});
