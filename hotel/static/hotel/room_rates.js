(() => {
  const panel = document.querySelector("[data-room-rates]");
  if (!panel) return;

  const status = panel.querySelector("[data-rate-status]");
  const list = panel.querySelector("[data-rate-list]");
  const loadButton = panel.querySelector("[data-load-rates]");
  const currencies = ["USD", "EUR", "GBP", "CHF", "AUD", "CAD"];
  const bulletinDate = (value) => value.split("-").reverse().join(".");

  loadButton?.addEventListener("click", async () => {
    if (loadButton.disabled) return;
    loadButton.disabled = true;
    status.hidden = false;
    status.textContent = "Kurlar yükleniyor...";
    try {
      const response = await fetch(panel.dataset.ratesUrl, {
        headers: {"Accept": "application/json"},
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || panel.dataset.error);

      const fragment = document.createDocumentFragment();
      currencies.forEach((code) => {
        const value = Number(result.rates[code]);
        if (!Number.isFinite(value)) {
          throw new Error(panel.dataset.currencyError.replace("{currency}", code));
        }
        const item = document.createElement("span");
        item.className = "room-rate";
        const currency = document.createElement("strong");
        currency.textContent = code;
        const rate = document.createElement("span");
        rate.textContent = `${value.toFixed(5)} TL`;
        item.append(currency, rate);
        fragment.append(item);
      });
      list.replaceChildren(fragment);
      status.textContent = `${result.is_fallback ? panel.dataset.latest : panel.dataset.source} · ${panel.dataset.dateLabel}: ${bulletinDate(result.published_date)}`;
      loadButton.hidden = true;
    } catch (error) {
      status.textContent = error.message || panel.dataset.error;
      loadButton.disabled = false;
    }
  });
})();