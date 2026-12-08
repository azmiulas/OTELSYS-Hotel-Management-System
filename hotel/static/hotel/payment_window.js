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

  const scaled = (value, places) => {
    if (!value) return 0n;
    if (!/^\d{1,20}(\.\d*)?$/.test(value)) return null;
    const [whole, fraction = ""] = value.split(".");
    if (fraction.length > places) return null;
    return BigInt(whole) * 10n ** BigInt(places) + BigInt((fraction + "0".repeat(places)).slice(0, places));
  };
  const roundDivide = (value, divisor) => (value + divisor / 2n) / divisor;
  const formatCents = (value) => `${value / 100n}.${String(value % 100n).padStart(2, "0")}`;
  const calculate = () => {
    const amountCents = scaled(amount.value, 2);
    const discountBps = scaled(discount.value, 2);
    const rateMicros = scaled(rate.value, 6);
    if (amountCents === null || discountBps === null || discountBps > 10000n || rateMicros === null) {
      totalCurrency.value = totalTry.value = postingAmount.value = "—";
    } else {
      const net = roundDivide(amountCents * (10000n - discountBps), 10000n);
      const inTry = roundDivide(net * rateMicros, 1000000n);
      const grossTry = roundDivide(amountCents * rateMicros, 1000000n);
      totalCurrency.value = `${formatCents(net)} ${currency.value}`;
      totalTry.value = `${formatCents(paymentForm.hasAttribute("data-gross-total") ? grossTry : inTry)} TL`;
      postingAmount.value = `${formatCents(inTry)} TL`;
    }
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
