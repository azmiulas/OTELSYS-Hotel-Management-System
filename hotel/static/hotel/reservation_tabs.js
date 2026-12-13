(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form]");
  if (!form) return;

  const tabs = [...form.querySelectorAll("[data-reservation-tab]")];
  const panels = [...form.querySelectorAll("[data-reservation-panel]")];
  if (!tabs.length || !panels.length) return;

  const activate = (name, focusTab = false) => {
    const target = tabs.find((tab) => tab.dataset.reservationTab === name && !tab.disabled)
      || tabs.find((tab) => !tab.disabled);
    if (!target) return;

    const activeName = target.dataset.reservationTab;
    tabs.forEach((tab) => {
      const selected = tab === target;
      tab.setAttribute("aria-selected", selected ? "true" : "false");
      tab.tabIndex = selected ? 0 : -1;
    });
    panels.forEach((panel) => {
      const selected = panel.dataset.reservationPanel === activeName;
      panel.hidden = !selected;
      if (selected) panel.removeAttribute("inert");
      else panel.setAttribute("inert", "");
    });
    if (focusTab) target.focus();
  };

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => activate(tab.dataset.reservationTab));
    tab.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const enabled = tabs.filter((item) => !item.disabled);
      const current = enabled.indexOf(tab);
      const next = event.key === "Home" ? 0
        : event.key === "End" ? enabled.length - 1
        : (current + (event.key === "ArrowRight" ? 1 : -1) + enabled.length) % enabled.length;
      activate(enabled[next].dataset.reservationTab, true);
    });
  });

  const initial = form.dataset.initialTab || "room-type";
  activate(initial);
})();
