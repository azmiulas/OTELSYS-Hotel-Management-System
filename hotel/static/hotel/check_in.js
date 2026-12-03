document.querySelectorAll(".guest-formset").forEach((group) => {
  const addGuest = group.querySelector(".add-guest");
  const guestForms = group.querySelector(".guest-forms");
  const totalForms = group.querySelector('[name$="-TOTAL_FORMS"]');
  const emptyGuestForm = group.querySelector(".empty-guest-form");

  addGuest.addEventListener("click", () => {
    const form = group.closest("[data-check-in-form]");
    const total = [...form.querySelectorAll('[name$="-TOTAL_FORMS"]')]
      .reduce((sum, input) => sum + Number(input.value), 0);
    if (total >= 50) {
      alert("Bir işlemde en fazla 50 misafir alanı açılabilir.");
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
