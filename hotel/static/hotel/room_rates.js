(() => {
  const panel = document.querySelector("[data-room-rates]");
  if (!panel) return;

  const status = panel.querySelector("[data-rate-status]");
  const list = panel.querySelector("[data-rate-list]");
  const currencies = ["USD", "EUR", "GBP", "CHF", "AUD", "CAD"];
  const bulletinDate = (value) => value.split("-").reverse().join(".");

  fetch(panel.dataset.ratesUrl, {headers: {"Accept": "application/json"}})
    .then(async (response) => {
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "TCMB kurları alınamadı.");

      currencies.forEach((code) => {
        const value = Number(result.rates[code]);
        if (!Number.isFinite(value)) throw new Error(`${code} kuru alınamadı.`);

        const item = document.createElement("span");
        item.className = "room-rate";
        const currency = document.createElement("strong");
        currency.textContent = code;
        const rate = document.createElement("span");
        rate.textContent = `${value.toFixed(5)} TL`;
        item.append(currency, rate);
        list.append(item);
      });

      status.textContent = `${result.is_fallback ? "Son yayımlanan kur" : "TCMB döviz alış"} · Bülten tarihi: ${bulletinDate(result.published_date)}`;
    })
    .catch((error) => {
      status.textContent = error.message || "TCMB kurları alınamadı.";
    });
})();
