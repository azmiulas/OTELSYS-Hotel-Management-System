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
