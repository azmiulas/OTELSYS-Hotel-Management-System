(() => {
  window.makeDialogDraggable = (dialog, handle) => {
    if (!dialog || !handle || handle.dataset.dragReady) return;
    handle.dataset.dragReady = "true";
    handle.style.cursor = "move";
    handle.style.touchAction = "none";
    handle.addEventListener("pointerdown", event => {
      if (event.button !== 0 || event.target.closest("button, a, input, select, textarea") ||
          dialog.classList.contains("is-maximized")) return;
      event.preventDefault();
      const rect = dialog.getBoundingClientRect();
      const startX = event.screenX;
      const startY = event.screenY;
      dialog.style.margin = "0";
      dialog.style.inset = "auto";
      dialog.style.left = `${rect.left}px`;
      dialog.style.top = `${rect.top}px`;
      handle.setPointerCapture(event.pointerId);
      const move = e => {
        const maxX = Math.max(0, window.innerWidth - dialog.offsetWidth);
        const maxY = Math.max(0, window.innerHeight - dialog.offsetHeight);
        dialog.style.left = `${Math.max(0, Math.min(maxX, rect.left + e.screenX - startX))}px`;
        dialog.style.top = `${Math.max(0, Math.min(maxY, rect.top + e.screenY - startY))}px`;
      };
      const stop = () => {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", stop);
        handle.removeEventListener("pointercancel", stop);
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", stop);
      handle.addEventListener("pointercancel", stop);
    });
  };

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("dialog > iframe").forEach(frame => {
      frame.addEventListener("load", () => {
        try {
          const frameDocument = frame.contentDocument;
          const handle = frameDocument?.querySelector(".reservation-title, .walk-in-title, .payment-title, .search-title, .folio-title");
          window.makeDialogDraggable(frame.parentElement, handle);
          frameDocument?.addEventListener("keydown", event => {
            if (event.key !== "Escape" || event.defaultPrevented || frameDocument.querySelector("dialog:modal")) return;
            const dialog = frame.parentElement;
            if (dialog.open && dialog.dispatchEvent(new Event("cancel", {cancelable: true}))) dialog.close();
            event.preventDefault();
          });
        } catch (error) {
          console.warn("Dialog heading unavailable", error);
        }
      });
    });
    document.querySelectorAll(".room-search-dialog").forEach(dialog =>
      window.makeDialogDraggable(dialog, dialog.querySelector(".room-search-heading"))
    );

    const dialog = document.querySelector("[data-shared-confirmation]");
    if (!dialog?.showModal) return;
    window.makeDialogDraggable(dialog, dialog.querySelector(".shared-confirmation-title"));
    document.querySelectorAll("form[data-confirm]").forEach(form => form.removeAttribute("onsubmit"));
    document.querySelectorAll("button[data-confirm]").forEach(button => button.removeAttribute("onclick"));
    let confirmedForm;
    let pendingForm;
    let pendingSubmitter;
    document.addEventListener("submit", event => {
      const form = event.target;
      if (confirmedForm === form) { confirmedForm = null; return; }
      const message = event.submitter?.dataset.confirm || form.dataset.confirm;
      if (!message) return;
      event.preventDefault();
      pendingForm = form;
      pendingSubmitter = event.submitter;
      dialog.querySelector("[data-confirm-message]").textContent = message;
      dialog.showModal();
      dialog.querySelector("[data-confirm-no]").focus();
    });
    dialog.querySelector("[data-confirm-no]").addEventListener("click", () => dialog.close());
    dialog.querySelector("[data-confirm-yes]").addEventListener("click", () => {
      dialog.close();
      confirmedForm = pendingForm;
      pendingForm.requestSubmit(pendingSubmitter || undefined);
      confirmedForm = null;
    });
  });
})();
