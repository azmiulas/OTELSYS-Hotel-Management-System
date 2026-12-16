(() => {
  const dialog = document.querySelector("[data-cash-dialog]");
  const frame = dialog?.querySelector("[data-cash-frame]");
  const closeButton = dialog?.querySelector("[data-cash-close]");
  if (!dialog || !frame) return;

  let lastTrigger = null;
  const openCash = (link) => {
    if (!link?.href) return;
    const url = new URL(link.href, window.location.href);
    url.searchParams.set("modal", "1");
    lastTrigger = link;
    frame.src = url.href;
    if (!dialog.open) dialog.showModal();
  };

  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-cash-modal]");
    if (!link) return;
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openCash(link);
  });

  const close = () => {
    if (dialog.open) dialog.close();
  };
  closeButton?.addEventListener("click", close);

  const attachCashPage = () => {
    let doc;
    try { doc = frame.contentDocument; } catch (_) { return; }
    if (!doc) return;
    doc.querySelectorAll("[data-cash-currency-tab]").forEach((button) => {
      button.addEventListener("click", () => {
        doc.querySelectorAll("[data-cash-currency-tab]").forEach((item) => item.classList.toggle("active", item === button));
        const tab = button.dataset.cashCurrencyTab;
        doc.querySelectorAll("[data-cash-cell]").forEach((cell) => {
          cell.classList.toggle("cash-cell-muted", tab === "cash" ? cell.dataset.cashCell === "pos" : tab === "card" ? cell.dataset.cashCell === "cash" : false);
        });
      });
    });
    const isCash = (row) => row.dataset.method === "cash";
    const filters = {
      frontdesk: isCash,
      "frontdesk-fx": (row) => isCash(row) && row.dataset.currency !== "TRY",
      exchange: () => false,
      cash: isCash,
      credit: (row) => row.dataset.method === "bank",
      cards: (row) => row.dataset.method === "card",
      company: () => false,
      pos: (row) => row.dataset.method === "card",
      other: () => false
    };
    doc.querySelectorAll("[data-cash-lower-tab]").forEach((button) => {
      button.addEventListener("click", () => {
        doc.querySelectorAll("[data-cash-lower-tab]").forEach((item) => item.classList.toggle("active", item === button));
        const filter = filters[button.dataset.cashLowerTab] || (() => false);
        let visible = 0;
        doc.querySelectorAll("[data-cash-movement]").forEach((row) => {
          const show = filter(row);
          row.hidden = !show;
          if (show) visible += 1;
        });
        const empty = doc.querySelector(".cash-tab-empty");
        if (empty) empty.hidden = visible !== 0;
      });
    });
    doc.querySelector("[data-cash-toggle-summary]")?.addEventListener("click", () => {
      doc.querySelector("[data-cash-summary]")?.classList.toggle("is-hidden");
    });
    doc.querySelector("[data-cash-close-local]")?.addEventListener("click", () => {
      window.parent.postMessage({ type: "cash-modal-close" }, window.location.origin);
    });
  };
  frame.addEventListener("load", attachCashPage);
  window.addEventListener("message", (event) => {
    if (event.origin === window.location.origin && event.data?.type === "cash-modal-close") close();
  });

  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) close();
  });
  dialog.addEventListener("close", () => {
    frame.src = "about:blank";
    lastTrigger?.focus?.({ preventScroll: true });
  });
})();
