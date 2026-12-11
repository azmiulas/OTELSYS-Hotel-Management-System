document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("[data-reservation-form]");
  if (!form) return;

  const status = form.querySelector('[name="booking_status"]');
  const roomTypeList = form.querySelector("[data-room-type-plan-list]");
  const tabs = ["rooms", "customers"].map((name) =>
    form.querySelector('[data-reservation-tab="' + name + '"]')
  ).filter(Boolean);
  const panels = ["rooms", "customers"].map((name) =>
    form.querySelector('[data-reservation-panel="' + name + '"]')
  ).filter(Boolean);
  const roomControls = roomTypeList
    ? [...roomTypeList.querySelectorAll("input, select, textarea, button")]
    : [];

  roomControls.forEach((control) => {
    control.dataset.cancelWasRequired = control.required ? "1" : "0";
    control.dataset.cancelWasDisabled = control.disabled ? "1" : "0";
  });

  const applyCancellationState = () => {
    const value = (status?.value || "").toLowerCase();
    const cancelled = value === "cancelled" || value === "iptal";
    form.toggleAttribute("data-booking-cancelled", cancelled);
    form.noValidate = cancelled;

    tabs.forEach((tab) => {
      tab.disabled = cancelled;
      tab.setAttribute("aria-disabled", cancelled ? "true" : "false");
    });
    panels.forEach((panel) => {
      panel.toggleAttribute("inert", cancelled);
    });
    if (roomTypeList) roomTypeList.hidden = cancelled;

    roomControls.forEach((control) => {
      control.disabled = cancelled || control.dataset.cancelWasDisabled === "1";
      control.required = !cancelled && control.dataset.cancelWasRequired === "1";
    });
  };

  status?.addEventListener("change", applyCancellationState);
  applyCancellationState();
});
