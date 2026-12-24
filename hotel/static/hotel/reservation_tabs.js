(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form]");
  if (!form) return;

  const activate = (name, focusTab = false) => {
    const tabs = [...form.querySelectorAll("[data-reservation-tab]")];
    const panels = [...form.querySelectorAll("[data-reservation-panel]")];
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
      if (selected) {
        panel.hidden = false;
        panel.removeAttribute("inert");
        panel.style.setProperty("display", "flex", "important");
        panel.setAttribute("aria-hidden", "false");
      } else {
        panel.hidden = true;
        panel.setAttribute("inert", "");
        panel.style.removeProperty("display");
        panel.setAttribute("aria-hidden", "true");
      }
    });
    form.dispatchEvent(new CustomEvent("reservation-tab-activated", { detail: { name: activeName } }));
    if (focusTab) target.focus();
  };

  // The mobile shortcut bar reuses the exact same tab controller.
  form.addEventListener("click", (event) => {
    const shortcut = event.target.closest("[data-mobile-section]");
    if (!shortcut || !form.contains(shortcut)) return;
    const name = shortcut.dataset.mobileSection;
    if (name === "reservation") {
      form.querySelector(".reservation-columns")?.scrollIntoView({ behavior: "smooth", block: "start" });
      form.querySelectorAll("[data-mobile-section]").forEach((item) => item.classList.toggle("is-active", item === shortcut));
      return;
    }
    const tabName = name === "customers" ? "customers" : name === "price" ? "price-control" : "notes";
    activate(tabName);
    form.querySelectorAll("[data-mobile-section]").forEach((item) => item.classList.toggle("is-active", item === shortcut));
    form.querySelector("[data-reservation-panel='" + tabName + "']")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, true);

  form.addEventListener("reservation-tab-activated", (event) => {
    const name = event.detail?.name;
    const mobileName = name === "room-type" ? "reservation"
      : name === "customers" ? "customers"
      : name === "notes" ? "notes"
      : ["price-control", "daily-price", "early-payment", "folio", "invoice"].includes(name) ? "price"
      : null;
    if (!mobileName) return;
    form.querySelectorAll("[data-mobile-section]").forEach((item) => {
      item.classList.toggle("is-active", item.dataset.mobileSection === mobileName);
    });
  });

  const moreButton = form.querySelector("[data-mobile-toolbar-toggle]");
  moreButton?.addEventListener("click", () => {
    const open = form.classList.toggle("is-mobile-tools-open");
    moreButton.setAttribute("aria-expanded", open ? "true" : "false");
  });

  // Delegation keeps the tab controls working even if the form is refreshed
  // or parts of its markup are replaced by another reservation script.
  form.addEventListener("click", (event) => {
    const tab = event.target.closest("[data-reservation-tab]");
    if (!tab || !form.contains(tab) || tab.disabled) return;
    event.preventDefault();
    event.stopPropagation();
    activate(tab.dataset.reservationTab);
  }, true);

  form.addEventListener("keydown", (event) => {
    const tab = event.target.closest("[data-reservation-tab]");
    if (!tab || tab.disabled || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const enabled = [...form.querySelectorAll("[data-reservation-tab]:not(:disabled)")];
    const current = enabled.indexOf(tab);
    const next = event.key === "Home" ? 0
      : event.key === "End" ? enabled.length - 1
      : (current + (event.key === "ArrowRight" ? 1 : -1) + enabled.length) % enabled.length;
    activate(enabled[next].dataset.reservationTab, true);
  });

  activate(form.dataset.initialTab || "room-type");
})();
