const roomMenus = document.querySelectorAll(".room-actions");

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
