document.querySelector("[data-print-folio]").addEventListener("click", () => window.print());
if (new URLSearchParams(window.location.search).get("print") === "1") {
  window.addEventListener("load", () => window.print(), { once: true });
}
