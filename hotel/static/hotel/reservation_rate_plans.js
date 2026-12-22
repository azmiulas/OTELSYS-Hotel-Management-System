(() => {
  const form = document.querySelector("[data-reservation-form]");
  const planList = form?.querySelector("[data-room-type-plan-list]");
  const showRateError = (message) => {
    const error = form?.querySelector("[data-room-rate-error]");
    if (error) {
      error.textContent = error.dataset[message];
      error.hidden = false;
    }
  };
  const roomRateDraft = (row) => {
    const raw = row.querySelector("[data-room-daily-rates]")?.value;
    if (!raw) return null;
    let draft;
    try {
      draft = JSON.parse(raw);
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
    }
    if (!draft || typeof draft.enabled !== "boolean" || !Array.isArray(draft.rates)
        || typeof draft.channel_room_type !== "string"
        || draft.rates.some((rate) => !rate || typeof rate.service_date !== "string"
          || typeof rate.amount !== "string" || typeof rate.currency !== "string"
          || typeof rate.is_free !== "boolean")) {
      showRateError("invalidDraft");
      return {invalid: true, enabled: true, rates: []};
    }
    return draft;
  };

  if (form && planList) {
    const footer = form.querySelector("[data-room-total-footer]");
    const roomTypeField = form.elements.room_type;
    const roomCountField = form.elements.room_count;
    const guestCountField = form.elements.guest_count;
    const priceField = form.elements.price;
    const currencyField = form.elements.currency;
    const syncSingleRoomControl = (control, targetName) => {
      const target = form.elements.namedItem(targetName);
      if (!target || !control) return;
      control.addEventListener("change", () => {
        target.value = control.value;
        target.dispatchEvent(new Event("change", {bubbles: true}));
      });
    };
    for (const control of form.querySelectorAll("[data-single-room-field]")) {
      syncSingleRoomControl(control, control.dataset.singleRoomField);
    }
    for (const control of form.querySelectorAll("[data-single-room-date]")) {
      syncSingleRoomControl(control, control.dataset.singleRoomDate);
    }
    const restoredNewRows = JSON.parse(document.querySelector("#new-room-values")?.textContent || "[]");
    const legacyRates = JSON.parse(document.querySelector("#legacy-daily-rates")?.textContent || "{}") || {};
    const summary = form.querySelector("[data-daily-price-summary]");
    let exchangeRates = {TRY: 1};
    let exchangeRatesReady = false;
    let exchangeRateLoadFailed = false;
    const loadExchangeRates = async () => {
      try {
        const response = await fetch(form.dataset.ratesUrl, {
          credentials: "same-origin",
          headers: {Accept: "application/json"},
        });
        const result = await response.json();
        if (!response.ok || !result.rates || !Number.isFinite(Number(result.rates.EUR)) || Number(result.rates.EUR) <= 0) {
          throw new Error(result.error || "TCMB EUR/TL kuru alınamadı.");
        }
        exchangeRates = Object.fromEntries(Object.entries(result.rates)
          .map(([code, rate]) => [code, Number(rate)]));
        exchangeRates.TRY = 1;
        exchangeRatesReady = true;
        exchangeRateLoadFailed = false;
      } catch (_) {
        exchangeRateLoadFailed = true;
      }
      updateTotal();
    };
    const initialPlan = planList.querySelectorAll("[data-room-type-plan-row]")[0];
    const legacyPrice = initialPlan?.querySelector('[data-room-type-plan-field="price"]').value;
    const legacyCurrency = initialPlan?.querySelector('[data-room-type-plan-field="currency"]').value;
    let previewKey = 0;

    const rows = () => [...planList.querySelectorAll("[data-room-type-plan-row]")];
    // A single-room reservation uses the compact Oda-tab controls rather than
    // a data-room-stay row. Mirror those editable values back to the visible,
    // read-only Oda Tip price and recalculate immediately while the user types.
    for (const control of form.querySelectorAll(
      '[data-single-room-field="price"], [data-single-room-field="currency"]'
    )) {
      const syncSingleRoomPrice = () => {
        const fieldName = control.dataset.singleRoomField;
        const planField = rows()[0]?.querySelector(
          `[data-room-type-plan-field="${fieldName}"]`
        );
        // Keep all three representations in sync: the editable Oda-tab
        // control, the visible Oda Tip summary, and the parent reservation
        // fields submitted when the reservation is saved.
        if (planField && planField.value !== control.value) {
          planField.value = control.value;
          planField.dispatchEvent(new Event("input", {bubbles: true}));
          planField.dispatchEvent(new Event("change", {bubbles: true}));
        }
        const parentField = fieldName === "price" ? priceField
          : fieldName === "currency" ? currencyField : null;
        if (parentField && parentField.value !== control.value) {
          parentField.value = control.value;
          parentField.dispatchEvent(new Event("change", {bubbles: true}));
        }
        updateTotal();
      };
      control.addEventListener("input", syncSingleRoomPrice);
      control.addEventListener("change", syncSingleRoomPrice);
    }
    // Older/migrated reservations can have room-plan rows without a saved
    // room_type_plan_id. Resolve those rows only when the relation is
    // unambiguous: one plan in total, or one unique plan for that room type.
    const belongsToTypePlan = (stay, planRow) => {
      if (stay.dataset.typePlanId) return stay.dataset.typePlanId === planRow.dataset.planId;
      const roomType = (stay.dataset.roomType || "").trim().toLocaleUpperCase("tr-TR");
      const candidates = rows().filter((candidate) => {
        const candidateType = candidate.querySelector('[data-room-type-plan-field="room_type"]')?.value
          ?.trim().toLocaleUpperCase("tr-TR");
        return rows().length === 1 || (roomType && candidateType === roomType);
      });
      return candidates.length === 1 && candidates[0] === planRow;
    };
    const syncPriceMode = (row) => {
      if (planList.dataset.inhouseAddEnabled === "true") return;
      const price = row.querySelector('[data-room-type-plan-field="price"]');
      const indicator = row.querySelector("[data-price-mode-indicator]");
      if (!price || !indicator) return;
      const manual = price.value.trim() !== "";
      indicator.textContent = manual ? "M" : "R";
      indicator.classList.toggle("is-manual-price", manual);
    };
    if (planList.dataset.inhouseAddEnabled !== "true") {
      for (const row of rows()) syncPriceMode(row);
      planList.addEventListener("input", (event) => {
        if (event.target.matches('[data-room-type-plan-field="price"]')) {
          syncPriceMode(event.target.closest("[data-room-type-plan-row]"));
        }
      });
      planList.addEventListener("change", (event) => {
        if (event.target.matches('[data-room-type-plan-field="price"]')) {
          syncPriceMode(event.target.closest("[data-room-type-plan-row]"));
        }
      });
      planList.addEventListener("focusout", (event) => {
        if (event.target.matches('[data-room-type-plan-field="price"]')) {
          syncPriceMode(event.target.closest("[data-room-type-plan-row]"));
        }
      });
    }
    const updateRoomRows = () => {
      const body = form.querySelector("[data-room-assignment-rows]");
      const template = form.querySelector("[data-room-assignment-preview]");
      if (!body || !template) return;
      const previous = new Map([...body.querySelectorAll("[data-room-preview]")]
        .map((row) => [`${row.dataset.sourceKey}:${row.dataset.sourceIndex}`, row]));
      const used = new Set();
      const savedRows = [...body.querySelectorAll("[data-room-stay]")];
      // Mirror each selected room-type plan into its matching room-tab row.
      // This keeps the room type selected in the first tab visible in the assignment tab.
      for (const stay of savedRows) {
        const planRow = rows().find((item) => item.dataset.planId === stay.dataset.typePlanId);
        const typeCell = stay.querySelector('[data-room-value="room-type"]') || stay.cells[1];
        if (planRow && typeCell) {
          typeCell.textContent = planRow.querySelector('[data-room-type-plan-field="room_type"]').value;
        }
      }
      const primaryTypeCell = body.querySelector('[data-room-assignment-row] [data-room-value="room-type"]');
      if (primaryTypeCell) {
        primaryTypeCell.textContent = rows()[0]?.querySelector('[data-room-type-plan-field="room_type"]').value || "";
      }
      const savedCount = savedRows.length;
      const primary = body.querySelector("[data-primary-room]");
      const baseCount = savedCount || (primary ? 0 : 1);
      let position = baseCount;
      for (const [planIndex, planRow] of rows().entries()) {
        planRow.dataset.previewKey ||= String(++previewKey);
        const field = (name) => planRow.querySelector(`[data-room-type-plan-field="${name}"]`).value;
        const count = Number(field("room_count"));
        const guests = Number(field("guest_count"));
        if (!Number.isInteger(count) || count < 1 || count > 65535) continue;
        const assigned = savedRows.filter((row) => belongsToTypePlan(row, planRow));
        const existingCount = savedCount ? assigned.length : (planIndex === 0 ? baseCount : 0);
        const missing = Math.max(0, count - existingCount);
        const knownGuestCounts = assigned.every((row) => row.dataset.guestCount !== ""
          && Number.isInteger(Number(row.dataset.guestCount)));
        const existingGuests = savedCount
          ? (knownGuestCounts ? assigned.reduce((total, row) => total + Number(row.dataset.guestCount), 0) : null)
          : (existingCount ? Number(body.querySelector("[data-room-assignment-row]")?.dataset?.guestCount) : 0);
        const newGuests = existingGuests !== null && Number.isFinite(existingGuests) && guests >= existingGuests
          ? guests - existingGuests : null;
        const existingRows = savedCount ? assigned
          : existingCount ? [body.querySelector("[data-room-assignment-row]")] : [];
        let allocation = null;
        const existingTotal = existingRows.reduce((total, item) => total + Number(item?.dataset?.guestCount), 0);
        if ((missing || existingTotal !== guests) && Number.isInteger(guests) && guests >= 0
          && existingRows.length && existingRows.every((item) =>
          item?.dataset?.guestMin !== undefined && item.dataset.guestMin !== ""
          && Number.isInteger(Number(item.dataset.guestMin)))) {
          allocation = [...existingRows.map((item) => Number(item.dataset.guestMin)), ...Array(missing).fill(0)];
          if (allocation.reduce((total, value) => total + value, 0) <= guests) {
            while (allocation.reduce((total, value) => total + value, 0) < guests) {
              const lowest = Math.min(...allocation);
              allocation[allocation.indexOf(lowest)] += 1;
            }
            existingRows.forEach((item, index) => {
              item.dataset.previewGuestCount = String(allocation[index]);
            });
          } else {
            allocation = null;
            existingRows.forEach((item) => { delete item.dataset.previewGuestCount; });
          }
        } else {
          existingRows.forEach((item) => {
            if (item?.dataset) delete item.dataset.previewGuestCount;
          });
        }
        for (let index = 0; index < missing; index += 1) {
          position += 1;
          const key = String(position);
          let row = previous.get(`${planRow.dataset.previewKey}:${index}`);
          if (!row && position === 1 && primary?.querySelector) row = primary;
          const isNew = !row;
          row ||= template.content.firstElementChild.cloneNode(true);
          row.dataset.position = key;
          row.dataset.sourceKey = planRow.dataset.previewKey;
          row.dataset.sourceIndex = String(index);
          row.querySelector('[name="new_room_position"]').value = key;
          used.add(row);
          for (const cell of row.querySelectorAll("[data-preview-value]")) {
            const name = cell.dataset.previewValue;
            if (name === "guest_count") {
              const total = newGuests ?? guests;
              const divisor = newGuests === null ? count : missing;
              const slot = newGuests === null ? existingCount + index : index;
              cell.textContent = allocation ? allocation[existingCount + index]
                : Number.isInteger(total) && total >= 0
                  ? Math.floor(total / divisor) + (slot < total % divisor ? 1 : 0) : "";
            } else if (["room_type", "price", "currency"].includes(name)) {
              cell.textContent = field(name);
            } else {
              cell.textContent = form.elements[name].value;
            }
          }
          const initializing = isNew || row.dataset.initialized !== "true";
          const restored = initializing ? restoredNewRows.find((item) => item.position === key) : null;
          if (initializing && restored?.assigned_room_id) {
            const pickerValue = row.querySelector("[data-room-picker-value]");
            const display = row.querySelector("[data-room-number-display]");
            if (pickerValue) pickerValue.value = restored.assigned_room_id;
            if (display && restored.assigned_room_number) display.textContent = restored.assigned_room_number;
          }
          const nightly = row.querySelector("[data-room-daily-rates]");
          if (initializing && nightly) nightly.value = restored?.daily_rates || "";
          row.dataset.initialized = "true";
          for (const input of row.querySelectorAll("[data-preview-field]")) {
            const name = input.dataset.previewField;
            const source = ["price", "currency"].includes(name)
              ? planRow.querySelector(`[data-room-type-plan-field="${name}"]`) : form.elements[name];
            if (input.tagName === "SELECT" && (isNew || !input.options.length)) {
              for (const option of source.options) input.add(option.cloneNode(true));
            }
            if (isNew || input.dataset.lastDefault === undefined || input.value === input.dataset.lastDefault) {
              input.value = restored?.[name] ?? source.value;
            }
            input.dataset.lastDefault = source.value;
          }
          const dailyStatus = row.querySelector("[data-room-daily-rate-status]");
          const dailyDraft = roomRateDraft(row);
          if (dailyStatus) {
            const labels = document.querySelector("[data-daily-rate-form]").dataset;
            const fixed = Number(row.querySelector('[name="new_room_price"]').value) !== Number(field("price"))
              || row.querySelector('[name="new_room_currency"]').value !== field("currency");
            const enabled = dailyDraft ? dailyDraft.enabled
              : planRow.dataset.dailyRateEnabled === "true" && !fixed;
            dailyStatus.textContent = enabled ? labels.enabledLabel : labels.disabledLabel;
          }
          body.append(row);
        }
      }
      for (const row of previous.values()) {
        if (!used.has(row) && row.dataset.primaryRoom === undefined) row.remove();
      }
      if (!savedCount) {
        const firstPlan = rows()[0];
        const count = Number(firstPlan.querySelector('[data-room-type-plan-field="room_count"]').value);
        const guests = Number(firstPlan.querySelector('[data-room-type-plan-field="guest_count"]').value);
        const guestCell = body.querySelector('[data-room-value="guests"]');
        if (guestCell && Number.isInteger(count) && count > 0 && Number.isInteger(guests) && guests >= 0) {
          guestCell.textContent = Math.ceil(guests / count);
        }
      }
      form.querySelector("[data-room-preview-notice]").hidden = position <= (savedCount || 1);
      form.dispatchEvent?.(new Event("room-rows-updated"));
    };
    const updateRows = () => {
      const currentRows = rows();
      const plansReadOnly = planList.dataset.roomTypePlansReadonly === "true";
      currentRows.forEach((row) => {
        row.querySelector("[data-room-type-remove]").disabled = (plansReadOnly && planList.dataset.inhouseAddEnabled !== "true") || currentRows.length < 2;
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
      updateRoomRows();
      updateTotal();
    };

    const updateTotal = () => {
      const start = Date.parse(`${form.elements.check_in.value}T00:00:00Z`);
      const end = Date.parse(`${form.elements.check_out.value}T00:00:00Z`);
      const roomStays = [...form.querySelectorAll("[data-room-stay]")];
      const roomPreviews = [...form.querySelectorAll("[data-room-preview]")];
      let incomplete = false;
      const totals = new Map();
      const dailyRows = [];
      let totalTry = 0;
      let totalTryAvailable = true;
      for (const [planIndex, row] of rows().entries()) {
        const roomCount = Number(row.querySelector('[data-room-type-plan-field="room_count"]').value);
        const priceValue = row.querySelector('[data-room-type-plan-field="price"]').value;
        // Existing legacy reservations can store their nightly amount on the
        // parent reservation while the room-type plan price is blank.
        const parentPriceValue = priceField?.value?.trim() || "";
        const basePrice = priceValue.trim() !== "" ? Number(priceValue)
          : parentPriceValue !== "" ? Number(parentPriceValue) : NaN;
        const planCurrency = row.querySelector('[data-room-type-plan-field="currency"]').value;
        const currency = planCurrency || currencyField?.value || "";
        // A complete set of nightly rates can calculate the stay even when
        // the plan's fallback/base price is blank. The nightly loop below
        // validates the actual amount for every service date.
        if (!Number.isInteger(roomCount) || roomCount < 1 || !currency) {
          incomplete = true;
          continue;
        }
        const roomType = row.querySelector('[data-room-type-plan-field="room_type"]').value;
        const matchingRooms = roomStays.filter((stay) => belongsToTypePlan(stay, row));
        const matchingPreviews = roomPreviews.filter((stay) => stay.dataset.sourceKey === row.dataset.previewKey);
        if (roomStays.length && !row.dataset.planId && matchingRooms.length) {
          incomplete = true;
          continue;
        }
        const stays = matchingRooms.map((stay) => {
          const price = stay.querySelector('[name="room_price"]');
          const roomCurrency = stay.querySelector('[name="room_currency"]');
          const changed = price && roomCurrency && (
            price.value === "" || Number(price.value) !== Number(stay.dataset.savedPrice)
            || roomCurrency.value !== stay.dataset.savedCurrency
          );
          return {
            start: Date.parse(`${stay.querySelector('[name="check_in"]').value}T00:00:00Z`),
            end: Date.parse(`${stay.querySelector('[name="check_out"]').value}T00:00:00Z`),
            count: 1,
            price: changed ? (price.value === "" ? NaN : Number(price.value)) : basePrice,
            currency: changed ? roomCurrency.value : currency,
            fixedPrice: changed,
            draft: roomRateDraft(stay),
            roomType: stay.dataset.roomType || roomType,
            roomNumber: stay.querySelector('[name="assigned_room_id"]')?.selectedOptions?.[0]?.textContent
              || stay.dataset.roomNumber || "",
          };
        });
        for (const preview of matchingPreviews) {
          const value = preview.querySelector('[name="new_room_price"]').value;
          const price = value === "" ? NaN : Number(value);
          const roomCurrency = preview.querySelector('[name="new_room_currency"]').value;
          stays.push({
            start: Date.parse(`${preview.querySelector('[name="new_room_check_in"]').value}T00:00:00Z`),
            end: Date.parse(`${preview.querySelector('[name="new_room_check_out"]').value}T00:00:00Z`),
            count: 1, price, currency: roomCurrency,
            fixedPrice: price !== basePrice || roomCurrency !== currency,
            draft: roomRateDraft(preview),
            roomType,
            roomNumber: preview.querySelector("[data-room-number-display]")?.textContent || "",
          });
        }
        if (!roomStays.length && planIndex === 0 && !roomPreviews.some((preview) =>
          preview.dataset.position === "1"
        )) {
          stays.unshift({
            start, end, count: 1, price: basePrice, currency, roomType,
            roomNumber: form.querySelector("[data-room-number-display]")?.textContent || "",
          });
        }
        if (stays.length !== roomCount) {
          incomplete = true;
          continue;
        }
        for (const stay of stays) {
          const nights = (stay.end - stay.start) / 86400000;
          if (!Number.isInteger(nights) || nights < 1) {
            incomplete = true;
            continue;
          }
          const dailyEnabled = stay.draft ? stay.draft.enabled
            : row.dataset.dailyRateEnabled === "true" && !stay.fixedPrice;
          let rates = {};
          if (dailyEnabled || (!stay.draft && !stay.fixedPrice && row.dataset.planId)) {
            if (stay.draft) {
              rates = Object.fromEntries(stay.draft.rates.map((rate) => [rate.service_date, rate]));
            } else {
              try {
                rates = JSON.parse(row.dataset.dailyRates || "{}");
              } catch {
                rates = {};
              }
            }
          } else if (!row.dataset.planId && planIndex === 0 && !stay.draft && !stay.fixedPrice
              && priceValue === legacyPrice && currency === legacyCurrency) {
            rates = legacyRates;
          }
          for (let offset = 0; offset < nights; offset += 1) {
            const serviceDate = new Date(stay.start + offset * 86400000).toISOString().slice(0, 10);
            const rate = rates[serviceDate];
            // A saved nightly override wins. When no override exists,
            // use the room-plan nightly price as the default for that date.
            const raw = rate ? rate.amount : stay.price;
            const amount = raw === null || raw === "" ? NaN : Number(raw);
            const rateCurrency = rate?.currency || stay.currency;
            const valid = !stay.draft?.invalid && Number.isFinite(amount) && amount >= 0 && rateCurrency;
            if (!valid) incomplete = true;
            else {
              totals.set(rateCurrency, (totals.get(rateCurrency) || 0) + amount * stay.count);
              const rateToTry = rateCurrency === "TRY" ? 1 : exchangeRates[rateCurrency];
              if (!exchangeRatesReady && rateCurrency !== "TRY") {
                totalTryAvailable = false;
                incomplete = true;
              } else if (!Number.isFinite(rateToTry) || rateToTry <= 0) {
                totalTryAvailable = false;
                incomplete = true;
              } else {
                totalTry += amount * stay.count * rateToTry;
              }
            }
            const rateToTry = rateCurrency === "TRY" ? 1 : exchangeRates[rateCurrency];
            const tryAmount = valid && (rateCurrency === "TRY" || exchangeRatesReady)
              && Number.isFinite(rateToTry) && rateToTry > 0
              ? amount * stay.count * rateToTry : null;
            dailyRows.push({
              roomType: offset === 0 ? stay.roomType : "",
              roomNumber: offset === 0 ? stay.roomNumber : "",
              serviceDate, amount: valid ? amount : null, currency: valid ? rateCurrency : "",
              totalTry: tryAmount,
            });
          }
        }
      }
      if (roomStays.some((stay) => !rows().some((row) => row.dataset.planId === stay.dataset.typePlanId))) {
        incomplete = true;
      }
      const formatAmount = (amount) => new Intl.NumberFormat(document.documentElement.lang || "tr-TR", {
        minimumFractionDigits: 2, maximumFractionDigits: 2,
      }).format(amount);
      const totalText = incomplete || !totals.size ? "—" : [...totals].sort(([a], [b]) => a.localeCompare(b))
        .map(([currency, amount]) => `${formatAmount(amount)} ${currency === "TRY" ? "TL" : currency}`).join(" · ");
      const totalTryText = totalTryAvailable && !incomplete && totals.size
        ? `${formatAmount(totalTry)} TL` : "—";
      if (footer) footer.querySelector("[data-room-total]").textContent = incomplete ? "—" : [...totals].map(([currency, amount]) =>
        `${new Intl.NumberFormat(document.documentElement.lang || "tr-TR", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        }).format(amount)} ${currency}`).join(" · ");
      if (summary) {
        const body = summary.querySelector("[data-daily-price-body]");
        const rendered = dailyRows.map((entry) => {
          const tr = document.createElement("tr");
          tr.dataset.dailyPriceRow = "";
          tr.dataset.serviceDate = entry.serviceDate;
          const date = entry.serviceDate.split("-").reverse().join(".");
          const amount = entry.amount === null ? "—" : formatAmount(entry.amount);
          const tryAmount = entry.totalTry === null ? "—" : formatAmount(entry.totalTry);
          for (const value of [entry.roomType, entry.roomNumber, date, amount,
            entry.currency === "TRY" ? "TL" : entry.currency, amount, tryAmount]) {
            const td = document.createElement("td");
            td.textContent = value;
            tr.append(td);
          }
          return tr;
        });
        if (!rendered.length) {
          const tr = document.createElement("tr");
          const td = document.createElement("td");
          td.colSpan = 7;
          td.textContent = summary.dataset.emptyLabel;
          tr.append(td);
          rendered.push(tr);
        }
        body.replaceChildren(...rendered);
        for (const cell of summary.querySelectorAll("[data-daily-price-total]")) cell.textContent = `${totalText}${totalTryAvailable ? ` · ${totalTryText}` : ""}`;
        form.querySelector("[data-price-control-incomplete]").hidden = !incomplete;
        const warning = form.querySelector("[data-price-control-incomplete]");
        if (exchangeRateLoadFailed && [...totals.keys()].some((code) => code !== "TRY")) {
          warning.textContent = "TL karşılığı için TCMB döviz kuru alınamadı. Kur gelmeden kaydedemezsiniz.";
          warning.hidden = false;
        }
      }
    };

    form.addEventListener("submit", (event) => {
      const warning = form.querySelector("[data-price-control-incomplete]");
      if (warning && !warning.hidden) {
        event.preventDefault();
        warning.scrollIntoView({behavior: "smooth", block: "center"});
      }
    });
    loadExchangeRates();
    planList.addEventListener("input", updateRows);
    planList.addEventListener("change", updateRows);
    planList.addEventListener("click", (event) => {
      const addButton = event.target.closest("[data-room-type-add]");
      if (addButton) {
        const row = rows()[0].cloneNode(true);
        row.dataset.planId = "";
        delete row.dataset.previewKey;
        row.dataset.dailyRateEnabled = "false";
        row.dataset.dailyRates = "{}";
        row.querySelector("[data-price-mode-indicator]")?.classList.remove("is-manual-price");
        if (row.querySelector("[data-price-mode-indicator]")) row.querySelector("[data-price-mode-indicator]").textContent = "R";
        row.querySelector('[name="room_type_plan_id"]').value = "";
        for (const field of row.querySelectorAll("[data-room-type-plan-field]")) {
          if (field.tagName === "INPUT" && field.dataset.roomTypePlanField === "room_count") {
            field.value = "1";
          }
        }
        if (planList.dataset.inhouseAddEnabled === "true") {
          row.querySelector(".reservation-room-fields")?.removeAttribute("disabled");
          row.querySelectorAll("[data-room-type-plan-locked-value]").forEach((input) => input.remove());
        }
        row.querySelectorAll("[data-daily-rate-open]").forEach((button) => { button.disabled = true; });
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
        if (footer) footer.hidden = !["room-type", "rooms", "customers"].includes(tab.dataset.reservationTab);
      });
    }
    for (const field of [form.elements.check_in, form.elements.check_out]) {
      field.addEventListener("change", () => {
        updateRoomRows();
        updateTotal();
      });
    }
    for (const name of ["board", "credit_type", "payment_type"]) {
      form.elements[name].addEventListener("change", updateRoomRows);
    }
    form.querySelector("[data-room-assignment-rows]")?.addEventListener("input", (event) => {
      const target = event.target;
      if (["new_room_price", "new_room_currency", "room_price", "room_currency"].includes(target?.name)) {
        const row = target.closest("[data-room-preview], [data-room-stay]");
        const nightly = row?.querySelector("[data-room-daily-rates]");
        if (nightly) nightly.value = "";
        const status = row?.querySelector("[data-room-daily-rate-status]");
        if (status) status.textContent = document.querySelector("[data-daily-rate-form]").dataset.disabledLabel;

        // A room's base price/currency belongs to its mapped room-type plan.
        // Keep both tabs and every room sharing that plan in sync while editing.
        if (["room_price", "room_currency"].includes(target.name) && row?.dataset.typePlanId) {
          const planRow = rows().find((item) => item.dataset.planId === row.dataset.typePlanId);
          const fieldName = target.name === "room_price" ? "price" : "currency";
          const planField = planRow?.querySelector(`[data-room-type-plan-field="${fieldName}"]`);
          if (planField) {
            planField.value = target.value;
            for (const sibling of form.querySelectorAll("[data-room-stay]")) {
              if (sibling.dataset.typePlanId !== row.dataset.typePlanId) continue;
              const siblingField = sibling.querySelector(`[name="room_${fieldName}"]`);
              if (siblingField && siblingField !== target) siblingField.value = target.value;
              const siblingRates = sibling.querySelector("[data-room-daily-rates]");
              if (siblingRates) siblingRates.value = "";
            }
            updateRows();
          }
        } else if (["new_room_price", "new_room_currency"].includes(target.name)) {
          const planRow = rows().find((item) => item.dataset.previewKey === row?.dataset.sourceKey);
          const fieldName = target.name === "new_room_price" ? "price" : "currency";
          const planField = planRow?.querySelector(`[data-room-type-plan-field="${fieldName}"]`);
          if (planField) {
            planField.value = target.value;
            updateRows();
          }
        }
      }
      updateTotal();
    });
    form.querySelector("[data-room-assignment-rows]")?.addEventListener("change", () => {
      updateTotal();
      form.dispatchEvent?.(new Event("room-rows-updated"));
    });
    if (footer) {
      footer.hidden = !["room-type", "rooms", "customers"].includes(
        form.querySelector('[data-reservation-tab][aria-selected="true"]')?.dataset.reservationTab,
      );
    }
    updateRows();
  }

  const dialog = document.querySelector("[data-daily-rate-dialog]");
  const rateForm = dialog?.querySelector("[data-daily-rate-form]");
  const toggle = dialog?.querySelector("[data-daily-rate-toggle]");
  const channelRoomType = dialog?.querySelector("[data-channel-room-type]");
  const rateRows = dialog?.querySelector("[data-daily-rate-rows]");
  const rateTableWrap = dialog?.querySelector(".daily-rate-table-wrap");
  const confirmDialog = document.querySelector("[data-daily-rate-confirm]");
  if (!dialog || !rateForm || !toggle || !rateRows || !confirmDialog || !form || !planList) return;
  let activeRoomRow = null;
  const syncRateTableVisibility = () => {
    if (rateTableWrap) rateTableWrap.hidden = !toggle.checked;
  };

  const dateRange = (roomButton) => {
    const roomRow = roomButton?.closest("[data-room-preview], [data-room-stay]");
    const prefix = roomRow?.hasAttribute("data-room-preview") ? "new_room_" : "";
    const checkIn = roomRow ? roomRow.querySelector(`[name="${prefix}check_in"]`).value : form.elements.check_in.value;
    const checkOut = roomRow ? roomRow.querySelector(`[name="${prefix}check_out"]`).value : form.elements.check_out.value;
    const start = Date.parse(`${checkIn}T00:00:00Z`);
    const end = Date.parse(`${checkOut}T00:00:00Z`);
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return [];
    const dates = [];
    for (let timestamp = start; timestamp < end; timestamp += 86400000) {
      dates.push(new Date(timestamp).toISOString().slice(0, 10));
    }
    return dates;
  };

  const populateRates = (planRow, roomButton, draft) => {
    rateRows.replaceChildren();
    let savedRates = {};
    try {
      savedRates = JSON.parse(planRow.dataset.dailyRates || "{}");
    } catch {
      savedRates = {};
    }
    if (draft) savedRates = Object.fromEntries(draft.rates.map((rate) => [rate.service_date, rate]));
    for (const serviceDate of dateRange(roomButton)) {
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
      const roomCurrency = activeRoomRow?.querySelector('[name="new_room_currency"], [name="room_currency"]');
      currency.value = saved.currency || roomCurrency?.value || sourceCurrency.value;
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

      const freeFlag = document.createElement("input");
      freeFlag.type = "hidden";
      freeFlag.name = "rate_is_free";
      freeFlag.value = Number(price.value) === 0 && price.value !== "" ? "on" : "off";
      price.min = "0";
      price.addEventListener("input", () => {
        freeFlag.value = price.value !== "" && Number(price.value) === 0 ? "on" : "off";
      });
      priceCell.append(freeFlag);
      row.append(dateCell, currencyCell, priceCell);
      rateRows.append(row);
    }
    for (const control of rateRows.querySelectorAll("select, input")) {
      if (control.type !== "hidden") control.disabled = !toggle.checked;
    }

  };

  const openRateDialog = (planRow, roomButton = null) => {
    const roomRow = roomButton?.closest("[data-room-preview], [data-room-stay]");
    if (!planRow) return;
    if (!dateRange(roomButton).length) {
      showRateError("invalidDates");
      return;
    }
    activeRoomRow = roomRow || null;
    let draft = roomRow ? roomRateDraft(roomRow) : null;
    if (draft?.invalid) draft = null;
    rateForm.querySelector("[data-rate-plan-id]").value = planRow.dataset.planId;
    rateForm.querySelector("[data-rate-room-plan-id]").value = roomButton?.dataset.roomPlanId || "";
    channelRoomType.replaceChildren();
    const channelTypes = new Set([...planList.querySelectorAll("[data-room-type-plan-row]")]
      .map((row) => row.querySelector('[data-room-type-plan-field="room_type"]').value));
    for (const roomType of channelTypes) {
      const option = document.createElement("option");
      option.value = option.textContent = roomType;
      channelRoomType.add(option);
    }
    channelRoomType.value = draft?.channel_room_type
      || planRow.dataset.channelRoomType
      || planRow.querySelector('[data-room-type-plan-field="room_type"]').value;
    const price = roomRow?.querySelector('[name="new_room_price"], [name="room_price"]');
    const currency = roomRow?.querySelector('[name="new_room_currency"], [name="room_currency"]');
    const fixed = price && (Number(price.value) !== Number(planRow.querySelector('[data-room-type-plan-field="price"]').value)
      || currency.value !== planRow.querySelector('[data-room-type-plan-field="currency"]').value);
    toggle.checked = draft ? draft.enabled : planRow.dataset.dailyRateEnabled === "true" && !fixed;
    syncRateTableVisibility();
    dialog.querySelector("[data-daily-rate-close]").textContent = rateForm.dataset.applyLabel;
    populateRates(planRow, roomButton, draft);
    dialog.showModal();
  };

  planList.addEventListener("click", (event) => {
    const openButton = event.target.closest("[data-daily-rate-open]");
    if (!openButton || openButton.disabled) return;
    const planRow = openButton.closest("[data-room-type-plan-row]");
    if (!planRow) return;
    if (form.dataset.newReservation === "true") {
      const preview = [...form.querySelectorAll("[data-room-preview]")].find(
        (row) => row.dataset.sourceKey === planRow.dataset.previewKey,
      );
      const roomButton = preview?.querySelector("[data-new-room-daily-rate-open]");
      if (!roomButton) {
        showRateError("invalidDates");
        return;
      }
      openRateDialog(planRow, roomButton);
      return;
    }
    openRateDialog(planRow);
  });

  form.addEventListener("click", (event) => {
    const singleRoomRateButton = event.target.closest("[data-daily-rate-open]");
    if (singleRoomRateButton && !singleRoomRateButton.disabled && !planList.contains(singleRoomRateButton)) {
      const planRow = rows().find((row) => row.dataset.planId === singleRoomRateButton.dataset.planId);
      if (planRow) openRateDialog(planRow);
      return;
    }
    const button = event.target.closest("[data-room-daily-rate-open], [data-new-room-daily-rate-open]");
    if (!button) return;
    const roomRow = button.closest("[data-room-preview], [data-room-stay]");
    const planRow = [...planList.querySelectorAll("[data-room-type-plan-row]")]
      .find((row) => roomRow.hasAttribute("data-room-preview")
        ? row.dataset.previewKey === roomRow.dataset.sourceKey
        : row.dataset.planId === button.dataset.roomDailyRateOpen);
    if (planRow) {
      openRateDialog(planRow, button);
    }
  });

  toggle.addEventListener("change", () => {
    syncRateTableVisibility();
    for (const control of rateRows.querySelectorAll("select, input")) {
      if (control.type !== "hidden") {
        control.disabled = !toggle.checked;
      }
    }

  });

  const applyRates = () => {
    if (!activeRoomRow) {
      rateForm.requestSubmit();
      return;
    }
    if (!rateForm.reportValidity()) return;
    const payload = {
      enabled: toggle.checked, channel_room_type: channelRoomType.value,
      rates: toggle.checked ? [...rateRows.querySelectorAll("tr")].map((row) => ({
        service_date: row.querySelector('[name="service_date"]').value,
        currency: row.querySelector('[name="rate_currency"]').value,
        amount: row.querySelector('[name="rate_amount"]').value,
        is_free: row.querySelector('[name="rate_is_free"]').value === "on",
      })) : [],
    };
    const input = activeRoomRow.querySelector("[data-room-daily-rates]");
    input.value = JSON.stringify(payload);
    input.dispatchEvent(new Event("input", {bubbles: true}));
    activeRoomRow.querySelector("[data-room-daily-rate-status]").textContent = payload.enabled
      ? rateForm.dataset.enabledLabel : rateForm.dataset.disabledLabel;
    if (form.dataset.newReservation === "true" && activeRoomRow.hasAttribute("data-room-preview")) {
      const sourceKey = activeRoomRow.dataset.sourceKey;
      for (const sibling of form.querySelectorAll("[data-room-preview]")) {
        if (sibling === activeRoomRow || sibling.dataset.sourceKey !== sourceKey) continue;
        const siblingInput = sibling.querySelector("[data-room-daily-rates]");
        if (siblingInput) {
          siblingInput.value = JSON.stringify(payload);
          siblingInput.dispatchEvent(new Event("input", {bubbles: true}));
        }
        const siblingStatus = sibling.querySelector("[data-room-daily-rate-status]");
        if (siblingStatus) siblingStatus.textContent = payload.enabled
          ? rateForm.dataset.enabledLabel : rateForm.dataset.disabledLabel;
      }
    }
    form.querySelector("[data-room-rate-status]").hidden = false;
    form.querySelector("[data-room-rate-error]").hidden = true;
    dialog.close();
    activeRoomRow = null;
  };
  rateForm.addEventListener("submit", (event) => {
    if (activeRoomRow) {
      event.preventDefault();
      applyRates();
    }
  });
  dialog.querySelector("[data-daily-rate-cancel]").addEventListener("click", () => {
    // Cancel discards edits in the popup without changing the reservation draft.
    dialog.close();
    activeRoomRow = null;
  });

  dialog.querySelector("[data-daily-rate-top-close]").addEventListener("click", () => {
    // X discards the current, unapplied daily-rate edits.
    dialog.close();
    activeRoomRow = null;
  });

  dialog.querySelector("[data-daily-rate-close]").addEventListener("click", () => {
    if (!toggle.checked) {
      applyRates();
      return;
    }
    const missing = [...rateRows.querySelectorAll("tr")].find((row) => {
      const price = row.querySelector('[name="rate_amount"]');
      return price.value === "";
    });
    if (missing) {
      confirmDialog.showModal();
      return;
    }
    applyRates();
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
    const roomButton = dialog.dataset.openRoomId
      ? form.querySelector(`[data-room-daily-rate-open][data-room-plan-id="${CSS.escape(dialog.dataset.openRoomId)}"]`)
      : null;
    openRateDialog(planList.querySelector(`[data-room-type-plan-row][data-plan-id="${CSS.escape(initialPlanId)}"]`), roomButton);
  }
})();
