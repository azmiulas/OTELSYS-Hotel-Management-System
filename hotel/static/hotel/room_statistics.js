(() => {
  const dialog = document.querySelector("[data-room-statistics]");
  if (!dialog) return;

  const currencySelect = dialog.querySelector("[data-statistics-currency]");
  const currencyLabel = dialog.querySelector(".room-statistics-currency-current");
  const openButton = document.querySelector("[data-statistics-open]");
  let requestVersion = 0;

  const format = (value, currency) => {
    if (value === null || value === undefined || value === "") return "—";
    const number = Number(value);
    if (!Number.isFinite(number)) return "—";
    return new Intl.NumberFormat("tr-TR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2
    }).format(number) + " " + currency;
  };

  const setValue = (key, value) => {
    const output = dialog.querySelector('[data-financial="' + key + '"]');
    if (output) output.textContent = value;
  };

  const load = async () => {
    const version = ++requestVersion;
    const currency = currencySelect?.value || "EUR";
    if (currencyLabel) currencyLabel.textContent = currency;
    const url = new URL(dialog.dataset.financialUrl, window.location.origin);
    url.searchParams.set("currency", currency);
    try {
      let data = null;
      // TCMB refresh runs server-side in the background. Poll briefly only while
      // this statistics dialog is open; never hold up the room dashboard.
      for (let attempt = 0; attempt < 4; attempt += 1) {
        const response = await fetch(url, {
          headers: { "X-Requested-With": "XMLHttpRequest" },
          credentials: "same-origin",
          cache: "no-store"
        });
        if (!response.ok) throw new Error("İstatistik verileri alınamadı.");
        data = await response.json();
        if (version !== requestVersion) return;
        if (!data.rate_refresh_pending && !data.rate_is_fallback) break;
        if (attempt < 3) {
          setValue("exchange-rate", "TCMB kuru güncelleniyor...");
          await new Promise((resolve) => setTimeout(resolve, 1200));
        }
      }
      if (version !== requestVersion) return;
      setValue("room-revenue", format(data.room_revenue_try, "TRY"));
      setValue("reservation-revenue", format(data.reservation_revenue_try, "TRY"));
      setValue("total-revenue", format(data.total_revenue_try, "TRY"));
      setValue("room-revenue-currency", format(data.room_revenue, currency));
      setValue("average-room-rate-try", format(data.average_room_rate_try, "TRY"));
      setValue("average-room-rate", format(data.average_room_rate, currency));
      setValue("average-guest-rate-try", format(data.average_guest_rate_try, "TRY"));
      setValue("average-guest-rate", format(data.average_guest_rate, currency));
      const rateLabel = data.exchange_rate
        ? format(data.exchange_rate, "TRY")
        : "Kur alınamadı";
      setValue(
        "exchange-rate",
        data.rate_is_fallback ? rateLabel + " · Son yayımlanan kur" : rateLabel
      );
    } catch (error) {
      if (version !== requestVersion) return;
      [
        "room-revenue", "reservation-revenue", "total-revenue", "room-revenue-currency",
        "average-room-rate-try", "average-room-rate", "average-guest-rate-try",
        "average-guest-rate", "exchange-rate"
      ].forEach((key) => setValue(key, "—"));
      dialog.dataset.financialError = error.message || "İstatistik verileri alınamadı.";
    }
  };

  openButton?.addEventListener("click", load);
  currencySelect?.addEventListener("change", load);
  dialog.addEventListener("close", () => { requestVersion += 1; });
  if (dialog.open) load();
})();
