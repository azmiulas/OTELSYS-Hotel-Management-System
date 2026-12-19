(() => {
  const form = document.querySelector("[data-reservation-form]");
  const saveButton = form?.querySelector("[data-save-reservation-and-rooms]");
  if (!form || !saveButton) return;

  let saving = false;

  saveButton.addEventListener("click", async () => {
    if (saving) return;
    saving = true;
    const originalText = saveButton.textContent;
    saveButton.disabled = true;

    try {
      const roomOptionsForm = document.getElementById("room-options-form");
      // Do not POST the separate room-plan form when none of its own fields
      // changed. The main reservation form owns reservation-level dates;
      // reservation_edit propagates those dates to inherited room plans.
      const roomOptionsChanged = roomOptionsForm && Array.from(
        roomOptionsForm.querySelectorAll("input:not([type=hidden]), input[type=hidden]:not([name=signature]):not([name=csrfmiddlewaretoken]), select, textarea")
      ).some((field) => {
        if (field instanceof HTMLSelectElement) {
          return Array.from(field.options).some((option) => option.selected !== option.defaultSelected);
        }
        return field.value !== field.defaultValue;
      });
      if (roomOptionsForm && roomOptionsChanged) {
        const response = await fetch(roomOptionsForm.action, {
          method: "POST",
          body: new FormData(roomOptionsForm),
          credentials: "same-origin",
          headers: {
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json"
          }
        });

        let result = {};
        try {
          result = await response.json();
        } catch (_) {
          throw new Error("Oda bilgileri kaydedilemedi. Sunucu geçerli bir yanıt vermedi.");
        }

        if (!response.ok || !result.success) {
          throw new Error(result.message || "Oda bilgileri kaydedilemedi.");
        }

        // The room-options endpoint recalculates and persists the parent
        // reservation dates from the room plans. Keep the main reservation
        // form in sync before its subsequent POST; otherwise its stale
        // reservation-level checkout value can overwrite the freshly saved
        // room-plan checkout date and put the room back on today's departures.
        const roomCheckoutDates = Array.from(
          roomOptionsForm.querySelectorAll('input[name="check_out"]')
        ).map((field) => field.value).filter((value) => /^\\d{4}-\\d{2}-\\d{2}$/.test(value)).sort();
        const reservationCheckout = form.querySelector('[name="check_out"]');
        if (reservationCheckout && roomCheckoutDates.length) {
          reservationCheckout.value = roomCheckoutDates[roomCheckoutDates.length - 1];
        }
      }

      // Keep the edit URL (including modal=1) so the server returns the
      // saved-state response to the parent reservation dialog.
      if (saveButton.dataset.saveAction) {
        form.action = saveButton.dataset.saveAction;
      }
      saveButton.disabled = false;
      saving = false;
      form.requestSubmit();
    } catch (error) {
      window.alert(error?.message || "Rezervasyon kaydedilemedi.");
      saveButton.disabled = false;
      saveButton.textContent = originalText;
      saving = false;
    }
  });
})();
