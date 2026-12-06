const reservationDialog = document.querySelector(".reservation-dialog");
const reservationFrame = reservationDialog.querySelector("[data-reservation-frame]");
const reservationError = reservationDialog.querySelector("[data-reservation-error]");
const reservationFallback = reservationDialog.querySelector("[data-reservation-fallback]");
let reservationBusy = false;

window.openReservationDialog = (link) => {
  if (!reservationDialog.showModal) {
    window.location.href = link.href;
    return;
  }
  const card = link.closest(".room-card-wrap")?.querySelector(".room-card");
  if (card) {
    document.querySelector(".room-card.is-selected")?.classList.remove("is-selected");
    card.classList.add("is-selected");
    document.querySelectorAll(".room-info").forEach((info) => { info.hidden = true; });
  }
  document.querySelectorAll(".room-actions[open]").forEach((menu) => { menu.open = false; });
  const url = new URL(link.href, window.location.href);
  reservationFallback.href = url.href;
  url.searchParams.set("modal", "1");
  reservationFrame.hidden = false;
  reservationError.hidden = true;
  reservationFrame.src = url.href;
  reservationDialog.showModal();
};

document.addEventListener("click", (event) => {
  const link = event.target.closest("a[data-reservation-modal]");
  if (!link || event.defaultPrevented || event.button !== 0) return;
  event.preventDefault();
  window.openReservationDialog(link);
});
reservationDialog.addEventListener("cancel", (event) => {
  if (reservationBusy) event.preventDefault();
});
reservationDialog.addEventListener("close", () => {
  reservationBusy = false;
  reservationFrame.removeAttribute("src");
});
reservationDialog.querySelector("[data-reservation-dismiss]").addEventListener("click", () => reservationDialog.close());
reservationFrame.addEventListener("load", () => {
  reservationBusy = false;
  if (!reservationDialog.open || !reservationFrame.hasAttribute("src")) return;
  try {
    if (reservationFrame.contentDocument?.querySelector("[data-reservation-form], [data-walk-in-form], [data-walk-in-saved]")) return;
  } catch (error) {
    // A blocked frame uses the same-page fallback.
  }
  reservationFrame.hidden = true;
  reservationError.hidden = false;
});
window.addEventListener("message", (event) => {
  if (event.origin !== window.location.origin || event.source !== reservationFrame.contentWindow) return;
  if (event.data === "reservation-submitting") reservationBusy = true;
  if (event.data === "walk-in-close" && !reservationBusy) reservationDialog.close();
  if (event.data === "walk-in-saved") window.location.reload();
});
