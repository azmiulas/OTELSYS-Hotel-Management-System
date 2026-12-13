(() => {
  const form = document.querySelector("[data-reservation-form]");
  const button = form?.querySelector("[data-save-reservation-and-rooms]");
  if (!form || !button) return;

  button.addEventListener("click", async () => {
    if (button.disabled) return;
    button.disabled = true;
    const roomOptionsForm = document.getElementById("room-options-form");
    try {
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
        const result = await response.json();
        if (!response.ok || !result.success) {
          window.alert(result.message || "Oda bilgileri kaydedilemedi. Lütfen oda seçimini kontrol edin.");
          button.disabled = false;
          return;
        }
      }

      form.action = button.dataset.saveAction || form.action;
      if (window.parent !== window) {
        window.parent.postMessage("reservation-submitting", window.location.origin);
      }
      // The reservation form contains required fields in hidden tabs. Native
      // browser validation can silently block this toolbar action; Django
      // performs the authoritative validation and returns any errors in-frame.
      HTMLFormElement.prototype.submit.call(form);
    } catch (error) {
      window.alert("Kayıt tamamlanamadı. Bağlantıyı kontrol edip tekrar deneyin.");
      button.disabled = false;
    }
  });
})();
