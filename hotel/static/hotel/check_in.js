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
    const newCard = guestForms.lastElementChild;
    if (newCard) initializeGuestCard(newCard);
  });
});

function initializeGuestCard(card) {
  if (!card || card.dataset.identityInitialized === "1") return;
  card.dataset.identityInitialized = "1";
  const field = (name) => card.querySelector(`[name$="-${name}"]`);
  const wrapper = (name) => field(name)?.closest(".field");
  const nationality = field("nationality");
  const tc = field("turkish_identity_number");
  const doc = field("document_number");
  let timer = null;
  let last = "";
  let seq = 0;
  const update = () => {
    const tr = nationality?.value === "TC";
    for (const name of ["turkish_identity_number", "registry_province", "registry_district"]) {
      const el = wrapper(name);
      if (el) el.hidden = !tr;
    }
    const documentField = wrapper("document_number");
    if (documentField) documentField.hidden = tr;
    if (doc) doc.required = !tr;
  };
  async function lookup() {
    const form = card.closest("[data-check-in-form]");
    const value = (tc?.value || "").trim();
    if (nationality?.value !== "TC" || !/^[0-9]{11}$/.test(value) || value === last) return;
    last = value;
    const n = ++seq;
    try {
      const url = new URL(form.dataset.identityLookupUrl, location.origin);
      url.searchParams.set("tc", value);
      const response = await fetch(url, {credentials:"same-origin",headers:{"Accept":"application/json"}});
      if (!response.ok) return;
      const data = await response.json();
      if (!data.found || n !== seq || tc.value.trim() !== value) return;
      for (const name of ["first_name","last_name","document_number","document_type","title","birth_date","marital_status","gender","residence_address","birthplace","registry_province","registry_district"]) {
        const control = field(name), value = data.values[name];
        if (!control || value == null || value === "") continue;
        control.value = String(value);
        control.dispatchEvent(new Event("change",{bubbles:true}));
      }
      update();
      card.dataset.customerFound = "1";
    } catch (error) { console.error("Customer lookup failed",error); }
  }
  nationality?.addEventListener("change",()=>{last="";update();});
  tc?.addEventListener("input",()=>{clearTimeout(timer);last="";timer=setTimeout(lookup,300);});
  tc?.addEventListener("change",lookup);
  card.closest("[data-check-in-form]")?.addEventListener("submit", () => {
    if (nationality?.value === "TC" && doc && !doc.value.trim()) doc.value = tc?.value.trim() || "";
  });
  update();
}

document.querySelectorAll("[data-check-in-form] .guest-fields").forEach(initializeGuestCard);

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-focus-guest]");
  if (!button) return;
  const card = button.closest(".guest-fields");
  const firstField = card && card.querySelector("input:not([type=hidden]), select, textarea");
  if (firstField) firstField.focus();
});
