(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form], [data-walk-in-form]");
  if (!form) return;

  // Dropdowns remain fully usable by touch/mouse, but are skipped by Tab.
  // This lets keyboard entry flow through text/date/number fields and onward
  // to the lower reservation tabs without stopping at every select.
  const skipDropdownsInTabOrder = (root) => {
    if (root.matches?.("select")) root.tabIndex = -1;
    root.querySelectorAll?.("select").forEach((select) => {
      select.tabIndex = -1;
    });
  };

  skipDropdownsInTabOrder(form);
  new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        if (node.nodeType === 1) skipDropdownsInTabOrder(node);
      }
    }
  }).observe(form, { childList: true, subtree: true });

  
  // Once the user tabs out of the final control in the room-type editor,
  // continue directly to the next enabled reservation section tab.
  // This keeps the complete room-type row (including its action buttons)
  // keyboard-accessible before moving on.
  const isVisible = (element) => Boolean(
    element.getClientRects().length
    && !element.closest("[hidden], [inert], [aria-hidden='true']"),
  );
  const getTabStops = (panel) => [...panel.querySelectorAll(
    'a[href], button:not(:disabled), input:not(:disabled):not([type="hidden"]), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
  )].filter((element) => element.tabIndex >= 0 && isVisible(element));

  form.addEventListener("keydown", (event) => {
    if (event.key !== "Tab" || event.shiftKey) return;
    const panel = event.target.closest('[data-reservation-panel="room-type"]');
    if (!panel || !form.contains(panel)) return;
    const stops = getTabStops(panel);
    if (!stops.length || stops[stops.length - 1] !== event.target) return;

    const currentTab = form.querySelector('[data-reservation-tab][aria-selected="true"]');
    if (!currentTab || currentTab.dataset.reservationTab !== "room-type") return;
    const tabs = [...form.querySelectorAll("[data-reservation-tab]:not(:disabled)")];
    const currentIndex = tabs.indexOf(currentTab);
    const nextTab = tabs.slice(currentIndex + 1).find((tab) => !tab.disabled);
    if (!nextTab) return;

    event.preventDefault();
    nextTab.click();
    nextTab.focus();
  });

})();