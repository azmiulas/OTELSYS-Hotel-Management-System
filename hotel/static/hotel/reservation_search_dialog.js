(() => {
  const dialog = document.querySelector("[data-reservation-search-dialog]");
  const frame = dialog.querySelector("[data-reservation-search-frame]");
  document.querySelectorAll("[data-reservation-search-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      const url = new URL(dialog.dataset.url, window.location.href);
      url.searchParams.set("tab", button.dataset.reservationSearchTab);
      frame.src = url.href;
      dialog.showModal();
    });
  });
  dialog.addEventListener("close", () => frame.removeAttribute("src"));
  window.addEventListener("message", (event) => {
    if (event.origin !== window.location.origin || event.source !== frame.contentWindow) return;
    if (event.data === "reservation-search-close") dialog.close();
    if (event.data === "reservation-search-new") {
      dialog.close();
      window.openReservationDialog(document.querySelector("a[data-reservation-modal]"));
    }
    if (event.data?.type === "reservation-search-edit") {
      const url = new URL(event.data.url, window.location.href);
      if (url.origin !== window.location.origin) return;
      const link = document.createElement("a");
      link.href = url.href;
      window.openReservationDialog(link);
    }
  });
})();
