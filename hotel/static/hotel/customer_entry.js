(() => {
  const sendPopupMessage = message => {
    if (window.parent !== window) window.parent.postMessage(message, location.origin);
  };
  document.querySelectorAll("[data-customer-popup-close]").forEach(button => {
    button.addEventListener("click", () => sendPopupMessage("otelsys-customer-close"));
  });
  document.querySelector("[data-customer-minimize]")?.addEventListener("click", () => {
    sendPopupMessage("reservation-minimize");
  });
  document.querySelector("[data-customer-maximize]")?.addEventListener("click", () => {
    sendPopupMessage("reservation-maximize");
  });
  const provinces = document.querySelector("#id_registry_province");
  const districts = document.querySelector("#id_registry_district");
  const locations = JSON.parse(document.querySelector("#turkey-districts").textContent);
  provinces.addEventListener("change", () => {
    const empty = districts.options[0].cloneNode(true);
    districts.replaceChildren(empty);
    for (const district of locations[provinces.value] || []) {
      districts.add(new Option(district, district));
    }
  });

  // Mobile keyboards: use telephone keypad for phone, numeric keypad for numeric identifiers.
  const phoneField = document.querySelector("#id_phone");
  if (phoneField) {
    phoneField.setAttribute("type", "tel");
    phoneField.setAttribute("inputmode", "tel");
    phoneField.setAttribute("autocomplete", "tel");
  }
  for (const name of [
    "turkish_identity_number", "tax_number", "volume_number",
    "family_number", "sequence_number",
  ]) {
    const field = document.querySelector(`#id_${name}`);
    if (!field) continue;
    field.setAttribute("inputmode", "numeric");
    field.setAttribute("pattern", "[0-9]*");
    field.setAttribute("autocomplete", "off");
  }
  const discountField = document.querySelector("#id_discount_percent");
  if (discountField) discountField.setAttribute("inputmode", "decimal");

  const form = document.querySelector("#customer-form");
  // Keep the customer title and gender in sync as soon as a title is chosen.
  const titleField = form?.querySelector("select[name='title'], #id_title");
  const genderField = form?.querySelector("select[name='gender'], #id_gender");
  function syncGenderFromTitle() {
    if (!titleField || !genderField) return;
    const title = String(titleField.value || titleField.selectedOptions?.[0]?.textContent || "")
      .trim().toLocaleLowerCase("tr-TR").replace(/[.\\s]/g, "");
    const target = (title === "bayan" || title === "mrs") ? "kadın"
      : (title === "bay" || title === "mr") ? "erkek" : "";
    if (!target) return;
    const matchingOption = Array.from(genderField.options).find(option => {
      const value = String(option.value || "").trim().toLocaleLowerCase("tr-TR");
      const label = String(option.textContent || "").trim().toLocaleLowerCase("tr-TR");
      return value === target || label === target;
    });
    if (!matchingOption || genderField.value === matchingOption.value) return;
    genderField.value = matchingOption.value;
    genderField.dispatchEvent(new Event("input", {bubbles: true}));
    genderField.dispatchEvent(new Event("change", {bubbles: true}));
  }
  if (titleField && genderField) {
    // Native select controls commit their selection on change; capture it at form level too.
    titleField.addEventListener("input", syncGenderFromTitle);
    titleField.addEventListener("change", syncGenderFromTitle);
    titleField.addEventListener("blur", syncGenderFromTitle);
    titleField.addEventListener("keydown", event => {
      if (event.key === "Tab" && !event.shiftKey) syncGenderFromTitle();
    });
    form.addEventListener("change", event => {
      if (event.target === titleField) syncGenderFromTitle();
    }, true);
  }
  const customerId = form.querySelector('input[name="customer"]');
  const deleteButton = document.querySelector("[data-customer-delete]");
  const deleteForm = document.querySelector("#customer-delete-form");
  function setDeleteTarget(id) {
    const validId = Boolean(id && /^\d+$/.test(String(id)) && Number(id) > 0);
    deleteButton.disabled = !validId;
    if (validId) {
      const target = form.dataset.deleteUrlTemplate.replace(/0\/$/, String(id) + "/");
      deleteForm.action = target + (new URLSearchParams(location.search).get("popup") === "1" ? "?popup=1" : "");
    } else {
      deleteForm.action = form.dataset.deleteUrlTemplate;
    }
  }
  setDeleteTarget(customerId.value);
  deleteForm.addEventListener("submit", event => {
    const firstName = form.querySelector("#id_first_name")?.value?.trim() || "";
    const lastName = form.querySelector("#id_last_name")?.value?.trim() || "";
    const fullName = [firstName, lastName].filter(Boolean).join(" ") || "Bu müşteri";
    if (deleteButton.disabled || !customerId.value || !window.confirm(
      fullName + " adlı müşteri kaydı silinecektir. Emin misiniz? Rezervasyon ve konaklama geçmişi korunacak; müşteri detayları ve fotoğrafı silinecektir."
    )) event.preventDefault();
  });
  const tcField = form.querySelector("#id_turkish_identity_number");
  const documentField = form.querySelector("#id_document_number");
  const documentTypeField = form.querySelector("#id_document_type");
  const nationalityField = form.querySelector("#id_nationality");
  const genderIdentityField = form.querySelector("#id_gender");
  const birthDateField = form.querySelector("#id_birth_date");
  if (birthDateField) {
    // Never let the browser turn this into an ISO native date input:
    // the customer form uses the hotel's DD.MM.YYYY format.
    birthDateField.type = "text";
    const isoDate = birthDateField.value.match(/^(\\d{4})-(\\d{2})-(\\d{2})$/);
    if (isoDate) birthDateField.value = `${isoDate[3]}.${isoDate[2]}.${isoDate[1]}`;
    birthDateField.setAttribute("inputmode", "numeric");
    birthDateField.setAttribute("pattern", "[0-9]{2}\\.[0-9]{2}\\.[0-9]{4}");
    birthDateField.setAttribute("maxlength", "10");
    birthDateField.setAttribute("autocomplete", "off");
    birthDateField.setAttribute("placeholder", "GG.AA.YYYY");
  }

  function normalizedCompactBirthDate(value) {
    const digits = String(value || "").replace(/\D/g, "");
    if (digits.length !== 8) return null;
    const day = Number(digits.slice(0, 2));
    const month = Number(digits.slice(2, 4));
    const year = Number(digits.slice(4, 8));
    const today = new Date();
    if (year < 1900 || year > today.getFullYear() || month < 1 || month > 12 || day < 1) return null;
    const parsed = new Date(year, month - 1, day);
    if (parsed.getFullYear() !== year || parsed.getMonth() !== month - 1 || parsed.getDate() !== day) return null;
    return `${digits.slice(0, 2)}.${digits.slice(2, 4)}.${digits.slice(4, 8)}`;
  }

  function normalizeBirthDateBeforeLeaving() {
    if (!birthDateField) return true;
    const value = birthDateField.value.trim();
    if (!value) {
      birthDateField.setCustomValidity("");
      return true;
    }
    const normalized = normalizedCompactBirthDate(value);
    if (normalized) {
      birthDateField.value = normalized;
      birthDateField.setCustomValidity("");
      return true;
    }
    const digits = value.replace(/\D/g, "");
    if (digits.length === 8) {
      birthDateField.setCustomValidity("Geçerli bir doğum tarihi girin. Örnek: 01011990");
      birthDateField.reportValidity();
      return false;
    }
    birthDateField.setCustomValidity("");
    return true;
  }

  birthDateField?.addEventListener("input", () => {
    const digits = birthDateField.value.replace(/\D/g, "");
    if (digits.length === 8) {
      const normalized = normalizedCompactBirthDate(digits);
      if (normalized) {
        birthDateField.value = normalized;
        birthDateField.setCustomValidity("");
      } else {
        birthDateField.setCustomValidity("Geçerli bir doğum tarihi girin. Örnek: 01011990");
      }
    } else {
      birthDateField.setCustomValidity("");
    }
  });
  birthDateField?.addEventListener("change", () => {
    const normalized = normalizedCompactBirthDate(birthDateField.value);
    if (normalized) {
      birthDateField.value = normalized;
      birthDateField.setCustomValidity("");
    } else if (!birthDateField.value.trim()) {
      birthDateField.setCustomValidity("");
    }
  });
  const hiddenMirrors = new Map();

  // Disabled controls are not submitted by browsers. Keep their current values
  // in hidden mirrors so switching identity modes never erases saved customer data.
  function setCustomerFieldEnabled(field, enabled) {
    if (!field || field.type === "hidden" || field.name === "customer") return;
    const existingMirror = hiddenMirrors.get(field);
    if (enabled) {
      if (existingMirror) existingMirror.remove();
      hiddenMirrors.delete(field);
      field.disabled = false;
      return;
    }
    if (!existingMirror && field.name && field.type !== "file") {
      const mirror = document.createElement("input");
      mirror.type = "hidden";
      mirror.name = field.name;
      mirror.value = field.type === "checkbox" ? (field.checked ? "on" : "") : field.value;
      field.insertAdjacentElement("afterend", mirror);
      hiddenMirrors.set(field, mirror);
    }
    field.disabled = true;
  }

  function setCustomerFieldValue(field, value) {
    if (!field) return;
    field.value = value ?? "";
    const mirror = hiddenMirrors.get(field);
    if (mirror) mirror.value = field.type === "checkbox" ? (field.checked ? "on" : "") : field.value;
  }

  function applyIdentityMode() {
    if (!nationalityField) return;
    const country = String(nationalityField.value || "").toUpperCase();
    if (!country) {
      form.querySelectorAll("input, select, textarea").forEach(field => setCustomerFieldEnabled(field, true));
      return;
    }
    const isTurkey = country === "TC" || country === "TUR" || country === "TR";
    setCustomerFieldValue(documentTypeField, isTurkey ? "Nüfus Hüviyet Cüzdanı" : "Pasaport");
    const enabledNames = new Set(isTurkey
      ? ["nationality", "turkish_identity_number", "birth_date"]
      : ["nationality", "document_number", "gender", "birth_date"]);
    form.querySelectorAll("input, select, textarea").forEach(field => {
      if (field.type === "hidden" || field.name === "customer" || field.name === "csrfmiddlewaretoken") return;
      setCustomerFieldEnabled(field, enabledNames.has(field.name));
    });
    // The document type is fixed by citizenship and is submitted through its hidden mirror.
    setCustomerFieldEnabled(documentTypeField, false);
    form.classList.toggle("identity-mode-turkey", isTurkey);
    form.classList.toggle("identity-mode-foreign", !isTurkey);
  }

  let identityLookupTimer = null;
  let identityLookupKey = "";
  async function lookupExistingCustomer() {
    const tc = (tcField?.value || "").trim();
    const documentNumber = (documentField?.value || "").trim();
    const country = String(nationalityField?.value || "").toUpperCase();
    const isTurkey = country === "TC" || country === "TUR" || country === "TR";
    // Identity lookup is independent of the country selector: entering a
    // complete T.C. number or passport number is enough to search existing data.
    const isTcReady = tc.length === 11 && /^[0-9]{11}$/.test(tc);
    const isDocumentReady = documentNumber.length >= 3;
    if (!isTcReady && !isDocumentReady) return;
    const key = isTcReady ? "TC|" + tc : "DOC|" + documentNumber.toLocaleUpperCase();
    if (key === identityLookupKey) return;
    identityLookupKey = key;
    const params = new URLSearchParams();
    if (isTcReady) {
      params.set("tc", tc);
    } else if (isDocumentReady) {
      params.set("document_number", documentNumber);
      params.set("document_type", documentTypeField?.value || "Pasaport");
      if (country && !isTurkey) params.set("nationality", country);
    }
    try {
      const response = await fetch(`${form.dataset.identityLookupUrl}?${params.toString()}`, {
        credentials: "same-origin",
        headers: {"X-Requested-With": "XMLHttpRequest"},
      });
      if (!response.ok) return;
      const result = await response.json();
      if ((tcField?.value || "").trim() !== tc || (documentField?.value || "").trim() !== documentNumber || String(nationalityField?.value || "").toUpperCase() !== country) return;
      if (!result.found) {
        customerId.value = "";
        form.dataset.existingCustomerFound = "";
        setDeleteTarget("");
        return;
      }
      const matchedCustomerId = result.customer_id ? String(result.customer_id) : "";
      customerId.value = matchedCustomerId;
      setDeleteTarget(matchedCustomerId);
      for (const [name, value] of Object.entries(result.values)) {
        const field = form.querySelector(`[name="${name}"]`);
        if (!field || name === "id") continue;
        if (field.type === "checkbox") field.checked = Boolean(value);
        else if (field.type === "file") continue;
        else field.value = value ?? "";
        const mirror = hiddenMirrors.get(field);
        if (mirror) mirror.value = field.type === "checkbox" ? (field.checked ? "on" : "") : field.value;
        field.dispatchEvent(new Event("change", {bubbles: true}));
      }
      const idDisplay = form.querySelector(".customer-id");
      if (idDisplay) idDisplay.value = String(result.customer_id);
      const photo = document.querySelector("[data-photo-preview]");
      const empty = document.querySelector("[data-photo-empty]");
      if (photo && empty && matchedCustomerId) {
        photo.src = `/customers/${matchedCustomerId}/photo/?v=${Date.now()}`;
        photo.hidden = false;
        empty.hidden = true;
      } else if (photo && empty) {
        photo.removeAttribute("src");
        photo.hidden = true;
        empty.hidden = false;
      }
      form.dataset.existingCustomerFound = "1";
    } catch (error) {
      console.error("Customer identity lookup failed", error);
    }
  }
  nationalityField?.addEventListener("change", () => {
    identityLookupKey = "";
    applyIdentityMode();
    lookupExistingCustomer();
  });
  for (const field of [tcField, documentField]) {
    field?.addEventListener("input", () => {
      clearTimeout(identityLookupTimer);
      identityLookupTimer = setTimeout(lookupExistingCustomer, 350);
    });
    field?.addEventListener("change", lookupExistingCustomer);
  }
  applyIdentityMode();

  // Keyboard and mobile IME "Next" follow the same visual order and skip
  // every disabled/hidden field in the current citizenship mode.
  function getNextCustomerFieldOrder() {
    return Array.from(form.querySelectorAll("input, select, textarea"))
      .filter(field => {
        if (field.disabled || field.readOnly || field.type === "hidden") return false;
        if (["button", "submit", "reset", "file", "checkbox", "radio"].includes(field.type)) return false;
        if (field.closest("[hidden], [aria-hidden='true']")) return false;
        if (typeof field.getClientRects === "function" && field.getClientRects().length === 0) return false;
        return true;
      })
      .sort((a, b) => {
        const ar = a.getBoundingClientRect();
        const br = b.getBoundingClientRect();
        if (Math.abs(ar.top - br.top) > 6) return ar.top - br.top;
        return ar.left - br.left;
      });
  }

  form.querySelectorAll("input, select, textarea").forEach(field => {
    if (field.disabled || field.type === "hidden" || field.readOnly) return;
    field.setAttribute("enterkeyhint", "next");
  });
  form.addEventListener("keydown", event => {
    const current = event.target;
    if (!current.matches("input, select, textarea") || current.disabled || current.readOnly) return;
    if (current.tagName === "TEXTAREA" && event.key === "Enter" && !event.ctrlKey && !event.metaKey) return;
    if (event.key !== "Tab" && event.key !== "Enter") return;
    if (event.key === "Enter" && ["button", "submit", "reset", "checkbox", "radio", "file"].includes(current.type)) return;
    if (current === birthDateField && !normalizeBirthDateBeforeLeaving()) {
      event.preventDefault();
      return;
    }
    const fields = getNextCustomerFieldOrder();
    const index = fields.indexOf(current);
    if (index < 0) return;
    const direction = event.key === "Tab" && event.shiftKey ? -1 : 1;
    const next = fields[index + direction];
    if (!next) return;
    event.preventDefault();
    next.focus();
    if (typeof next.select === "function" && next.tagName === "INPUT" && ["text", "search", "tel", "number"].includes(next.type)) {
      next.select();
    }
  }, true);

  const photoInput = form.querySelector("[data-photo-input]");
  const photoPreview = form.querySelector("[data-photo-preview]");
  const photoEmpty = form.querySelector("[data-photo-empty]");
  let photoUrl = null;
  photoInput.addEventListener("change", () => {
    if (!photoInput.files.length) return;
    if (photoUrl) URL.revokeObjectURL(photoUrl);
    photoUrl = URL.createObjectURL(photoInput.files[0]);
    photoPreview.src = photoUrl;
    photoPreview.hidden = false;
    photoEmpty.hidden = true;
  });
  const locale = document.documentElement.lang === "tr" ? "tr-TR" : document.documentElement.lang;
  const dateText = date => `${String(date.getDate()).padStart(2, "0")}.${String(date.getMonth() + 1).padStart(2, "0")}.${date.getFullYear()}`;
  let openCalendar = null;
  for (const input of document.querySelectorAll("[data-customer-date]")) {
    const wrapper = document.createElement("span");
    wrapper.className = "date-picker";
    input.before(wrapper);
    wrapper.append(input);
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "date-toggle";
    toggle.setAttribute("aria-label", form.dataset.datePicker);
    toggle.setAttribute("aria-expanded", "false");
    toggle.textContent = "⌄";
    wrapper.append(toggle);
    const calendar = document.createElement("div");
    calendar.className = "date-calendar";
    calendar.hidden = true;
    wrapper.append(calendar);
    let month;

    function renderCalendar() {
      calendar.replaceChildren();
      const current = new Date();
      const today = document.createElement("div");
      today.className = "calendar-today";
      today.textContent = new Intl.DateTimeFormat(locale, {day: "numeric", month: "long", year: "numeric"}).format(current);
      calendar.append(today);
      const navigation = document.createElement("div");
      navigation.className = "calendar-navigation";
      const previous = document.createElement("button");
      previous.type = "button";
      previous.textContent = "‹";
      previous.setAttribute("aria-label", "Önceki ay");
      previous.addEventListener("click", () => { month.setMonth(month.getMonth() - 1); renderCalendar(); });
      const heading = document.createElement("span");
      heading.textContent = new Intl.DateTimeFormat(locale, {month: "long", year: "numeric"}).format(month);
      const next = document.createElement("button");
      next.type = "button";
      next.textContent = "›";
      next.setAttribute("aria-label", "Sonraki ay");
      next.addEventListener("click", () => { month.setMonth(month.getMonth() + 1); renderCalendar(); });
      navigation.append(previous, heading, next);
      calendar.append(navigation);
      const grid = document.createElement("div");
      grid.className = "calendar-grid";
      const monday = new Date(2024, 0, 1);
      for (let i = 0; i < 7; i++) {
        const day = new Date(monday);
        day.setDate(monday.getDate() + i);
        const label = document.createElement("span");
        label.textContent = new Intl.DateTimeFormat(locale, {weekday: "short"}).format(day);
        grid.append(label);
      }
      const first = new Date(month.getFullYear(), month.getMonth(), 1);
      const start = (first.getDay() + 6) % 7;
      const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
      for (let i = 0; i < start; i++) grid.append(document.createElement("span"));
      for (let day = 1; day <= days; day++) {
        const date = new Date(month.getFullYear(), month.getMonth(), day);
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = day;
        if (input.value === dateText(date)) button.className = "selected-date";
        button.addEventListener("click", () => {
          input.value = dateText(date);
          input.dispatchEvent(new Event("change", {bubbles: true}));
          closeCalendar();
          input.focus();
        });
        grid.append(button);
      }
      calendar.append(grid);
      const clear = document.createElement("button");
      clear.type = "button";
      clear.className = "calendar-clear";
      clear.textContent = form.dataset.clearDate;
      clear.addEventListener("click", () => {
        input.value = "";
        input.dispatchEvent(new Event("change", {bubbles: true}));
        closeCalendar();
        input.focus();
      });
      calendar.append(clear);
    }

    function closeCalendar() {
      calendar.hidden = true;
      toggle.setAttribute("aria-expanded", "false");
      openCalendar = null;
    }

    toggle.addEventListener("click", () => {
      if (!calendar.hidden) { closeCalendar(); return; }
      if (openCalendar) openCalendar();
      const match = input.value.match(/^(\d{2})\.(\d{2})\.(\d{4})$/);
      const parsed = match ? new Date(Number(match[3]), Number(match[2]) - 1, Number(match[1])) : new Date();
      month = new Date(parsed.getFullYear(), parsed.getMonth(), 1);
      renderCalendar();
      calendar.hidden = false;
      toggle.setAttribute("aria-expanded", "true");
      openCalendar = closeCalendar;
    });
    document.addEventListener("click", event => {
      if (!calendar.hidden && !wrapper.contains(event.target)) closeCalendar();
    });
    wrapper.addEventListener("keydown", event => {
      if (event.key === "Escape" && !calendar.hidden) {
        closeCalendar();
        toggle.focus();
      }
    });
  }
  // Customer/guest detail opens with the surname field ready for typing.
  // This explicit focus also works inside the customer popup, where the
  // shared initial_focus.js intentionally avoids stealing focus.
  const surnameField = form?.querySelector("#id_last_name, [data-initial-focus]");
  if (surnameField && !surnameField.disabled && !surnameField.readOnly) {
    requestAnimationFrame(() => {
      if (!surnameField.isConnected || surnameField.disabled || surnameField.readOnly) return;
      surnameField.focus({preventScroll: true});
      const end = surnameField.value.length;
      if (typeof surnameField.setSelectionRange === "function") {
        surnameField.setSelectionRange(end, end);
      }
    });
  }

})();
