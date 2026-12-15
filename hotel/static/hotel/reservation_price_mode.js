(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form]");
  if (!form) return;

  const syncRow = (row) => {
    if (!row) return;
    const price = row.querySelector('[data-room-type-plan-field="price"]');
    const indicator = row.querySelector("[data-price-mode-indicator]");
    if (!price || !indicator) return;

    const amount = Number(String(price.value || "").replace(",", "."));
    const manualPrice = Number.isFinite(amount) && amount > 0;

    indicator.textContent = manualPrice ? "M" : "R";
    indicator.classList.toggle("is-manual-price", manualPrice);
    indicator.textContent = manualPrice ? "M" : "R";
    indicator.setAttribute(
      "aria-label",
      manualPrice ? "Manuel fiyat" : "Rezervasyon fiyatı",
    );
  };

  const syncAll = () => {
    form.querySelectorAll(".reservation-room-entry").forEach(syncRow);
  };

  form.addEventListener("input", (event) => {
    if (event.target.matches('[data-room-type-plan-field="price"]')) {
      syncRow(event.target.closest(".reservation-room-entry"));
    }
  });

  form.addEventListener("change", (event) => {
    if (event.target.matches('[data-room-type-plan-field="price"]')) {
      syncRow(event.target.closest(".reservation-room-entry"));
    }
  });

  syncAll();

  // New room-type rows can be added while the form is open.
  const list = form.querySelector("[data-room-type-plan-list]");
  if (list && typeof MutationObserver !== "undefined") {
    const observer = new MutationObserver((records) => {
      records.forEach((record) => {
        record.addedNodes.forEach((node) => {
          if (!(node instanceof Element)) return;
          if (node.matches(".reservation-room-entry")) syncRow(node);
          node.querySelectorAll?.(".reservation-room-entry").forEach(syncRow);
        });
      });
    });
    observer.observe(list, {childList: true, subtree: true});
  }
})();
