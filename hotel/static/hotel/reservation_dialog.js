const reservationDialog = document.querySelector(".reservation-dialog");
const reservationFrame = reservationDialog.querySelector("[data-reservation-frame]");
const reservationError = reservationDialog.querySelector("[data-reservation-error]");
const reservationFallbacks = reservationDialog.querySelectorAll("[data-reservation-fallback]");
const reservationRestore = document.querySelector("[data-reservation-restore]");
let reservationBusy = false;
let reservationMinimized = false;

function closeReservationDialog() {
  reservationBusy = false;
  reservationMinimized = false;
  reservationRestore.hidden = true;
  if (reservationDialog.open) reservationDialog.close();
}

function restoreReservation() {
  reservationMinimized = false;
  reservationRestore.hidden = true;
  reservationDialog.showModal();
}

window.openReservationDialog = (link) => {
  if (!reservationDialog.showModal) {
    window.location.href = link.href;
    return;
  }
  if (reservationMinimized) {
    restoreReservation();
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
  reservationFallbacks.forEach((fallback) => { fallback.href = url.href; });
  if (link.hasAttribute("data-customer-modal")) {
    url.searchParams.set("popup", "1");
    reservationRestore.textContent = "MÜŞTERİ EKRANI";
  } else {
    url.searchParams.set("modal", "1");
    reservationRestore.textContent = "REZERVASYON EKRANI";
  }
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
  if (reservationMinimized || reservationDialog.open) return;
  reservationBusy = false;
  reservationDialog.classList.remove("is-maximized");
  reservationFrame.removeAttribute("src");
});
reservationRestore.addEventListener("click", restoreReservation);
reservationDialog.querySelector("[data-reservation-dismiss]").addEventListener("click", closeReservationDialog);
reservationFrame.addEventListener("load", () => {
  reservationBusy = false;
  if (!reservationDialog.open || !reservationFrame.hasAttribute("src")) return;

  let frameDocument;
  try {
    frameDocument = reservationFrame.contentDocument;
    // Same-origin application pages are valid popup content even when they
    // do not expose one of the older, screen-specific marker attributes.
    const hasApplicationContent = Boolean(
      frameDocument?.body &&
      (frameDocument.body.children.length > 0 || frameDocument.body.textContent.trim())
    );
    if (!frameDocument || !hasApplicationContent) {
      throw new Error("Popup içeriği yüklenemedi.");
    }

    frameDocument.addEventListener("click", (event) => {
      const closeLink = event.target.closest("[data-reservation-close], [data-walk-in-close]");
      if (!closeLink) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      event.stopPropagation();
      closeReservationDialog();
    }, true);

    // Reservation screens, room folios and other same-origin OTELSYS pages
    // should remain inside the modal; do not mistake an unknown marker for
    // an iframe failure and show the unwanted new-tab fallback.
    reservationFrame.hidden = false;
    reservationError.hidden = true;

    if (frameDocument.querySelector("[data-reservation-form], [data-walk-in-form]")) {
      reservationFrame.contentWindow.focusFirstEditable?.();
    }
  } catch (error) {
    reservationFrame.hidden = true;
    reservationError.hidden = false;
  }
});
window.addEventListener("message", (event) => {
  if (event.origin !== window.location.origin || event.source !== reservationFrame.contentWindow) return;
  if (event.data === "reservation-submitting" || event.data === "payment-submitting") reservationBusy = true;
  if (
    event.data === "walk-in-close" || event.data === "otelsys-customer-close"
    || event.data === "payment-close" || event.data === "reservation-close"
  ) {
    closeReservationDialog();
  }
  if (event.data === "payment-saved") {
    closeReservationDialog();
    window.location.reload();
  }
  if (event.data === "otelsys-customer-saved" && !reservationBusy) {
    closeReservationDialog();
    window.location.reload();
  }
  if (event.data === "reservation-minimize" && !reservationBusy && reservationDialog.open) {
    reservationMinimized = true;
    reservationDialog.close();
    reservationRestore.hidden = false;
    reservationRestore.focus();
  }
  if (event.data === "reservation-maximize" && !reservationBusy) {
    reservationDialog.classList.toggle("is-maximized");
    if (reservationDialog.classList.contains("is-maximized")) {
      reservationDialog.style.left = "0px";
      reservationDialog.style.top = "0px";
      reservationDialog.style.margin = "0";
      reservationDialog.style.inset = "0";
    } else {
      reservationDialog.style.removeProperty("inset");
      reservationDialog.style.removeProperty("margin");
    }
  }
  if (event.data === "walk-in-saved") window.location.reload();
});
