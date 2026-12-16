document.querySelector("[data-print-folio]")?.addEventListener("click", () => window.print());
document.querySelector("[data-folio-preview-close]")?.addEventListener("click", () => {
  window.parent.postMessage({ type: "cash-folio-close" }, window.location.origin);
});


const canvas = document.querySelector(".preview-canvas");
const paper = document.querySelector(".preview-paper");

function fitA4Preview() {
  if (!canvas || !paper) return;
  paper.style.transform = "none";
  canvas.style.height = "";
  const available = canvas.clientWidth;
  const naturalWidth = paper.offsetWidth;
  const scale = window.matchMedia("(max-width: 700px)").matches
    ? Math.min(1, available / naturalWidth)
    : 1;
  paper.style.transformOrigin = "top left";
  paper.style.transform = scale < 1 ? `scale(${scale})` : "none";
  paper.style.marginLeft = scale < 1 ? "0" : "auto";
  paper.style.marginRight = scale < 1 ? "0" : "auto";
  canvas.style.height = `${paper.offsetHeight * scale + 20}px`;
}

if (canvas && paper) {
  fitA4Preview();
  if ("ResizeObserver" in window) new ResizeObserver(fitA4Preview).observe(canvas);
  window.addEventListener("resize", fitA4Preview);
}
if (new URLSearchParams(window.location.search).get("print") === "1") {
  window.addEventListener("load", () => window.print(), { once: true });
}


// Open the existing reservation editor above the folio preview.
const reservationDialog = document.querySelector("[data-preview-reservation-dialog]");
const reservationFrame = reservationDialog?.querySelector("[data-preview-reservation-frame]");
const reservationOpen = document.querySelector("[data-folio-preview-reservation]");
const reservationClose = reservationDialog?.querySelector("[data-preview-reservation-close]");
const closeReservation = () => {
  if (reservationDialog?.open) reservationDialog.close();
};
reservationOpen?.addEventListener("click", () => {
  if (!reservationDialog || !reservationFrame) return;
  const url = new URL(reservationOpen.dataset.url, window.location.href);
  url.searchParams.set("modal", "1");
  reservationFrame.src = url.href;
  if (!reservationDialog.open) reservationDialog.showModal();
});
reservationClose?.addEventListener("click", closeReservation);
reservationDialog?.addEventListener("click", event => {
  if (event.target === reservationDialog) closeReservation();
});
reservationDialog?.addEventListener("close", () => {
  if (reservationFrame) reservationFrame.src = "about:blank";
});
window.addEventListener("message", event => {
  if (event.origin !== window.location.origin || event.source !== reservationFrame?.contentWindow) return;
  if (event.data === "reservation-close") closeReservation();
});
