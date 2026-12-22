(() => {
  const workspace = document.querySelector("[data-audit-workspace]");
  if (!workspace) return;

  const tabs = [...workspace.querySelectorAll("[data-audit-tab]")];
  const panels = [...workspace.querySelectorAll("[data-audit-panel]")];
  const rows = [...workspace.querySelectorAll("[data-audit-row]")];
  const generalToolbar = document.querySelector("[data-audit-general-toolbar]");
  const actionForm = document.querySelector("#audit-selected-action");
  const reservationButton = document.querySelector("[data-audit-open-reservation]");
  const folioButton = document.querySelector("[data-audit-open-folio]");
  const bulkButtons = [...workspace.querySelectorAll("[data-audit-bulk-action]")];
  const actionButtons = [...document.querySelectorAll("[data-audit-action]")];
  let selectedRow = null;

  function chooseTab(tab) {\n    workspace.classList.add("audit-panel-open");
    tabs.forEach(button => {
      button.setAttribute("aria-selected", String(button === tab));
    });
    panels.forEach(panel => {
      panel.hidden = panel.dataset.auditPanel !== tab.dataset.auditTab;
    });
    if (generalToolbar) generalToolbar.hidden = tab.dataset.auditTab === "problems";
    selectedRow = null;
    updateActions();
  }

  function updateActions() {
    const isReservation = Boolean(selectedRow?.dataset.reservationUrl);
    if (reservationButton) reservationButton.disabled = !isReservation;
    const isUnpriced = selectedRow?.dataset.auditKind === "unpriced";
    if (folioButton) folioButton.disabled = !isUnpriced;
    for (const button of actionButtons) {
      if (button.dataset.auditAction === "approve_complimentary") {
        button.disabled = !isUnpriced;
        continue;
      }
      const reserved = selectedRow?.dataset.reservationStatus === "Rezervasyon";
      const hasPayment = selectedRow?.dataset.hasPayment === "true";
      button.disabled = !reserved || (
        button.dataset.auditAction === "cancel_no_show" ? hasPayment : !hasPayment
      );
    }
  }

  tabs.forEach(tab => {
    tab.addEventListener("click", () => chooseTab(tab));
    if (tab.getAttribute("role") === "button") {
      tab.addEventListener("keydown", event => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          chooseTab(tab);
        }
      });
    }
  });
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

  if (folioButton) {
    folioButton.addEventListener("click", () => {
      if (selectedRow?.dataset.auditKind === "unpriced") {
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

  bulkButtons.forEach(button => button.addEventListener("click", () => {
    if (!actionForm) return;
    actionForm.querySelector('[name="action"]').value = button.dataset.auditBulkAction;
    actionForm.querySelector('[name="reservation"]').value = "";
    actionForm.requestSubmit();
  }));

  updateActions();

  // Audit start visibly completes each checklist item in order before
  // submitting the server-side validation request.
  const startForm = workspace.querySelector(".audit-start-form");
  const startButton = startForm?.querySelector('button[name="action"][value="start"]');
  if (startForm && startButton) {
    let checklistRunning = false;
    startForm.addEventListener("submit", async event => {
      if (checklistRunning) return;
      event.preventDefault();
      checklistRunning = true;
      startButton.disabled = true;
      startButton.setAttribute("aria-busy", "true");
      const items = [...workspace.querySelectorAll(".audit-categories button")];
      for (const item of items) {
        item.classList.remove("is-checked");
        const mark = item.querySelector(".audit-checkmark");
        if (mark) mark.hidden = true;
      }
      for (const item of items) {
        await new Promise(resolve => window.setTimeout(resolve, 260));
        item.classList.add("is-checked");
        const mark = item.querySelector(".audit-checkmark");
        if (mark) mark.hidden = false;
      }
      // Preserve the clicked submit button's name/value ("action=start").
      startButton.disabled = false;
      startButton.removeAttribute("aria-busy");
      startForm.requestSubmit(startButton);
    });
  }
})();
