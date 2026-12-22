const rows = [...document.querySelectorAll("[data-search-row]")];
const detail = document.querySelector("[data-search-detail]");
const edit = document.querySelector("[data-search-edit]");
const checkin = document.querySelector("[data-search-checkin]");
let historyMode = false;
const setLink = (link, url) => {
  if (!link) return;
  if (url) {
    link.href = url;
    link.removeAttribute("aria-disabled");
    if (historyMode && link !== edit) link.setAttribute("aria-disabled", "true");
  } else {
    link.removeAttribute("href");
    link.setAttribute("aria-disabled", "true");
  }
};
const selectRow = (row) => {
  document.querySelector("[data-search-row].is-selected")?.classList.remove("is-selected");
  row.classList.add("is-selected");
  setLink(detail, row.dataset.detailUrl);
  setLink(edit, row.dataset.editUrl);
  setLink(checkin, row.dataset.checkinUrl);
};
const openReservation = (row) => {
  if (row.dataset.editUrl) {
    window.parent.postMessage(
      { type: "reservation-search-edit", url: new URL(row.dataset.editUrl, window.location.href).href },
      window.location.origin
    );
  }
};
for (const row of rows) {
  row.addEventListener("click", () => {
    selectRow(row);
    openReservation(row);
  });
  row.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      selectRow(row);
      openReservation(row);
    }
  });
}
if (rows.length) selectRow(rows[0]);
const filterRow = document.querySelector("[data-search-filters]");
const headers = [...document.querySelectorAll("thead tr:first-child th")];
let filters = headers.map((header, index) => {
  if (!filterRow) return null;
  const cell = document.createElement("th");
  filterRow.append(cell);
  if (index === 0) return null;
  const input = document.createElement("input");
  input.type = "search";
  input.setAttribute("aria-label", header.textContent.trim());
  cell.append(input);
  return input;
});
const normalize = (text) => text.toLocaleLowerCase("tr");
const updateTotals = () => {
  const rooms = document.querySelector("[data-total-rooms]");
  const guests = document.querySelector("[data-total-guests]");
  if (!rooms || !guests) return;
  rooms.value = rows.filter((row) => !row.hidden).reduce((sum, row) => sum + Number(row.dataset.roomCount), 0);
  guests.value = rows.filter((row) => !row.hidden).reduce((sum, row) => sum + Number(row.dataset.guestCount), 0);
};
updateTotals();
for (const filter of filters) {
  filter?.addEventListener("input", () => {
    for (const row of rows) {
      row.hidden = filters.some((input, index) =>
        input && !normalize(row.cells[index]?.textContent || "").includes(normalize(input.value.trim()))
      );
      let guestRow = row.nextElementSibling;
      while (guestRow?.hasAttribute("data-search-guest")) {
        guestRow.hidden = row.hidden;
        guestRow = guestRow.nextElementSibling;
      }
    }
    updateTotals();
    const selected = rows.find((row) => row.classList.contains("is-selected") && !row.hidden);
    if (!selected) {
      const firstVisible = rows.find((row) => !row.hidden);
      if (firstVisible) selectRow(firstVisible);
      else {
        document.querySelector("[data-search-row].is-selected")?.classList.remove("is-selected");
        setLink(detail, null);
        setLink(edit, null);
        setLink(checkin, null);
      }
      document.querySelectorAll(".arrival-filters input").forEach((input) => {
        if (input.type !== "hidden") input.addEventListener("change", () => input.form.requestSubmit());
      });
    }
  });
}
edit?.addEventListener("click", (event) => {
  event.preventDefault();
  if (edit.hasAttribute("href")) {
    window.parent.postMessage({ type: "reservation-search-edit", url: edit.href }, window.location.origin);
  }
});
document.querySelectorAll("[data-search-close]").forEach((button) => {
  button.addEventListener("click", () => window.parent.postMessage("reservation-search-close", window.location.origin));
});
document.querySelector("[data-search-new]").addEventListener("click", (event) => {
  event.preventDefault();
  window.parent.postMessage("reservation-search-new", window.location.origin);
});

/* Show reservation search dates in Turkish day.month.year order.
   Convert back to ISO immediately before native form submission. */
