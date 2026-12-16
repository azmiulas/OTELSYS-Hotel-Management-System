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
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) close();
  });
  dialog.addEventListener("close", () => {
    frame.src = "about:blank";
    lastTrigger?.focus?.({ preventScroll: true });
  });
})();
