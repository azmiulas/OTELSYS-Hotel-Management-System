(() => {
  const form = document.querySelector("[data-reservation-form]");
  const planList = form?.querySelector("[data-room-type-plan-list]");

  if (form && planList) {
    const footer = form.querySelector("[data-room-total-footer]");
    const roomTypeField = form.elements.room_type;
    const roomCountField = form.elements.room_count;
    const guestCountField = form.elements.guest_count;
    const priceField = form.elements.price;
    const currencyField = form.elements.currency;

    const rows = () => [...planList.querySelectorAll("[data-room-type-plan-row]")];
    const updateRows = () => {
      const currentRows = rows();
      currentRows.forEach((row) => {
        row.querySelector("[data-room-type-remove]").disabled = currentRows.length < 2;
      });
      roomTypeField.value = currentRows[0]?.querySelector('[data-room-type-plan-field="room_type"]').value || "";
      roomCountField.value = currentRows.reduce((total, row) =>
        total + Number(row.querySelector('[data-room-type-plan-field="room_count"]').value || 0), 0);
      guestCountField.value = currentRows.reduce((total, row) =>
        total + Number(row.querySelector('[data-room-type-plan-field="guest_count"]').value || 0), 0);
      priceField.value = currentRows[0]?.querySelector('[data-room-type-plan-field="price"]').value || "";
      currencyField.value = currentRows[0]?.querySelector('[data-room-type-plan-field="currency"]').value || "";
      for (const field of [roomTypeField, roomCountField, guestCountField, priceField, currencyField]) {
        field.dispatchEvent(new Event("change", { bubbles: true }));
      }
      updateTotal();
    };

    const updateTotal = () => {
      if (!footer) return;
      const start = Date.parse(`${form.elements.check_in.value}T00:00:00Z`);
      const end = Date.parse(`${form.elements.check_out.value}T00:00:00Z`);
      const nights = (end - start) / 86400000;
      const totals = new Map();
      for (const row of rows()) {
        const roomCount = Number(row.querySelector('[data-room-type-plan-field="room_count"]').value);
        const basePrice = Number(row.querySelector('[data-room-type-plan-field="price"]').value);
        const currency = row.querySelector('[data-room-type-plan-field="currency"]').value;
        if (!Number.isInteger(nights) || nights < 1 || !Number.isInteger(roomCount) || roomCount < 1 ||
            !Number.isFinite(basePrice) || basePrice < 0 || !currency) continue;
        let total = basePrice * nights * roomCount;
        if (row.dataset.dailyRateEnabled === "true") {
          try {
            const rates = JSON.parse(row.dataset.dailyRates || "{}");
            const nightlyDates = [];
            for (let timestamp = start; timestamp < end; timestamp += 86400000) {
              nightlyDates.push(new Date(timestamp).toISOString().slice(0, 10));
            }
            if (nightlyDates.every((serviceDate) => rates[serviceDate])) {
              for (const serviceDate of nightlyDates) {
                const rate = rates[serviceDate];
                const rateCurrency = rate.currency || currency;
                totals.set(rateCurrency, (totals.get(rateCurrency) || 0) +
                  Number(rate.amount) * roomCount);
              }
              continue;
            }
          } catch {
            // Invalid cached rates are ignored; the server remains authoritative.
          }
        }
        totals.set(currency, (totals.get(currency) || 0) + total);
      }
      footer.querySelector("[data-room-total]").textContent = [...totals].map(([currency, amount]) =>
        `${new Intl.NumberFormat(document.documentElement.lang || "tr-TR", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        }).format(amount)} ${currency}`).join(" · ");
    };

    planList.addEventListener("input", updateRows);
    planList.addEventListener("change", updateRows);
    planList.addEventListener("click", (event) => {
      const addButton = event.target.closest("[data-room-type-add]");
      if (addButton) {
        const row = rows()[0].cloneNode(true);
        row.dataset.planId = "";
        row.dataset.dailyRateEnabled = "false";
        row.dataset.dailyRates = "{}";
        row.querySelector('[name="room_type_plan_id"]').value = "";
        for (const field of row.querySelectorAll("[data-room-type-plan-field]")) {
          if (field.tagName === "INPUT") {
            field.value = field.dataset.roomTypePlanField === "room_count" ? "1" : "0";
          }
        }
        row.querySelector("[data-daily-rate-open]").disabled = true;
        planList.append(row);
        updateRows();
      }
      const removeButton = event.target.closest("[data-room-type-remove]");
      if (removeButton && rows().length > 1) {
        removeButton.closest("[data-room-type-plan-row]").remove();
        updateRows();
      }
    });

    for (const tab of form.querySelectorAll("[data-reservation-tab]")) {
      tab.addEventListener("click", () => {
        if (footer) footer.hidden = tab.dataset.reservationTab !== "room-type";
      });
    }
    for (const field of [form.elements.check_in, form.elements.check_out]) {
      field.addEventListener("change", updateTotal);
    }
    if (footer) {
      footer.hidden = form.querySelector('[data-reservation-tab][aria-selected="true"]')
        ?.dataset.reservationTab !== "room-type";
    }
    updateRows();
  }

  const dialog = document.querySelector("[data-daily-rate-dialog]");
  const rateForm = dialog?.querySelector("[data-daily-rate-form]");
  const toggle = dialog?.querySelector("[data-daily-rate-toggle]");
  const channelRoomType = dialog?.querySelector("[data-channel-room-type]");
  const rateRows = dialog?.querySelector("[data-daily-rate-rows]");
  const confirmDialog = document.querySelector("[data-daily-rate-confirm]");
  if (!dialog || !rateForm || !toggle || !rateRows || !confirmDialog || !form || !planList) return;

  const dateRange = () => {
    const start = Date.parse(`${form.elements.check_in.value}T00:00:00Z`);
    const end = Date.parse(`${form.elements.check_out.value}T00:00:00Z`);
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return [];
    const dates = [];
    for (let timestamp = start; timestamp < end; timestamp += 86400000) {
      dates.push(new Date(timestamp).toISOString().slice(0, 10));
    }
    return dates;
  };

  const populateRates = (planRow) => {
    rateRows.replaceChildren();
    let savedRates = {};
    try {
      savedRates = JSON.parse(planRow.dataset.dailyRates || "{}");
    } catch {
      savedRates = {};
    }
    for (const serviceDate of dateRange()) {
      const saved = savedRates[serviceDate] || {};
      const row = document.createElement("tr");
      const dateCell = document.createElement("td");
      const date = document.createElement("input");
      date.type = "text";
      const [year, month, day] = serviceDate.split("-");
      date.value = `${day}.${month}.${year}`;
      date.readOnly = true;
      date.setAttribute("aria-label", "Tarih");
      dateCell.append(date);
      const dateHidden = document.createElement("input");
      dateHidden.type = "hidden";
      dateHidden.name = "service_date";
      dateHidden.value = serviceDate;
      dateCell.append(dateHidden);

      const currencyCell = document.createElement("td");
      const currency = document.createElement("select");
      currency.name = "rate_currency";
      currency.setAttribute("aria-label", "Döviz");
      const sourceCurrency = planRow.querySelector('[data-room-type-plan-field="currency"]');
      for (const option of sourceCurrency.options) currency.add(option.cloneNode(true));
      currency.value = saved.currency || sourceCurrency.value;
      currencyCell.append(currency);

      const priceCell = document.createElement("td");
      const price = document.createElement("input");
      price.type = "number";
      price.name = "rate_amount";
      price.min = "0.01";
      price.max = "99999999.99";
      price.step = "0.01";
      price.value = saved.is_free ? "0" : (saved.amount || "");
      price.min = saved.is_free ? "0" : "0.01";
      price.setAttribute("aria-label", "Fiyat");
      priceCell.append(price);

      const freeCell = document.createElement("td");
      const freeFlag = document.createElement("input");
      freeFlag.type = "hidden";
      freeFlag.name = "rate_is_free";
      freeFlag.value = saved.is_free ? "on" : "off";
      const free = document.createElement("input");
      free.type = "checkbox";
      free.checked = Boolean(saved.is_free);
      free.setAttribute("aria-label", "Ücretsiz");
      free.addEventListener("change", () => {
        freeFlag.value = free.checked ? "on" : "off";
        price.readOnly = free.checked;
        price.min = free.checked ? "0" : "0.01";
        price.value = free.checked ? "0" : "";
      });
      freeCell.append(free, freeFlag);
      row.append(dateCell, currencyCell, priceCell, freeCell);
      rateRows.append(row);
    }
    for (const control of rateRows.querySelectorAll("select, input")) {
      if (control.type !== "hidden") control.disabled = !toggle.checked;
    }
    for (const row of rateRows.querySelectorAll("tr")) {
      row.querySelector('[name="rate_amount"]').readOnly =
        row.querySelector('input[type="checkbox"]').checked;
    }
  };

  const openRateDialog = (planRow) => {
    if (!planRow?.dataset.planId) return;
    rateForm.querySelector("[data-rate-plan-id]").value = planRow.dataset.planId;
    channelRoomType.value = planRow.dataset.channelRoomType;
    toggle.checked = planRow.dataset.dailyRateEnabled === "true";
    populateRates(planRow);
    dialog.showModal();
  };

  planList.addEventListener("click", (event) => {
    const openButton = event.target.closest("[data-daily-rate-open]");
    if (openButton && !openButton.disabled) {
      openRateDialog(openButton.closest("[data-room-type-plan-row]"));
    }
  });

  toggle.addEventListener("change", () => {
    for (const control of rateRows.querySelectorAll("select, input")) {
      if (control.type !== "hidden") {
        control.disabled = !toggle.checked;
      }
    }
    for (const row of rateRows.querySelectorAll("tr")) {
      row.querySelector('[name="rate_amount"]').readOnly =
        row.querySelector('input[type="checkbox"]').checked;
    }
  });

  dialog.querySelector("[data-daily-rate-close]").addEventListener("click", () => {
    if (!toggle.checked) {
      rateForm.requestSubmit();
      return;
    }
    const missing = [...rateRows.querySelectorAll("tr")].find((row) => {
      const price = row.querySelector('[name="rate_amount"]');
      const free = row.querySelector('input[type="checkbox"]');
      return !free.checked && (!price.value || Number(price.value) <= 0);
    });
    if (missing) {
      confirmDialog.showModal();
      return;
    }
    rateForm.requestSubmit();
  });
  confirmDialog.querySelector("[data-rate-confirm-return]").addEventListener("click", () => {
    confirmDialog.close();
    rateRows.querySelector('input[name="rate_amount"]:not(:disabled)')?.focus();
  });
  confirmDialog.querySelector("[data-rate-confirm-close]").addEventListener("click", () => {
    confirmDialog.close();
    dialog.close();
  });

  const initialPlanId = dialog.dataset.openPlanId;
  if (initialPlanId) {
    openRateDialog(planList.querySelector(`[data-room-type-plan-row][data-plan-id="${CSS.escape(initialPlanId)}"]`));
  }
})();
