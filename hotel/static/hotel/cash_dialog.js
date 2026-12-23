(() => {
  const dialog = document.querySelector("[data-cash-dialog]");
  const frame = dialog?.querySelector("[data-cash-frame]");
  const closeButton = dialog?.querySelector("[data-cash-close]");
  let folioDialog = null;
  let folioFrame = null;
  let folioClose = null;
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
  const closeFolio = () => {
    if (folioDialog?.open) folioDialog.close();
    if (folioFrame) folioFrame.src = "about:blank";
  };


  const attachCashPage = () => {
    let doc;
    try { doc = frame.contentDocument; } catch (_) { return; }
    if (!doc) return;
    frame.contentWindow.addEventListener("message", (event) => {
      if (event.origin === window.location.origin && event.data?.type === "cash-folio-close") closeFolio();
    });

    folioDialog = doc.querySelector("[data-cash-folio-dialog]");
    folioFrame = folioDialog?.querySelector("[data-cash-folio-frame]");
    folioClose = folioDialog?.querySelector("[data-cash-folio-close]");
    folioClose?.addEventListener("click", closeFolio);
    folioDialog?.addEventListener("click", (event) => {
      if (event.target === folioDialog) closeFolio();
    });


    const openFolio = (row) => {
      const target = row?.dataset.folioUrl;
      if (!target || !folioDialog || !folioFrame) return;
      folioFrame.src = target;
      if (!folioDialog.open) folioDialog.showModal();
    };
    doc.querySelectorAll("[data-cash-movement][data-folio-url]").forEach((row) => {
      row.addEventListener("click", () => openFolio(row));
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          openFolio(row);
        }
      });
    });

    doc.querySelectorAll("[data-cash-currency-tab]").forEach((button) => {
      button.addEventListener("click", () => {
        doc.querySelectorAll("[data-cash-currency-tab]").forEach((item) => item.classList.toggle("active", item === button));
        const tab = button.dataset.cashCurrencyTab;
        doc.querySelectorAll("[data-cash-cell]").forEach((cell) => {
          cell.classList.toggle("cash-cell-muted", tab === "cash" ? cell.dataset.cashCell === "pos" : tab === "card" ? cell.dataset.cashCell === "cash" : false);
        });
      });
    });
    const applyLowerTab = (button, currency = null) => {
      const key = button.dataset.cashLowerTab;
      const filters = {
        frontdesk: (row) => row.dataset.method === "cash",
        "frontdesk-fx": (row) => row.dataset.method === "cash" && row.dataset.currency !== "TRY",
        exchange: (row) => row.dataset.method === "exchange",
        cash: (row) => row.dataset.method === "cash",
        credit: (row) => row.dataset.method === "bank",
        cards: (row) => row.dataset.method === "card",
        company: () => false,
        pos: (row) => row.dataset.method === "card",
        other: () => false
      };
      const filter = filters[key] || (() => false);
      doc.querySelectorAll("[data-cash-lower-tab]").forEach((item) => {
        const active = item === button;
        item.classList.toggle("active", active);
        item.setAttribute("aria-pressed", active ? "true" : "false");
      });
      let visible = 0;
      doc.querySelectorAll("[data-cash-movement]").forEach((row) => {
        const show = filter(row) && (!currency || row.dataset.currency === currency);
        row.hidden = !show;
        if (show) visible += 1;
      });
      const empty = doc.querySelector(".cash-tab-empty");
      if (empty) empty.hidden = visible !== 0;
    };
    doc.querySelectorAll("[data-cash-lower-tab]").forEach((button) => {
      button.addEventListener("click", () => applyLowerTab(button));
    });
    const fxTab = doc.querySelector('[data-cash-lower-tab="frontdesk-fx"]');
    doc.querySelectorAll("[data-cash-currency-row]").forEach((row) => {
      const selectCurrency = () => {
        doc.querySelectorAll("[data-cash-currency-row]").forEach((item) => {
          const selected = item === row;
          item.classList.toggle("cash-currency-selected", selected);
          item.setAttribute("aria-pressed", selected ? "true" : "false");
        });
        if (fxTab) applyLowerTab(fxTab, row.dataset.currency);
      };
      row.addEventListener("click", selectCurrency);
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          selectCurrency();
        }
      });
    });
    const initialTab = doc.querySelector("[data-cash-lower-tab].active");
    if (initialTab) applyLowerTab(initialTab);
    const statusDialog = doc.querySelector("[data-cash-status-dialog]");
    const closeStatusDialog = () => { if (statusDialog?.open) statusDialog.close(); };
    doc.querySelector("[data-cash-toggle-summary]")?.addEventListener("click", () => {
      if (statusDialog && !statusDialog.open) statusDialog.showModal();
    });
    statusDialog?.querySelector("[data-cash-status-close]")?.addEventListener("click", closeStatusDialog);
    statusDialog?.addEventListener("click", (event) => {
      if (event.target === statusDialog) closeStatusDialog();
    });
    doc.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && statusDialog?.open) closeStatusDialog();
    });
    doc.querySelector("[data-cash-close-local]")?.addEventListener("click", () => {
      window.parent.postMessage({ type: "cash-modal-close" }, window.location.origin);
    });
  };
  frame.addEventListener("load", attachCashPage);
  window.addEventListener("message", (event) => {
    if (event.origin === window.location.origin && event.data?.type === "cash-modal-close") close();
    if (event.origin === window.location.origin && event.data?.type === "cash-folio-close") closeFolio();
  });

  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) close();
  });
  dialog.addEventListener("close", () => {
    frame.src = "about:blank";
    lastTrigger?.focus?.({ preventScroll: true });
  });
})();
