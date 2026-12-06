const paymentForm = document.querySelector("[data-payment-form]");
const embedded = window.parent !== window;
const notifyParent = (message) => {
  if (embedded) window.parent.postMessage(message, window.location.origin);
};

document.querySelectorAll("[data-close-payment]").forEach((link) => {
  link.addEventListener("click", (event) => {
    if (embedded) {
      event.preventDefault();
      notifyParent("payment-close");
    }
  });
});
if (document.querySelector("[data-payment-saved]")) notifyParent("payment-saved");
notifyParent("payment-ready");

if (paymentForm) {
  const amount = paymentForm.querySelector("#id_amount");
  const currency = paymentForm.querySelector("#id_currency");
  const rate = paymentForm.querySelector("#id_exchange_rate");
  const discount = paymentForm.querySelector("#id_discount_percent");
  const totalCurrency = paymentForm.querySelector("#id_total_currency");
  const totalTry = paymentForm.querySelector("#id_total_try");
  const postingAmount = paymentForm.querySelector("#id_posting_amount");
  const rateStatus = paymentForm.querySelector("[data-rate-status]");
  const saveButtons = paymentForm.querySelectorAll("[data-save-payment]");
  let rates = null;
  let rateReady = currency.value === "TRY";
  let submitting = false;

  const calculate = () => {
    const net = Math.round((Number(amount.value) || 0) * (1 - (Number(discount.value) || 0) / 100) * 100) / 100;
    const inTry = Math.round(net * (Number(rate.value) || 0) * 100) / 100;
    totalCurrency.value = `${net.toFixed(2)} ${currency.value}`;
    totalTry.value = `${inTry.toFixed(2)} TL`;
    postingAmount.value = `${inTry.toFixed(2)} TL`;
    saveButtons.forEach((button) => { button.disabled = submitting || (currency.value !== "TRY" && !rateReady); });
  };
  const updateRate = async () => {
    if (currency.value === "TRY") {
      rate.value = "1";
      rateReady = true;
      rateStatus.textContent = paymentForm.dataset.tryRate;
      calculate();
      return;
    }
    const selected = currency.value;
    rate.value = "";
    rateReady = false;
    rateStatus.textContent = paymentForm.dataset.rateLoading;
    calculate();
    try {
      if (!rates) {
        const response = await fetch(paymentForm.dataset.ratesUrl, {headers: {"Accept": "application/json"}});
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || paymentForm.dataset.rateError);
        rates = result;
      }
      if (currency.value !== selected) return;
      const selectedRate = rates.rates[selected];
      if (!selectedRate) throw new Error(paymentForm.dataset.currencyError.replace("{currency}", selected));
      rate.value = selectedRate;
      rateReady = true;
      const source = rates.is_fallback ? paymentForm.dataset.latestRate : paymentForm.dataset.currentRate;
      rateStatus.textContent = `${source} · ${paymentForm.dataset.dateLabel}: ${rates.published_date.split("-").reverse().join(".")}`;
    } catch (error) {
      if (currency.value === selected) rateStatus.textContent = error.message;
    }
    calculate();
  };
  currency.addEventListener("change", updateRate);
  paymentForm.addEventListener("input", calculate);
  paymentForm.addEventListener("submit", (event) => {
    if (submitting) {
      event.preventDefault();
      return;
    }
    submitting = true;
    notifyParent("payment-submitting");
    calculate();
  });
  if (currency.value !== "TRY") updateRate();
  calculate();
}
