const drawer = document.querySelector("#workspace-drawer");
const drawerOpen = document.querySelector("[data-drawer-open]");
const drawerClose = document.querySelector("[data-drawer-close]");
const drawerBackdrop = document.querySelector("[data-drawer-backdrop]");
const mobileDrawer = window.matchMedia("(max-width: 760px)");
const pageSections = document.querySelectorAll(".topbar, main.page");
const submenus = [...document.querySelectorAll(".workspace-submenu")];

function closeDrawer() {
  if (!drawer.classList.contains("drawer-visible")) return;
  drawer.classList.remove("drawer-visible");
  submenus.forEach((menu) => { menu.open = false; });
  drawer.removeAttribute("role");
  drawer.removeAttribute("aria-modal");
  drawerBackdrop.hidden = true;
  drawerOpen.setAttribute("aria-expanded", "false");
  document.body.classList.remove("drawer-opened");
  pageSections.forEach((section) => { section.inert = false; });
  if (mobileDrawer.matches) drawerOpen.focus();
}

drawerOpen.addEventListener("click", () => {
  drawer.classList.add("drawer-visible");
  drawer.setAttribute("role", "dialog");
  drawer.setAttribute("aria-modal", "true");
  drawerBackdrop.hidden = false;
  drawerOpen.setAttribute("aria-expanded", "true");
  document.body.classList.add("drawer-opened");
  pageSections.forEach((section) => { section.inert = true; });
  drawerClose.focus();
});
drawerClose.addEventListener("click", closeDrawer);
drawerBackdrop.addEventListener("click", closeDrawer);
mobileDrawer.addEventListener("change", () => { if (!mobileDrawer.matches) closeDrawer(); });
drawer.addEventListener("click", (event) => {
  if (event.target.closest("a")) closeDrawer();
});
document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "m") {
    const link = document.querySelector("[data-customer-shortcut]");
    if (link) {
      event.preventDefault();
      link.click();
      return;
    }
  }
  const openMenu = submenus.find((menu) => menu.open);
  if (event.key === "Escape" && openMenu) {
    event.preventDefault();
    openMenu.open = false;
    openMenu.querySelector("summary").focus();
    return;
  }
  if (!drawer.classList.contains("drawer-visible")) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeDrawer();
  } else if (event.key === "Tab") {
    const focusable = [...drawer.querySelectorAll("a[href], button:not(:disabled), select:not(:disabled), summary")].filter((element) => element.getClientRects().length);
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }
});
document.addEventListener("click", (event) => {
  submenus.forEach((menu) => { if (!menu.contains(event.target)) menu.open = false; });
});

// Close the mobile drawer with a deliberate leftward swipe.
let drawerTouchStart = null;
drawer.addEventListener("touchstart", (event) => {
  if (!mobileDrawer.matches || !drawer.classList.contains("drawer-visible")) return;
  const touch = event.changedTouches[0];
  drawerTouchStart = { x: touch.clientX, y: touch.clientY };
}, { passive: true });

drawer.addEventListener("touchend", (event) => {
  if (!drawerTouchStart || !mobileDrawer.matches || !drawer.classList.contains("drawer-visible")) {
    drawerTouchStart = null;
    return;
  }
  const touch = event.changedTouches[0];
  const deltaX = touch.clientX - drawerTouchStart.x;
  const deltaY = touch.clientY - drawerTouchStart.y;
  drawerTouchStart = null;

  // Require a clear left swipe; ordinary vertical menu scrolling remains unaffected.
  if (deltaX <= -70 && Math.abs(deltaX) > Math.abs(deltaY) * 1.25) {
    closeDrawer();
  }
}, { passive: true });

drawer.addEventListener("touchcancel", () => {
  drawerTouchStart = null;
}, { passive: true });
