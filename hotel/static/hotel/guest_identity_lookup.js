(() => {
  if (document.documentElement.dataset.guestIdentityLookupBound === "1") return;
  document.documentElement.dataset.guestIdentityLookupBound = "1";

  const fieldNames = [
    "nationality", "turkish_identity_number", "document_number", "document_type",
    "title", "last_name", "first_name", "birth_date", "marital_status", "gender",
    "residence_address", "birthplace", "registry_province", "registry_district"
  ];

  function setField(form, name, value) {
    if (value === null || value === undefined || value === "") return;
    const field = form.querySelector('[name$="-"' + name + ']');
    if (!field) return;
    if (field.tagName === "SELECT") {
      const option = Array.from(field.options).find(item => item.value === String(value));
      if (option) {
        field.value = option.value;
        field.dispatchEvent(new Event("change", { bubbles: true }));
      }
      return;
    }
    field.value = String(value);
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));
  }

  document.addEventListener("input", async event => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.name.endsWith("-turkish_identity_number")) return;
    const identityNumber = input.value.trim();
    if (!/^\\d{11}$/.test(identityNumber)) return;

    const formset = input.closest("[data-identity-lookup-url]");
    const guestForm = input.closest(".guest-fields");
    if (!formset || !guestForm) return;
    const requestKey = identityNumber;
    input.dataset.identityLookupValue = requestKey;

    try {
      const url = new URL(formset.dataset.identityLookupUrl, window.location.href);
      url.searchParams.set("tc", identityNumber);
      const response = await fetch(url, {
        method: "GET",
        credentials: "same-origin",
        headers: { "Accept": "application/json" }
      });
      if (!response.ok || input.dataset.identityLookupValue !== requestKey) return;
      const result = await response.json();
      if (!result.found || input.value.trim() !== requestKey) return;
      for (const name of fieldNames) setField(guestForm, name, result.values?.[name]);
    } catch (_) {
      // Identity lookup is assistive; a temporary lookup failure must not block check-in.
    }
  });
})();