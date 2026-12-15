(() => {
  const dialog = document.querySelector("[data-nightly-dialog]");
  if (!dialog) return;

  const form = dialog.querySelector("[data-nightly-form]");
  const rows = dialog.querySelector("[data-nightly-rows]");
  const enabled = dialog.querySelector("[data-nightly-enabled]");
  const channel = dialog.querySelector("[data-nightly-channel]");
  const summary = dialog.querySelector("[data-nightly-summary]");
  const message = dialog.querySelector("[data-nightly-message]");
  const save = dialog.querySelector("[data-nightly-save]");
  let endpoint = "";
  let currency = "TRY";
  let busy = false;

  form.addEventListener("submit", (event) => event.preventDefault());

  const csrf = () => form.querySelector("[name=csrfmiddlewaretoken]")?.value || "";
  const showMessage = (text, error = false) => {
    message.textContent = text || "";
    message.classList.toggle("is-error", error);
    message.classList.toggle("is-success", Boolean(text) && !error);
  };
  const setBusy = (value) => {
    busy = value;
    save.disabled = value;
    save.textContent = value ? "Kaydediliyor…" : "Uygula";
  };
  const syncEnabled = () => {
    rows.querySelectorAll("[data-nightly-amount]").forEach((input) => {
      input.disabled = !enabled.checked;
    });
  };
  const renderRows = (nights) => {
    rows.replaceChildren();
    nights.forEach((night) => {
      const tr = document.createElement("tr");
      const dateCell = document.createElement("td");
      const currencyCell = document.createElement("td");
      const amountCell = document.createElement("td");
      const input = document.createElement("input");
      dateCell.textContent = night.date.split("-").reverse().join(".");
      currencyCell.textContent = currency;
      input.type = "number";
      input.min = "0.01";
      input.step = "0.01";
      input.inputMode = "decimal";
      input.placeholder = "0,00";
      input.value = night.amount || "";
      input.dataset.nightlyAmount = "";
      input.dataset.date = night.date;
      input.setAttribute("aria-label", dateCell.textContent + " " + currency + " fiyatı");
      amountCell.append(input);
      tr.append(dateCell, currencyCell, amountCell);
      rows.append(tr);
    });
    if (!nights.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 3;
      td.textContent = "Rezervasyonda fiyat girilecek gece bulunmuyor.";
      tr.append(td);
      rows.append(tr);
    }
    syncEnabled();
  };

  const open = async (button) => {
    endpoint = button.dataset.endpoint || "";
    if (!endpoint) return;
    showMessage("");
    summary.textContent = "Rezervasyon fiyatları yükleniyor…";
    rows.innerHTML = '<tr><td colspan="3">Yükleniyor…</td></tr>';
    enabled.checked = false;
    channel.value = "ECO";
    if (!dialog.open) dialog.showModal();
    try {
      const response = await fetch(endpoint, {
        credentials: "same-origin",
        headers: {"Accept": "application/json"}
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.message || "Fiyat bilgileri alınamadı.");
      currency = data.currency || "TRY";
      enabled.checked = Boolean(data.enabled);
      channel.value = data.channel || "ECO";
      summary.textContent = "Rezervasyon No: " + data.reservation + " · Döviz: " + currency;
      renderRows(data.nights || []);
    } catch (error) {
      summary.textContent = "";
      rows.innerHTML = "";
      showMessage(error.message || "Fiyat bilgileri yüklenemedi.", true);
    }
  };

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-nightly-open]");
    if (!button) return;
    event.preventDefault();
    open(button);
  });

  dialog.querySelectorAll("[data-nightly-close]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!busy) dialog.close();
    });
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog && !busy) dialog.close();
  });
  enabled.addEventListener("change", () => {
    syncEnabled();
    showMessage("");
  });

  save.addEventListener("click", async () => {
    if (busy || !endpoint) return;
    const nights = [...rows.querySelectorAll("[data-nightly-amount]")].map((input) => ({
      date: input.dataset.date,
      amount: input.value.trim()
    }));
    setBusy(true);
    showMessage("");
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrf(),
          "X-Requested-With": "XMLHttpRequest",
          "Accept": "application/json"
        },
        body: JSON.stringify({
          enabled: enabled.checked,
          channel: channel.value,
          nights
        })
      });
      const result = await response.json();
      if (!response.ok || !result.success) throw new Error(result.message || "Günlük fiyatlar kaydedilemedi.");
      showMessage(result.message || "Günlük fiyatlar kaydedildi.");
      window.setTimeout(() => dialog.close(), 500);
    } catch (error) {
      showMessage(error.message || "Kayıt sırasında hata oluştu.", true);
    } finally {
      setBusy(false);
    }
  });
})();
