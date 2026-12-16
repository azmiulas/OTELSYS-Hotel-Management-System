document.querySelectorAll(".guest-formset").forEach((group) => {
  const addGuest = group.querySelector(".add-guest");
  const guestForms = group.querySelector(".guest-forms");
  const totalForms = group.querySelector('[name$="-TOTAL_FORMS"]');
  const emptyGuestForm = group.querySelector(".empty-guest-form");

  if (addGuest) addGuest.addEventListener("click", () => {
    const form = group.closest("[data-check-in-form]");
    const total = [...form.querySelectorAll('[name$="-TOTAL_FORMS"]')]
      .reduce((sum, input) => sum + Number(input.value), 0);
    if (total >= 50) {
      alert(form.dataset.guestLimitMessage);
      return;
    }
    const index = Number(totalForms.value);
    guestForms.insertAdjacentHTML(
      "beforeend",
      emptyGuestForm.innerHTML.replaceAll("__prefix__", index).replaceAll("__number__", index + 1),
    );
    totalForms.value = index + 1;
  });
});

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-focus-guest]");
  if (!button) return;
  const card = button.closest(".guest-fields");
  const firstField = card && card.querySelector("input:not([type=hidden]), select, textarea");
  if (firstField) firstField.focus();
});


// Guest identity lookup and nationality-specific identity fields.
document.querySelectorAll("[data-check-in-form] .guest-fields").forEach((card) => {
  const field = (name) => card.querySelector(`[name$="-${name}"]`);
  const wrap = (name) => field(name)?.closest(".field");
  const nationality = field("nationality");
  const tc = field("turkish_identity_number");
  const documentNumber = field("document_number");
  const documentType = field("document_type");
  if (!nationality || !tc || !documentNumber) return;

  const lookupUrl = card.closest("[data-check-in-form]")?.dataset.identityLookupUrl;
  let lookupTimer;
  let lastLookup = "";
  let requestController;

  function updateIdentityFields() {
    const isTurkish = nationality.value === "TC";
    const tcWrap = wrap("turkish_identity_number");
    const documentWrap = wrap("document_number");
    if (tcWrap) tcWrap.hidden = !isTurkish;
    if (documentWrap) documentWrap.hidden = isTurkish;
    if (isTurkish) {
      documentNumber.required = false;
    } else {
      documentNumber.required = true;
    }
  }

  async function lookupCustomer() {
    const value = tc.value.trim();
    if (nationality.value !== "TC" || !/^\d{11}$/.test(value)) return;
    if (value === lastLookup || !lookupUrl) return;
    lastLookup = value;
    requestController?.abort();
    requestController = new AbortController();
    try {
      const response = await fetch(`${lookupUrl}?tc=${encodeURIComponent(value)}`, {
        credentials: "same-origin",
        headers: {"X-Requested-With": "XMLHttpRequest"},
        signal: requestController.signal,
      });
      if (!response.ok) return;
      const result = await response.json();
      if (tc.value.trim() !== value || nationality.value !== "TC" || !result.found) return;
      const values = result.values || {};
      for (const name of [
        "first_name", "last_name", "nationality", "turkish_identity_number",
        "document_number", "document_type", "title", "birth_date",
        "marital_status", "gender", "residence_address", "birthplace",
        "registry_province", "registry_district",
      ]) {
        const input = field(name);
        if (!input || values[name] === undefined || values[name] === null) continue;
        input.value = String(values[name]);
        input.dispatchEvent(new Event("input", {bubbles: true}));
        input.dispatchEvent(new Event("change", {bubbles: true}));
      }
      updateIdentityFields();
      card.dataset.customerLookupFound = "1";
    } catch (error) {
      if (error.name !== "AbortError") console.error("Guest identity lookup failed", error);
    }
  }

  nationality.addEventListener("change", () => {
    lastLookup = "";
    updateIdentityFields();
  });
  tc.addEventListener("input", () => {
    clearTimeout(lookupTimer);
    lookupTimer = setTimeout(lookupCustomer, 250);
  });
  tc.addEventListener("change", lookupCustomer);
  card.closest("[data-check-in-form]")?.addEventListener("submit", () => {
    if (nationality.value === "TC" && !documentNumber.value.trim()) {
      documentNumber.value = tc.value.trim();
    }
  });
  updateIdentityFields();
});
