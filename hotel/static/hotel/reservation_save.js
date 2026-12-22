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
      // Form-associated controls may live elsewhere in the document and
      // use form="room-options-form". HTMLFormElement.elements includes them;
      // querySelectorAll() on the form element does not.
      const roomOptionFields = roomOptionsForm ? Array.from(roomOptionsForm.elements).filter(
        (field) => !(field instanceof HTMLInputElement
          && field.type === "hidden"
          && ["signature", "csrfmiddlewaretoken"].includes(field.name))
      ) : [];
      const roomOptionsChanged = roomOptionFields.some((field) => {
        if (field instanceof HTMLSelectElement) {
          return Array.from(field.options).some((option) => option.selected !== option.defaultSelected);
        }
        if (field instanceof HTMLInputElement && (field.type === "checkbox" || field.type === "radio")) {
          return field.checked !== field.defaultChecked;
        }
        return field.value !== field.defaultValue;
      });
      // Only submit the independent room-plan form when one of its values
      // changed. The normal reservation Save must not be blocked by a
      // redundant room-plan validation (for example on older reservations
      // without a linked rate-plan snapshot). Programmatic room-picker changes
      // are still detected because their live values differ from defaults.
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
        const roomCheckoutDates = roomOptionFields
          .filter((field) => field.name === "check_out")
          .map((field) => field.value)
          .filter((value) => /^\d{4}-\d{2}-\d{2}$/.test(value))
          .sort();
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
