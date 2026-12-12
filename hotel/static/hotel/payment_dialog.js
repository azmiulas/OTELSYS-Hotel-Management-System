const paymentDialog = document.querySelector(".payment-dialog");
const paymentFrame = paymentDialog.querySelector("[data-payment-frame]");
const paymentError = paymentDialog.querySelector("[data-payment-frame-error]");
const paymentFallback = paymentDialog.querySelector("[data-payment-fallback]");
const defaultPaymentTitle = paymentFrame.title;
let paymentBusy = false;

document.addEventListener("click", (event) => {
  const shortcut = event.target.closest("[data-posting-shortcut]");
  if (shortcut && !shortcut.disabled && !event.defaultPrevented && event.button === 0 &&
      !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
    const selected = document.querySelector(".room-card.is-selected");
    if (selected) {
      event.preventDefault();
      const link = selected.closest(".room-card-wrap").querySelector("[data-room-posting]");
      if (link) link.click();
    }
    return;
  }
  const link = event.target.closest("a[data-payment-modal]");
  if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || !paymentDialog.showModal) return;
  event.preventDefault();
  document.querySelectorAll(".room-actions[open]").forEach((menu) => { menu.open = false; });
  const url = new URL(link.href, window.location.href);
  const title = link.dataset.checkoutModal ? "Checkout" : (link.dataset.modalTitle || defaultPaymentTitle);
  paymentFrame.title = title;
  paymentDialog.setAttribute("aria-label", title);
  const isPosting = Boolean(link.dataset.modalTitle) && !link.dataset.checkoutModal;
  paymentDialog.classList.toggle("is-posting", isPosting);
  paymentDialog.classList.toggle("is-checkout", Boolean(link.dataset.checkoutModal));
  paymentError.querySelector("[data-payment-error-text]").hidden = isPosting;
  paymentError.querySelector("[data-posting-error-text]").hidden = !isPosting;
  paymentFallback.textContent = isPosting ? paymentFallback.dataset.postingLabel : paymentFallback.dataset.paymentLabel;
  paymentFallback.href = url.href;
  url.searchParams.set("modal", "1");
  paymentError.hidden = true;
  paymentFrame.hidden = false;
  paymentFrame.src = url.href;
  paymentDialog.showModal();
});

paymentDialog.addEventListener("cancel", (event) => {
  if (paymentBusy) event.preventDefault();
});
paymentDialog.addEventListener("close", () => {
  paymentBusy = false;
  paymentDialog.classList.remove("is-posting", "is-checkout");
  paymentFrame.removeAttribute("src");
});
paymentFrame.addEventListener("load", () => {
  paymentBusy = false;
  if (!paymentDialog.open || !paymentFrame.hasAttribute("src")) return;
  try {
    if (paymentFrame.contentDocument?.querySelector("[data-payment-form]")) {
      paymentFrame.contentWindow.focusFirstEditable?.();
      return;
    }
    if (paymentFrame.contentDocument?.querySelector(".payment-result")) return;
  } catch (error) {
    // The fallback below also covers a frame blocked by the browser.
  }
  paymentFrame.hidden = true;
  paymentError.hidden = false;
});
paymentDialog.querySelector("[data-payment-dismiss]").addEventListener("click", () => paymentDialog.close());
window.addEventListener("message", (event) => {
  if (event.origin !== window.location.origin || event.source !== paymentFrame.contentWindow) return;
  if (event.data === "payment-submitting") paymentBusy = true;
  if (event.data === "payment-ready") paymentBusy = false;
  if (event.data === "payment-close" && !paymentBusy) paymentDialog.close();
  if (event.data === "payment-saved") window.location.reload();
});
