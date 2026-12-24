const reservationForm = document.querySelector("[data-reservation-form]");
reservationForm?.addEventListener("submit", () => {
  window.parent.postMessage("reservation-submitting", window.location.origin);
});

// On a new reservation opened on a phone, put the cursor in Surname and
// request the Android keyboard after the form has finished rendering.
if (
  reservationForm?.hasAttribute("data-new-reservation") &&
  window.matchMedia("(max-width: 760px)").matches
) {
  const surnameField = reservationForm.querySelector('[name="guest_last_name"]');
  if (surnameField && !surnameField.disabled && !surnameField.readOnly) {
    window.setTimeout(() => {
      surnameField.focus({ preventScroll: true });
      surnameField.click();
    }, 300);
  }
}
if (reservationForm) {
  reservationForm.querySelector("[data-window-minimize]").addEventListener("click", () => {
    if (window.parent !== window) {
      window.parent.postMessage("reservation-minimize", window.location.origin);
    } else {
      reservationForm.hidden = true;
      document.querySelector("[data-window-restore]").hidden = false;
      document.querySelector("[data-window-restore]").focus();
    }
  });
  reservationForm.querySelector("[data-window-maximize]").addEventListener("click", () => {
    if (window.parent !== window) {
      window.parent.postMessage("reservation-maximize", window.location.origin);
    } else {
      reservationForm.classList.toggle("is-maximized");
    }
  });
  document.querySelector("[data-window-restore]")?.addEventListener("click", (event) => {
    event.currentTarget.hidden = true;
    reservationForm.hidden = false;
    reservationForm.querySelector("[data-window-minimize]").focus();
  });
}
document.querySelectorAll("[data-reservation-close]").forEach((control) => {
  control.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (window.parent !== window) {
      window.parent.postMessage("reservation-close", window.location.origin);
    } else {
      window.close();
    }
  });
});


// Customer details can be opened inside the active reservation popup frame.
document.addEventListener("click", (event) => {
  const link = event.target.closest("a[data-customer-modal]");
  if (!link || event.defaultPrevented || event.button !== 0) return;
  event.preventDefault();
  const url = new URL(link.href, window.location.href);
  url.searchParams.set("popup", "1");
  window.location.assign(url.href);
});
