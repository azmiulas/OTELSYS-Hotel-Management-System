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
})();