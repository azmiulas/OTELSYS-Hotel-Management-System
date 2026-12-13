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
      if (roomOptionsForm) {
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
