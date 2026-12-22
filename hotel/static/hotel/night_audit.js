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
  
  // Spreadsheet-like sorting and drag-to-resize for the final pricing review.
  workspace.querySelectorAll("[data-audit-spreadsheet]").forEach(table => {
    const headers = [...table.querySelectorAll("thead th")];
    headers.forEach((th, index) => {
      th.style.position = "sticky";
      const grip = document.createElement("span");
      grip.className = "audit-col-resize";
      grip.setAttribute("aria-hidden", "true");
      th.appendChild(grip);
      th.addEventListener("click", event => {
        if (event.target === grip) return;
        const body = table.tBodies[0];
        const rows = [...body.rows].filter(row => row.cells.length === headers.length);
        const ascending = th.dataset.sortDirection !== "asc";
        rows.sort((a,b) => {
          const av = a.cells[index].querySelector("input")?.value ?? a.cells[index].textContent.trim();
          const bv = b.cells[index].querySelector("input")?.value ?? b.cells[index].textContent.trim();
          const an = Number(av.replace(",", ".")), bn = Number(bv.replace(",", "."));
          return Number.isFinite(an) && Number.isFinite(bn) && av !== "" && bv !== ""
            ? (ascending ? an-bn : bn-an)
            : (ascending ? av.localeCompare(bv,"tr") : bv.localeCompare(av,"tr"));
        });
        rows.forEach(row => body.appendChild(row));
        headers.forEach(header => delete header.dataset.sortDirection);
        th.dataset.sortDirection = ascending ? "asc" : "desc";
      });
      grip.addEventListener("mousedown", event => {
        event.preventDefault(); event.stopPropagation();
        const startX = event.clientX, startWidth = th.getBoundingClientRect().width;
        const move = moveEvent => {
          const width = Math.max(48, startWidth + moveEvent.clientX - startX);
          const col = table.querySelectorAll("colgroup col")[index];
          if (col) col.style.width = width + "px";
          th.style.width = width + "px";
        };
        const up = () => {
          document.removeEventListener("mousemove", move);
          document.removeEventListener("mouseup", up);
        };
        document.addEventListener("mousemove", move);
        document.addEventListener("mouseup", up);
      });
    });
  });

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