for (const form of document.querySelectorAll(".arrival-filters, .departure-filters")) {
  const dateFields = [...form.querySelectorAll('input[type="date"]')];
  for (const field of dateFields) {
    const iso = field.value;
    field.type = "text";
    field.inputMode = "numeric";
    field.placeholder = "GG.AA.YYYY";
    field.autocomplete = "off";
    field.maxLength = 10;
    field.value = iso && /^\d{4}-\d{2}-\d{2}$/.test(iso)
      ? iso.slice(8,10) + "." + iso.slice(5,7) + "." + iso.slice(0,4)
      : "";
    field.dataset.dateDisplay = "dmy";
    field.addEventListener("input", () => {
      const digits = field.value.replace(/\D/g, "").slice(0, 8);
      field.value = digits.length > 4
        ? digits.slice(0,2) + "." + digits.slice(2,4) + "." + digits.slice(4)
        : digits.length > 2 ? digits.slice(0,2) + "." + digits.slice(2) : digits;
    });
  }
  form.addEventListener("submit", (event) => {
    for (const field of dateFields) {
      const value = field.value.trim();
      if (!value) continue;
      const match = value.match(/^(\d{2})\.(\d{2})\.(\d{4})$/);
      if (!match) {
        event.preventDefault();
        field.setCustomValidity("Tarihi GG.AA.YYYY biçiminde girin.");
        field.reportValidity();
        field.addEventListener("input", () => field.setCustomValidity(""), { once: true });
        return;
      }
      const [, day, month, year] = match;
      const parsed = new Date(Number(year), Number(month)-1, Number(day));
      if (parsed.getFullYear() !== Number(year) || parsed.getMonth() !== Number(month)-1 || parsed.getDate() !== Number(day)) {
        event.preventDefault();
        field.setCustomValidity("Geçerli bir tarih girin.");
        field.reportValidity();
        field.addEventListener("input", () => field.setCustomValidity(""), { once: true });
        return;
      }
      field.value = year + "-" + month + "-" + day;
    }
  });
}

/* Click a column heading to sort its reservation rows; click again to reverse. */
const table = document.querySelector(".search-table-wrap table");
if (table) {
  const headCells = [...table.querySelectorAll("thead tr:first-child th")];
  const body = table.tBodies[0];
  const sortableRows = [...body.querySelectorAll("[data-search-row]")];
  const groups = sortableRows.map(row => {
    const attached = [];
    let next = row.nextElementSibling;
    while (next?.hasAttribute("data-search-guest")) {
      attached.push(next);
      next = next.nextElementSibling;
    }
    return { row, attached };
  });
  const parseSortValue = value => {
    const text = value.trim();
    const date = text.match(/^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$/);
    if (date) return { type: "number", value: Number(date[3] + date[2].padStart(2,"0") + date[1].padStart(2,"0")) };
    const numeric = text.replace(/\s/g,"").replace(/\.(?=\d{3}(?:\D|$))/g,"").replace(",",".");
    if (numeric && /^-?\d+(?:\.\d+)?$/.test(numeric)) return { type: "number", value: Number(numeric) };
    return { type: "text", value: normalize(text) };
  };
  headCells.forEach((header, column) => {
    if (column === 0) return;
    header.classList.add("is-sortable");
    header.tabIndex = 0;
    header.setAttribute("role","button");
    header.setAttribute("aria-label", header.textContent.trim() + " sıralaması");
    let direction = 0;
    const sort = () => {
      direction = direction === 1 ? -1 : 1;
      headCells.forEach(cell => cell.removeAttribute("aria-sort"));
      header.setAttribute("aria-sort", direction === 1 ? "ascending" : "descending");
      const visible = groups.filter(group => !group.row.hidden);
      const hidden = groups.filter(group => group.row.hidden);
      visible.sort((a,b) => {
        const activeColumn = [...header.parentElement.cells].indexOf(header);
        const av = parseSortValue(a.row.cells[activeColumn]?.textContent || "");
        const bv = parseSortValue(b.row.cells[activeColumn]?.textContent || "");
        const result = av.type === "number" && bv.type === "number"
          ? av.value - bv.value
          : String(av.value).localeCompare(String(bv.value),"tr",{numeric:true,sensitivity:"base"});
        return result * direction;
      });
      [...visible,...hidden].forEach(group => {
        body.append(group.row);
        group.attached.forEach(guest => body.append(guest));
      });
    };
    header.addEventListener("click", sort);
    header.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); sort(); }
    });
  });
}


/* Excel-like column controls: resize from the right edge and drag headers to reorder.
   Keep every cell in a column aligned, including the filter row and guest rows. */
