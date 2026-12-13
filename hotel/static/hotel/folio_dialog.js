const dialog = document.querySelector("[data-folio-dialog]");
const frame = dialog?.querySelector("[data-folio-frame]");
if (dialog && frame) {
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-folio-modal]");
    if (!link || event.defaultPrevented || event.button !== 0 ||
        event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (!dialog.showModal) return;
    event.preventDefault();
    document.querySelectorAll(".room-actions[open]").forEach((menu) => { menu.open = false; });
    const url = new URL(link.href, window.location.href);
    url.searchParams.set("modal", "1");
    frame.src = url.href;
    dialog.showModal();
  });
  dialog.addEventListener("close", () => frame.removeAttribute("src"));
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  window.addEventListener("message", (event) => {
    if (event.origin !== window.location.origin || event.source !== frame.contentWindow) return;
    if (event.data === "folio-close") dialog.close();
  });
}