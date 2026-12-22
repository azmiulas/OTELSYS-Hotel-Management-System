(() => {
  const root = document.querySelector(".registered-shell");
  if (!root) return;
  const rows = [...root.querySelectorAll("[data-customer-row]")];
  const panels = [...root.querySelectorAll("[data-history-panel]")];
  const room = root.querySelector("#room-filter");
  const count = root.querySelector("#customer-count");
  const total = root.querySelector("#visible-customer-total");
  const globalSearch = root.querySelector("#customer-global-search");
  const countryFilter = root.querySelector("#filter-country");
  const vipFilter = root.querySelector("#filter-vip");
  const creditFilter = root.querySelector("#filter-credit");
  const memberFilter = root.querySelector("#filter-member");
  const pageSizeSelect = root.querySelector("#customer-page-size");
  const pageInfo = root.querySelector("#customer-page-info");
  const pagination = root.querySelector("#customer-pagination");
  const selectButton = root.querySelector("#select-customer");
  const newReservationButton = root.querySelector("#new-customer-reservation");
  const assignmentForm = root.querySelector("[data-customer-assignment-form]");
  const selectionError = root.querySelector("#customer-selection-error");
  const editButton = root.querySelector("#edit-customer-button");
  const normalize = value => String(value || "").toLocaleLowerCase("tr-TR").trim();
  let filteredRows = rows.slice();
  let currentPage = 1;
  let selectedRow = null;

  const detailFields = {
    name: "#detail-name", id: "#detail-id", birth: "#detail-birth",
    gender: "#detail-gender", country: "#detail-country", document: "#detail-document",
    email: "#detail-email", phone: "#detail-phone", credit: "#detail-credit",
    member: "#detail-member", vip: "#detail-vip"
  };
  function put(selector, value) {
    const node = root.querySelector(selector);
    if (node) node.textContent = value || "—";
  }
  function updateDetails(row) {
    put(detailFields.name, row.dataset.name);
    put(detailFields.id, "(ID: " + row.dataset.customerId + ")");
    put(detailFields.birth, row.dataset.birth);
    put(detailFields.gender, row.dataset.gender);
    put(detailFields.country, row.dataset.country);
    put(detailFields.document, row.dataset.document);
    put(detailFields.email, row.dataset.email);
    put(detailFields.phone, row.dataset.phone);
    put(detailFields.credit, row.dataset.credit);
    put(detailFields.member, row.dataset.member === "1" ? "✓ Aktif" : "—");
    put(detailFields.vip, row.dataset.vip === "1" ? "★" : "—");
    const requestPanel = root.querySelector("#detail-requests");
    requestPanel.replaceChildren();
    const requests = [row.dataset.description, row.dataset.creditDescription].filter(Boolean);
    if (requests.length) {
      requests.forEach(value => {
        const line = document.createElement("div");
        line.className = "rc-request-line";
        line.textContent = value;
        requestPanel.append(line);
      });
    } else {
      const empty = document.createElement("span");
      empty.className = "rc-no-selection";
      empty.textContent = "Bu müşteri için kayıtlı istek veya açıklama bulunmuyor.";
      requestPanel.append(empty);
    }
    if (editButton) { editButton.disabled = false; editButton.dataset.url = row.dataset.entryUrl || ""; }
  }
  function selectRow(row) {
    if (!row || row.hidden) return;
    selectedRow = row;
    rows.forEach(item => {
      item.classList.toggle("selected", item === row);
      const check = item.querySelector(".rc-row-check");
      if (check) check.setAttribute("aria-checked", item === row ? "true" : "false");
    });
    panels.forEach(panel => { panel.hidden = panel.id !== row.dataset.history; });
    updateDetails(row);
    if (selectButton && row.dataset.selectUrl) {
      selectButton.disabled = false;
      selectButton.dataset.url = row.dataset.selectUrl;
      selectButton.dataset.customerId = row.dataset.customerId;
    }
    if (newReservationButton) {
      newReservationButton.disabled = false;
      newReservationButton.dataset.url = newReservationButton.dataset.baseUrl + "?customer=" + encodeURIComponent(row.dataset.customerId);
    }
  }
  function renderPagination() {
    const size = Number(pageSizeSelect?.value || 15);
    const pages = Math.max(1, Math.ceil(filteredRows.length / size));
    currentPage = Math.min(currentPage, pages);
    const start = (currentPage - 1) * size;
    const pageRows = new Set(filteredRows.slice(start, start + size));
    rows.forEach(row => { row.hidden = !pageRows.has(row); });
    count.textContent = filteredRows.length.toLocaleString("tr-TR") + " kayıt";
    total.textContent = filteredRows.length.toLocaleString("tr-TR");
    pageInfo.textContent = "Sayfa " + currentPage + " / " + pages;
    pagination.replaceChildren();
    const addButton = (label, page, disabled, active = false) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.disabled = disabled;
      if (active) button.className = "active";
      button.addEventListener("click", () => { currentPage = page; renderPagination(); });
      pagination.append(button);
    };
    addButton("«", 1, currentPage === 1);
    addButton("‹", currentPage - 1, currentPage === 1);
    const candidates = new Set([1, pages, currentPage - 1, currentPage, currentPage + 1, currentPage + 2]);
    const sorted = [...candidates].filter(n => n >= 1 && n <= pages).sort((a,b) => a-b);
    let previous = 0;
    sorted.forEach(page => {
      if (previous && page - previous > 1) {
        const dots = document.createElement("span");
        dots.textContent = "…";
        dots.className = "rc-page-dots";
        pagination.append(dots);
      }
      addButton(String(page), page, false, page === currentPage);
      previous = page;
    });
    addButton("›", currentPage + 1, currentPage === pages);
    addButton("»", pages, currentPage === pages);
  }
  function applyFilters() {
    const query = normalize(globalSearch?.value);
    filteredRows = rows.filter(row => {
      const text = normalize(row.textContent + " " + row.dataset.name);
      const matchQuery = !query || text.includes(query);
      const matchRoom = !room?.value || row.dataset.rooms.split("|").includes(room.value);
      const matchCountry = !countryFilter?.value || normalize(row.dataset.country) === normalize(countryFilter.value);
      const matchVip = !vipFilter?.value || row.dataset.vip === vipFilter.value;
      const matchCredit = !creditFilter?.value || normalize(row.dataset.credit).includes(normalize(creditFilter.options[creditFilter.selectedIndex].text));
      const matchMember = !memberFilter?.value || row.dataset.member === memberFilter.value;
      return matchQuery && matchRoom && matchCountry && matchVip && matchCredit && matchMember;
    });
    currentPage = 1;
    if (selectedRow && !filteredRows.includes(selectedRow)) {
      selectedRow.classList.remove("selected");
      selectedRow = null;
      panels.forEach(panel => { panel.hidden = true; });
      Object.values(detailFields).forEach(selector => put(selector, "—"));
      put(detailFields.name, "Henüz müşteri seçilmedi");
      root.querySelector("#detail-requests").innerHTML = '<span class="rc-no-selection">Müşteri seçildiğinde istek ve açıklamalar burada görüntülenir.</span>';
      if (selectButton) { selectButton.disabled = true; delete selectButton.dataset.url; }
      if (newReservationButton) { newReservationButton.disabled = true; delete newReservationButton.dataset.url; }
      if (editButton) { editButton.disabled = true; delete editButton.dataset.url; }
    }
    renderPagination();
  }
  function visibleRows() { return filteredRows.filter(row => !row.hidden); }
  const popupMode = root.dataset.customerPopup === "true";
  function openCustomerRecord(url) {
    if (!url) return;
    if (popupMode) {
      const target = new URL(url, window.location.href);
      target.searchParams.set("popup", "1");
      window.location.assign(target.href);
    } else {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  }
  function moveSelection(direction) {
    if (!filteredRows.length) return;
    const index = filteredRows.indexOf(selectedRow);
    let next = index < 0 ? (direction > 0 ? 0 : filteredRows.length - 1) : Math.max(0, Math.min(filteredRows.length - 1, index + direction));
    const size = Number(pageSizeSelect?.value || 15);
    const page = Math.floor(next / size) + 1;
    if (page !== currentPage) { currentPage = page; renderPagination(); }
    const row = filteredRows[next];
    selectRow(row);
    row.focus({preventScroll:true});
    row.scrollIntoView({block:"nearest"});
  }
  rows.forEach(row => {
    row.addEventListener("click", () => selectRow(row));
    row.addEventListener("dblclick", () => {
      selectRow(row);
      if (assignmentForm && selectButton && !selectButton.disabled) selectButton.click();
      else {
        const url = row.dataset.entryUrl || row.dataset.selectUrl;
        if (url) openCustomerRecord(url);
      }
    });
    row.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); selectRow(row); }
    });
  });
  document.addEventListener("keydown", event => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    if (event.target?.matches("input,select,textarea,[contenteditable='true']")) return;
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    moveSelection(event.key === "ArrowDown" ? 1 : -1);
  });
  [globalSearch].filter(Boolean).forEach(input => input.addEventListener("input", applyFilters));
  [room,countryFilter,vipFilter,creditFilter,memberFilter].filter(Boolean).forEach(select => select.addEventListener("change", applyFilters));
  root.querySelector("#apply-customer-filters")?.addEventListener("click", applyFilters);
  root.querySelector("#clear-customer-filters")?.addEventListener("click", () => {
    if (globalSearch) globalSearch.value = "";
    [room,countryFilter,vipFilter,creditFilter,memberFilter].filter(Boolean).forEach(select => { select.value = ""; });
    applyFilters();
  });
  pageSizeSelect?.addEventListener("change", () => { currentPage = 1; renderPagination(); });
  editButton?.addEventListener("click", () => { if (editButton.dataset.url) openCustomerRecord(editButton.dataset.url); });
  root.querySelector(".rc-mobile-filter")?.addEventListener("click", () => root.querySelector(".rc-filterbar")?.classList.toggle("show-mobile-filters"));
  if (newReservationButton) newReservationButton.addEventListener("click", () => {
    if (!newReservationButton.disabled && newReservationButton.dataset.url) window.open(newReservationButton.dataset.url, "_blank", "noopener,noreferrer");
  });
  if (selectButton) selectButton.addEventListener("click", async () => {
    if (!selectButton.dataset.url) return;
    const customerName = selectedRow?.dataset.name || "seçilen misafir";
    if (!window.confirm(customerName + " isimli misafiri bu rezervasyon satırına eklemek istediğinizden emin misiniz?")) return;
    if (!assignmentForm) { window.location.assign(selectButton.dataset.url); return; }
    selectButton.disabled = true;
    selectionError.hidden = true;
    try {
      const body = new URLSearchParams(new FormData(assignmentForm));
      body.set("customer", selectButton.dataset.customerId);
      const response = await fetch(selectButton.dataset.url, {method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body});
      if (!response.headers.get("content-type")?.includes("application/json")) throw new Error(root.dataset.customerError);
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || root.dataset.customerError);
      if (window.opener && !window.opener.closed) {
        // Return to the exact page that launched customer search (folio or reservation).
        // Reloading it preserves its URL, selected room/plan and active screen context.
        window.opener.location.reload();
        window.opener.focus();
        window.close();
      } else {
        window.location.assign(result.redirect_url);
      }
    } catch (error) {
      selectionError.textContent = error instanceof TypeError || error instanceof SyntaxError ? root.dataset.customerError : error.message;
      selectionError.hidden = false;
      selectButton.disabled = false;
    }
  });
  renderPagination();
})();
