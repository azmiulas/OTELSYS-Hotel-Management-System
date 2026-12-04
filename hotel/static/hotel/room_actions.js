const roomMenus = document.querySelectorAll(".room-actions");
const roomSelectionStatus = document.querySelector("[data-room-selection-status]");

function selectRoom(card) {
  document.querySelector(".room-card.is-selected")?.classList.remove("is-selected");
  card.classList.add("is-selected");
  roomSelectionStatus.textContent = `${card.querySelector(".room-card-top strong").textContent} numaralı oda seçildi.`;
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
  roomMenus.forEach((menu) => { if (menu.open) positionMenu(menu); });
});
window.addEventListener("scroll", () => {
  roomMenus.forEach((menu) => { if (menu.open) positionMenu(menu); });
});

document.querySelectorAll(".room-card-wrap").forEach((room) => {
  const card = room.querySelector(".room-card");
  const info = room.querySelector(".room-info");
  const menu = room.querySelector(".room-actions");

  function openMenu() {
    roomMenus.forEach((other) => { if (other !== menu) other.open = false; });
    if (info) info.hidden = true;
    menu.open = true;
    positionMenu(menu);
  }

  card.addEventListener("mouseenter", () => showRoomInfo(room));
  card.addEventListener("mouseleave", () => { if (info) info.hidden = true; });
  card.addEventListener("focus", () => showRoomInfo(room));
  card.addEventListener("blur", () => { if (info) info.hidden = true; });
  card.addEventListener("click", (event) => {
    if (event.detail === 0 || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    selectRoom(card);
    menu.open = false;
    showRoomInfo(room);
  });
  card.addEventListener("dblclick", (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    window.open(card.href, "_blank", "noopener");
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
    if (!menu.contains(event.target)) menu.open = false;
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    roomMenus.forEach((menu) => {
      if (menu.open) {
        menu.open = false;
        menu.closest(".room-card-wrap").querySelector(".room-card").focus();
      }
    });
    document.querySelectorAll(".room-info").forEach((info) => { info.hidden = true; });
  }
});