const activeTable = document.querySelector(".search-table-wrap table");
if (activeTable) {
  const allRows = [...activeTable.querySelectorAll("tr")];
  const mainHeader = activeTable.querySelector("thead tr:first-child");
  const columnHeaders = [...mainHeader.cells];
  const minColumnWidth = 42;
  const moveColumn = (from, to) => {
    if (from === to || from < 0 || to < 0) return;
    for (const row of allRows) {
      const cell = row.cells[from];
      if (!cell) continue;
      const reference = row.cells[to];
      if (from < to) reference.after(cell);
      else reference.before(cell);
    }
    columnHeaders.splice(to, 0, columnHeaders.splice(from, 1)[0]);
    if (filterRow) filters = [...filterRow.rows[0].cells].map(cell => cell.querySelector("input"));
  };
  columnHeaders.forEach((header, index) => {
    if (index === 0) return;
    header.classList.add("column-resizable", "column-draggable");
    header.draggable = true;
    const grip = document.createElement("span");
    grip.className = "column-resize-grip";
    grip.setAttribute("role", "separator");
    grip.setAttribute("aria-orientation", "vertical");
    grip.setAttribute("aria-label", header.textContent.trim() + " sütun genişliği");
    header.append(grip);
    grip.addEventListener("pointerdown", event => {
      event.preventDefault();
      event.stopPropagation();
      const startX = event.clientX;
      const startWidth = header.getBoundingClientRect().width;
      const columnIndex = [...header.parentElement.cells].indexOf(header);
      const cells = allRows.map(row => row.cells[columnIndex]).filter(Boolean);
      header.classList.add("is-resizing");
      grip.setPointerCapture?.(event.pointerId);
      const move = pointerEvent => {
        const width = Math.max(minColumnWidth, startWidth + pointerEvent.clientX - startX);
        cells.forEach(cell => { cell.style.width = width + "px"; cell.style.minWidth = width + "px"; });
      };
      const stop = () => {
        header.classList.remove("is-resizing");
        grip.removeEventListener("pointermove", move);
        grip.removeEventListener("pointerup", stop);
        grip.removeEventListener("pointercancel", stop);
      };
      grip.addEventListener("pointermove", move);
      grip.addEventListener("pointerup", stop);
      grip.addEventListener("pointercancel", stop);
    });
    header.addEventListener("dragstart", event => {
      if (event.target === grip) { event.preventDefault(); return; }
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", String([...header.parentElement.cells].indexOf(header)));
      header.classList.add("is-dragging");
    });
    header.addEventListener("dragend", () => {
      columnHeaders.forEach(cell => cell.classList.remove("is-dragging", "is-drop-target"));
    });
    header.addEventListener("dragover", event => {
      event.preventDefault();
      header.classList.add("is-drop-target");
      event.dataTransfer.dropEffect = "move";
    });
    header.addEventListener("dragleave", () => header.classList.remove("is-drop-target"));
    header.addEventListener("drop", event => {
      event.preventDefault();
      header.classList.remove("is-drop-target");
      const from = Number(event.dataTransfer.getData("text/plain"));
      const to = [...header.parentElement.cells].indexOf(header);
      moveColumn(from, to);
    });
  });
}

/* "Tüm Rezervasyonlar" is a read-only history mode. Only Düzenle remains available. */
const allReservations = document.querySelector('.arrival-filters input[name="all_reservations"]');
const arrivalForm = document.querySelector(".arrival-filters");
const applyAllReservationsMode = () => {
  if (!allReservations || !arrivalForm) return;
  historyMode = allReservations.checked;
  arrivalForm.querySelectorAll('input[name="start"], input[name="end"], input[name="show_guests"], button[type="submit"]').forEach(control => {
    control.disabled = historyMode;
    control.setAttribute("aria-disabled", String(historyMode));
  });
  [checkin, detail].forEach(link => {
    if (!link) return;
    link.setAttribute("aria-disabled", String(historyMode));
  });
  document.querySelectorAll(".arrivals-actions > a[href]").forEach(link => {
    if (link === edit) return;
    link.setAttribute("aria-disabled", String(historyMode));
  });
  document.querySelectorAll("[data-search-row]").forEach(row => {
    row.dataset.historyMode = String(historyMode);
  });
  document.querySelectorAll(".arrivals-actions a, .search-tabs a, [data-search-new]").forEach(link => {
    link.setAttribute("aria-disabled", String(historyMode));
    link.onclick = event => {
      if (allReservations.checked && link !== edit) event.preventDefault();
    };
  });
};
allReservations?.addEventListener("change", () => arrivalForm.requestSubmit());
applyAllReservationsMode();
