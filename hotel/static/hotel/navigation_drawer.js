const drawer = document.querySelector("#workspace-drawer");
const drawerOpen = document.querySelector("[data-drawer-open]");
const drawerClose = document.querySelector("[data-drawer-close]");
const drawerBackdrop = document.querySelector("[data-drawer-backdrop]");
const mobileDrawer = window.matchMedia("(max-width: 760px)");
const pageSections = document.querySelectorAll(".topbar, main.page");
const frontOfficeMenu = document.querySelector("[data-front-office-menu]");

function closeDrawer() {
  if (!drawer.classList.contains("drawer-visible")) return;
  drawer.classList.remove("drawer-visible");
  frontOfficeMenu.open = false;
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
  if (event.key === "Escape" && frontOfficeMenu.open) {
    event.preventDefault();
    frontOfficeMenu.open = false;
    frontOfficeMenu.querySelector("summary").focus();
    return;
  }
  if (!drawer.classList.contains("drawer-visible")) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeDrawer();
  } else if (event.key === "Tab") {
    const focusable = [...drawer.querySelectorAll("a[href], button:not(:disabled), select:not(:disabled), summary")];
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
  if (!frontOfficeMenu.contains(event.target)) frontOfficeMenu.open = false;
});
