(() => {
  "use strict";

  // Shared OTELSYS rule for hover-open dropdowns: keep a menu open while
  // the pointer travels from its trigger into its submenu. Close it only
  // after the pointer has left the entire menu, not merely the trigger.
  const submenuSelector = [
    ".folio-menu-options",
    ".workspace-submenu-options",
    ".dropdown-menu",
    ".submenu-options",
    ".menu-options",
    '[role="menu"]',
  ].join(",");

  const menus = document.querySelectorAll("details");
  menus.forEach((menu) => {
    const summary = menu.querySelector(":scope > summary");
    const submenu = menu.querySelector(submenuSelector);
    if (!summary || !submenu) return;

    let mouseHovering = false;

    menu.addEventListener("pointerenter", (event) => {
      if (event.pointerType !== "mouse") return;
      mouseHovering = true;
      menu.open = true;
    });

    menu.addEventListener("pointerleave", (event) => {
      if (event.pointerType !== "mouse") return;
      // Absolutely positioned submenu content can extend beyond the
      // summary's box. Moving into that content must not close the menu.
      if (event.relatedTarget instanceof Node && menu.contains(event.relatedTarget)) return;
      mouseHovering = false;
      menu.open = false;
    });

    summary.addEventListener("click", (event) => {
      // Hover already opened the menu; don't let the first click on its
      // trigger immediately close it. Keyboard and touch activation remain
      // native because they are not mouse pointer clicks.
      if (mouseHovering && event.detail > 0 && (!event.pointerType || event.pointerType === "mouse")) {
        event.preventDefault();
      }
    });
  });
})();
