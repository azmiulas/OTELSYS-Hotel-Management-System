const roomMenus = document.querySelectorAll(".room-actions");

function positionMenu(menu) {
  const panel = menu.querySelector(".room-actions-menu");
  const button = menu.querySelector("summary").getBoundingClientRect();
  panel.style.position = "fixed";
  const box = panel.getBoundingClientRect();
  panel.style.left = `${Math.max(8, Math.min(button.right - box.width, window.innerWidth - box.width - 8))}px`;
  panel.style.top = `${Math.max(8, Math.min(button.bottom + 4, window.innerHeight - box.height - 8))}px`;
}

roomMenus.forEach((menu) => {
  menu.addEventListener("toggle", () => {
    if (menu.open) positionMenu(menu);
  });
});

window.addEventListener("resize", () => {
  roomMenus.forEach((menu) => { if (menu.open) positionMenu(menu); });
});
window.addEventListener("scroll", () => {
  roomMenus.forEach((menu) => { if (menu.open) positionMenu(menu); });
});

document.querySelectorAll(".room-card-wrap").forEach((room) => {
  room.addEventListener("contextmenu", (event) => {
    event.preventDefault();
    const menu = room.querySelector(".room-actions");
    roomMenus.forEach((other) => { if (other !== menu) other.open = false; });
    menu.open = true;
    menu.querySelector("summary").focus();
  });
});

document.addEventListener("click", (event) => {
  roomMenus.forEach((menu) => {
    if (!menu.contains(event.target)) menu.open = false;
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    roomMenus.forEach((menu) => { menu.open = false; });
  }
});
