const roomMenus = document.querySelectorAll(".room-actions");
const roomSelectionStatus = document.querySelector("[data-room-selection-status]");
function selectRoom(card) {
  document.querySelector(".room-card.is-selected")?.classList.remove("is-selected");
  card.classList.add("is-selected");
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
  const room = menu.closest(".room-card-wrap").getBoundingClientRect();
  panel.style.position = "fixed";
  const box = panel.getBoundingClientRect();
  panel.style.left = `${Math.max(8, Math.min(room.right, window.innerWidth - box.width - 8))}px`;
  panel.style.top = `${Math.max(8, Math.min(room.top, window.innerHeight - box.height - 8))}px`;
}

function showRoomInfo(room) {
  const menu = room.querySelector(".room-actions");
  if (menu.open) return;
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

  function openMenu() {
    roomMenus.forEach((other) => { if (other !== menu) other.open = false; });
    document.querySelectorAll("[data-room-status-submenu]").forEach((submenu) => { submenu.open = false; });
    if (info) info.hidden = true;
    menu.open = true;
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

  card.addEventListener("mouseenter", () => showRoomInfo(room));
  card.addEventListener("mouseleave", () => { if (info) info.hidden = true; });
  card.addEventListener("focus", () => showRoomInfo(room));
  card.addEventListener("blur", () => { if (info) info.hidden = true; });
  function isBlackRoomCard() {
    const face = card.querySelector(".room-folder-face") || card;
    const background = getComputedStyle(face).backgroundColor;
    const match = background.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/i);
    if (!match) return false;
    return Number(match[1]) < 35 && Number(match[2]) < 35 && Number(match[3]) < 35;
  }

  function openRoomDestination() {
    if (card.hasAttribute("data-reservation-modal")) {
      window.openReservationDialog(card);
    } else {
      window.open(card.href, "_blank", "noopener");
    }
  }

  card.addEventListener("click", (event) => {
    if (event.detail === 0 || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    selectRoom(card);
    menu.open = false;
    if (window.matchMedia("(pointer: coarse)").matches && !isBlackRoomCard()) {
      openRoomDestination();
      return;
    }
    showRoomInfo(room);
  });
  card.addEventListener("dblclick", (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openRoomDestination();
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
  roomMenus.forEach((menu) => {
    if (!menu.contains(event.target)) {
      menu.open = false;
      const submenu = menu.querySelector("[data-room-status-submenu]");
      if (submenu) submenu.open = false;
    }
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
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


// Room-to-room drag transfer on the main Rooms dashboard.
(() => {
  const grid = document.querySelector(".room-grid");
  if (!grid) return;
  let dragged = null;

  function clearTargets() {
    grid.querySelectorAll(".room-card-wrap.is-transfer-target").forEach((node) => {
      node.classList.remove("is-transfer-target");
      node.querySelector(".room-transfer-hint")?.remove();
    });
  }

  grid.querySelectorAll(".room-card-wrap[data-reservation-id]").forEach((room) => {
    const card = room.querySelector(".room-card");
    if (card) card.draggable = true;
  });

  grid.addEventListener("dragstart", (event) => {
    const card = event.target.closest(".room-card");
    const source = card?.closest(".room-card-wrap[data-reservation-id]");
    if (!source) {
      event.preventDefault();
      return;
    }
    dragged = source;
    source.classList.add("is-transfer-source");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", source.dataset.reservationId);
  });

  grid.addEventListener("dragover", (event) => {
    if (!dragged) return;
    const target = event.target.closest(".room-card-wrap[data-room-id]");
    if (!target || target === dragged) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    clearTargets();
    target.classList.add("is-transfer-target");
    let hint = target.querySelector(".room-transfer-hint");
    if (!hint) {
      hint = document.createElement("span");
      hint.className = "room-transfer-hint";
      target.appendChild(hint);
    }
    hint.textContent = "Kaynak oda: " + dragged.dataset.roomNumber;
  });

  grid.addEventListener("drop", async (event) => {
    if (!dragged) return;
    const target = event.target.closest(".room-card-wrap[data-room-id]");
    event.preventDefault();
    clearTargets();
    if (!target || target === dragged) return;
    const sourceNumber = dragged.dataset.roomNumber;
    const targetNumber = target.dataset.roomNumber;
    const reservationId = dragged.dataset.reservationId;
    const folioLabel = dragged.dataset.folioNumber ? " · Folyo No: " + dragged.dataset.folioNumber + " · Folyo ID: " + (dragged.dataset.roomPlanId || "") : "";
    if (!window.confirm("Oda " + sourceNumber + " → Oda " + targetNumber + " transfer edilecek." + folioLabel + ". Onaylıyor musunuz?")) return;

    const csrf = dragged.querySelector('input[name="csrfmiddlewaretoken"]')?.value
      || document.querySelector('input[name="csrfmiddlewaretoken"]')?.value
      || "";
    const body = new URLSearchParams({ target_room_id: target.dataset.roomId, room_plan_id: dragged.dataset.roomPlanId || "", folio_number: dragged.dataset.folioNumber || "" });
    try {
      const response = await fetch(dragged.dataset.transferUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
          "X-CSRFToken": csrf,
          "X-Requested-With": "XMLHttpRequest"
        },
        body
      });
      const result = await response.json();
      if (!response.ok || !result.success) {
        window.alert(result.error || "Oda transferi yapılamadı.");
        return;
      }
      window.location.reload();
    } catch (_error) {
      window.alert("Oda transferi sırasında bağlantı hatası oluştu. İşlem sonucunu kontrol edin.");
    }
  });

  grid.addEventListener("dragend", () => {
    dragged?.classList.remove("is-transfer-source");
    dragged = null;
    clearTargets();
  });
})();
