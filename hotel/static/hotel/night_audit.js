(() => {
  const workspace = document.querySelector("[data-audit-workspace]");
  if (!workspace) return;

  const tabs = [...workspace.querySelectorAll("[data-audit-tab]")];
  const panels = [...workspace.querySelectorAll("[data-audit-panel]")];
  const rows = [...workspace.querySelectorAll("[data-audit-row]")];
  const actionForm = document.querySelector("#audit-selected-action");
  const reservationButton = document.querySelector("[data-audit-open-reservation]");
  const actionButtons = [...document.querySelectorAll("[data-audit-action]")];
  let selectedRow = null;

  function chooseTab(tab) {
    tabs.forEach(button => {
      button.setAttribute("aria-selected", String(button === tab));
    });
    panels.forEach(panel => {
      panel.hidden = panel.dataset.auditPanel !== tab.dataset.auditTab;
    });
    selectedRow = null;
    updateActions();
  }

  function updateActions() {
    const isReservation = Boolean(selectedRow?.dataset.reservationUrl);
    if (reservationButton) reservationButton.disabled = !isReservation;
    for (const button of actionButtons) {
      const reserved = selectedRow?.dataset.reservationStatus === "Rezervasyon";
      const hasPayment = selectedRow?.dataset.hasPayment === "true";
      button.disabled = !reserved || (
        button.dataset.auditAction === "cancel_no_show" ? hasPayment : !hasPayment
      );
    }
  }

  tabs.forEach(tab => tab.addEventListener("click", () => chooseTab(tab)));
  rows.forEach(row => {
    const radio = row.querySelector('input[type="radio"]');
    row.addEventListener("click", event => {
      if (event.target !== radio) radio.checked = true;
      selectedRow = row;
      rows.forEach(candidate => candidate.classList.toggle("is-selected", candidate === row));
      updateActions();
    });
    radio.addEventListener("change", () => {
      selectedRow = row;
      rows.forEach(candidate => candidate.classList.toggle("is-selected", candidate === row));
      updateActions();
    });
  });

  if (reservationButton) {
    reservationButton.addEventListener("click", () => {
      if (selectedRow?.dataset.reservationUrl) {
        window.location.assign(selectedRow.dataset.reservationUrl);
      }
    });
  }

  actionButtons.forEach(button => button.addEventListener("click", () => {
    if (!selectedRow || !actionForm) return;
    actionForm.querySelector('[name="action"]').value = button.dataset.auditAction;
    actionForm.querySelector('[name="reservation"]').value = selectedRow.dataset.reservationId;
    actionForm.requestSubmit();
  }));

  updateActions();
})();
