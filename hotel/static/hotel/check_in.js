const addGuest = document.getElementById("add-guest");
const guestForms = document.getElementById("guest-forms");
const totalForms = document.getElementById("id_form-TOTAL_FORMS");
const emptyGuestForm = document.getElementById("empty-guest-form");

addGuest.addEventListener("click", () => {
  const index = Number(totalForms.value);
  if (index >= 50) {
    addGuest.disabled = true;
    return;
  }
  guestForms.insertAdjacentHTML("beforeend", emptyGuestForm.innerHTML.replaceAll("__prefix__", index));
  totalForms.value = index + 1;
});
