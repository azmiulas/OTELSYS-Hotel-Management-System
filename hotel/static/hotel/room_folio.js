// Detect the folio's actual rendered theme (including the in-app dark-mode toggle).
const guestThemeSample = document.querySelector(".guest-table tbody tr[data-guest-row] td, .guest-table tbody tr:first-child td");
if (guestThemeSample) {
  const bg = getComputedStyle(guestThemeSample).backgroundColor.match(/[\d.]+/g)?.map(Number);
  if (bg?.length >= 3) {
    const [r, g, b] = bg.slice(0, 3).map((value) => {
      const channel = value / 255;
      return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
    });
    const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    if (luminance < 0.35) document.body.classList.add("folio-dark-guest-contrast");
  }
}

const folioCheckoutDialog = document.querySelector("[data-folio-checkout-popup]");
const folioCheckoutFrame = folioCheckoutDialog?.querySelector("[data-folio-checkout-frame]");
if (folioCheckoutDialog && folioCheckoutFrame) {
  document.addEventListener("click", (event) => {
    const link = event.target instanceof Element
      ? event.target.closest("[data-folio-checkout-action]")
      : null;
    if (!link) return;
    event.preventDefault();
    const modalUrl = link.dataset.checkoutModalUrl || link.href;
    if (!modalUrl) return;
    folioCheckoutFrame.src = modalUrl;
    if (!folioCheckoutDialog.open) folioCheckoutDialog.showModal();
  });
  window.addEventListener("message", (event) => {
    if (event.origin !== window.location.origin) return;
    if (event.data?.type === "otelsys-checkout-close" || event.data === "checkout-completed") {
      folioCheckoutDialog.close();
      folioCheckoutFrame.src = "about:blank";
      window.location.assign(document.querySelector("[data-folio-screen]")?.dataset.folioRoomsUrl || "/");
    }
  });
  folioCheckoutDialog.addEventListener("click", (event) => {
    if (event.target === folioCheckoutDialog) {
      folioCheckoutDialog.close();
      folioCheckoutFrame.src = "about:blank";
    }
  });
}

const movementTable = document.querySelector(".movement-table");
const movementRows = movementTable?.querySelector("tbody");
const selectionError = document.querySelector("[data-selection-error]");
const movementMenu = document.querySelector("[data-movement-menu]");
const ledgerBody = document.querySelector(".folio-ledger-body");

// Keep Excel-like resize/reorder controls on the first data row; hide column labels.
if (movementTable && movementRows) {
  const headers = [...movementTable.querySelectorAll("thead th")];
  const bodyRows = [...movementRows.rows];
  const controlRow = bodyRows.find(row => row.cells.length === headers.length);
  const key = (movementTable.dataset.selectionKey || "folio-ledger") + "-columns-v1";
  const minWidth = 44;
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch (_) {}
  headers.forEach((th,index) => { th.dataset.columnIndex=String(index); bodyRows.forEach(row=>{if(row.cells[index])row.cells[index].dataset.columnIndex=String(index);}); });
  let colgroup=movementTable.querySelector("colgroup");
  if(!colgroup){colgroup=document.createElement("colgroup");headers.forEach(()=>colgroup.append(document.createElement("col")));movementTable.insertBefore(colgroup,movementTable.firstChild);}
  const defaults=[44,96,64,62,76,82,128,260,92,92,100,90];
  const widths=Array.isArray(saved.widths)&&saved.widths.length===headers.length?saved.widths:defaults;
  [...colgroup.children].forEach((col,i)=>{col.style.width=Math.max(minWidth,Number(widths[i])||defaults[i]||90)+"px";});
  const order=Array.isArray(saved.order)&&saved.order.length===headers.length&&new Set(saved.order).size===headers.length?saved.order:headers.map((_,i)=>i);
  const persist=()=>{try{
    const values=[];
    [...colgroup.children].forEach((col,i)=>{const th=[...movementTable.querySelectorAll("thead th")][i];if(th)values[Number(th.dataset.columnIndex)]=Math.round(col.getBoundingClientRect().width);});
    localStorage.setItem(key,JSON.stringify({widths:values,order:[...movementTable.querySelectorAll("thead th")].map(th=>Number(th.dataset.columnIndex))}));
  }catch(_){}};
  const applyOrder=next=>{
    const head=movementTable.tHead&&movementTable.tHead.rows[0];if(!head)return;
    const oldHeads=[...head.cells],oldCols=[...colgroup.children],rows=[...movementTable.tBodies].flatMap(body=>[...body.rows]);
    next.forEach(index=>{const pos=oldHeads.findIndex(cell=>Number(cell.dataset.columnIndex)===index);const th=oldHeads[pos],col=oldCols[pos];if(th)head.append(th);if(col)colgroup.append(col);rows.forEach(row=>{const cell=[...row.cells].find(item=>Number(item.dataset.columnIndex)===index);if(cell)row.append(cell);});});
  };
  applyOrder(order);
  if(controlRow){
    const cells=[...controlRow.cells];
    cells.forEach(cell=>{
      cell.classList.add("folio-column-control-cell");
      const handle=document.createElement("span");handle.className="folio-column-resizer";handle.setAttribute("role","separator");handle.setAttribute("aria-orientation","vertical");handle.setAttribute("aria-label","Sütun genişliğini değiştir");cell.append(handle);
      handle.addEventListener("pointerdown",event=>{
        event.preventDefault();event.stopPropagation();const col=[...colgroup.children][[...controlRow.cells].indexOf(cell)];if(!col)return;
        const x=event.clientX,w=col.getBoundingClientRect().width;if(handle.setPointerCapture)handle.setPointerCapture(event.pointerId);
        const move=e=>{col.style.width=Math.max(minWidth,w+e.clientX-x)+"px";};
        const up=()=>{handle.removeEventListener("pointermove",move);handle.removeEventListener("pointerup",up);handle.removeEventListener("pointercancel",up);persist();};
        handle.addEventListener("pointermove",move);handle.addEventListener("pointerup",up);handle.addEventListener("pointercancel",up);
      });
      cell.tabIndex=0;
      cell.addEventListener("keydown",event=>{if(event.key!=="ArrowLeft"&&event.key!=="ArrowRight")return;event.preventDefault();const col=[...colgroup.children][[...controlRow.cells].indexOf(cell)];if(!col)return;col.style.width=Math.max(minWidth,col.getBoundingClientRect().width+(event.key==="ArrowRight"?12:-12))+"px";persist();});
    });
    let dragIndex=null,timer=null,point=null;
    const finish=()=>{
      clearTimeout(timer);timer=null;if(dragIndex===null)return;
      const target=point&&document.elementFromPoint(point.x,point.y)?.closest(".folio-column-control-cell");
      if(target&&Number(target.dataset.columnIndex)!==dragIndex){const next=[...movementTable.querySelectorAll("thead th")].map(th=>Number(th.dataset.columnIndex));const from=next.indexOf(dragIndex),to=next.indexOf(Number(target.dataset.columnIndex));if(from>=0&&to>=0){next.splice(from,1);next.splice(to,0,dragIndex);applyOrder(next);persist();}}
      cells.forEach(cell=>cell.classList.remove("folio-column-dragging"));dragIndex=null;point=null;
    };
    document.addEventListener("pointermove",event=>{if(dragIndex!==null)point={x:event.clientX,y:event.clientY};});document.addEventListener("pointerup",finish);
    cells.forEach(cell=>{
      cell.addEventListener("pointerdown",event=>{if(event.target.closest(".folio-column-resizer")||event.button===2)return;point={x:event.clientX,y:event.clientY};const index=Number(cell.dataset.columnIndex);timer=setTimeout(()=>{dragIndex=index;cell.classList.add("folio-column-dragging");},220);});
      cell.addEventListener("pointermove",event=>{if(timer){point={x:event.clientX,y:event.clientY};if(Math.abs(event.movementX)+Math.abs(event.movementY)>7&&dragIndex===null){clearTimeout(timer);timer=null;}}if(dragIndex!==null)point={x:event.clientX,y:event.clientY};});
      cell.addEventListener("pointerup",finish);cell.addEventListener("pointercancel",finish);cell.addEventListener("pointerleave",()=>{if(dragIndex===null){clearTimeout(timer);timer=null;}});
    });
  }
}
const storageKey = movementTable.dataset.selectionKey;
const priceDialog = document.querySelector("[data-folio-price-dialog]");
const priceForm = priceDialog?.querySelector("[data-folio-price-form]");
const rateTypeSelect = priceForm?.querySelector('[name="exchange_rate_type"]');
const fixedRateField = priceForm?.querySelector(".folio-fixed-rate-field");
let selectedMovements = new Set();
let storageAvailable = true;


const cancelDialog = document.querySelector("[data-folio-cancel-dialog]");
const cancelForm = cancelDialog?.querySelector("[data-folio-cancel-form]");
const cancelMenuButton = movementMenu?.querySelector?.("[data-movement-cancel]");
const transferMenuButton = movementMenu?.querySelector?.("[data-movement-transfer]");
const transferAllMenuButton = movementMenu?.querySelector?.("[data-movement-transfer-all]");
const postingViewButton = movementMenu?.querySelector("[data-movement-posting-view]");
const printMovementsButton = movementMenu?.querySelector("[data-movement-print]");
if (printMovementsButton) {
  printMovementsButton.addEventListener("click", () => {
    movementMenu.hidden = true;
    const selectedRows = [...movementRows.querySelectorAll(".movement-select:checked")]
      .map(input => input.closest("tr"))
      .filter(Boolean);
    if (!selectedRows.length) {
      window.alert("Yazdırmak için önce folyo hareketi seçin.");
      return;
    }
    const printWindow = window.open("", "_blank");
    if (!printWindow) {
      window.alert("Yazdırma penceresi açılamadı. Lütfen açılır pencereye izin verin.");
      return;
    }
    const table = movementTable.cloneNode(false);
    const header = movementTable.tHead?.cloneNode(true);
    if (header) table.append(header);
    const body = document.createElement("tbody");
    selectedRows.forEach(row => {
      const copy = row.cloneNode(true);
      const checkbox = copy.querySelector(".movement-select");
      if (checkbox) checkbox.closest("td").textContent = "✓";
      copy.removeAttribute("class");
      body.append(copy);
    });
    table.append(body);
    const title = document.querySelector(".folio-title strong")?.textContent?.trim() || "Folyo Hareketleri";
    printWindow.document.open();
    printWindow.document.write("<!doctype html><html lang=\"tr\"><head><meta charset=\"utf-8\"><title></title><style>body{font:12px Arial,sans-serif;color:#172033;margin:18px}h2{font-size:17px;margin:0 0 14px}table{border-collapse:collapse;width:100%;table-layout:auto}th,td{border:1px solid #9aa6b2;padding:6px;text-align:left;vertical-align:top;font-size:10px}th{background:#eaf1f8;font-weight:700}tr{break-inside:avoid}@media print{body{margin:8mm}th{print-color-adjust:exact;-webkit-print-color-adjust:exact}}</style></head><body><h2></h2></body></html>");
    printWindow.document.title = title + " - Seçili Hareketler";
    printWindow.document.querySelector("h2").textContent = title + " · Seçili Hareketler";
    printWindow.document.body.append(table);
    printWindow.document.close();
    printWindow.focus();
    printWindow.setTimeout(() => printWindow.print(), 300);
  });
}
const postingApprovalDialog = document.querySelector("[data-posting-approval-dialog]");
if (postingViewButton && postingApprovalDialog) {
  const closePostingApproval = () => postingApprovalDialog.close();
  postingViewButton.addEventListener("click", () => {
    movementMenu.hidden = true;
    const checked = [...movementRows.querySelectorAll(".movement-select:checked")];
    if (checked.length !== 1 || !checked[0].value.startsWith("posting-")) return;
    const row = checked[0].closest("tr[data-posting-row]");
    if (!row) return;
    const fields = {
      date: "date", time: "time", room: "room", folio: "folio",
      document: "id", "hotel-date": "hotelDate", amount: "amount",
      currency: "currency", account: "account", description: "description",
    };
    Object.entries(fields).forEach(([field, key]) => {
      const target = postingApprovalDialog.querySelector(`[data-approval-${field}]`);
      if (target) target.textContent = row.dataset[`posting${key[0].toUpperCase()}${key.slice(1)}`] || "—";
    });
    const amount = postingApprovalDialog.querySelector("[data-approval-amount]");
    if (amount) amount.textContent = `${row.dataset.postingAmount || "—"} ${row.dataset.postingCurrency || ""}`.trim();
    const documentNo = postingApprovalDialog.querySelector("[data-approval-document]");
    if (documentNo) documentNo.textContent = row.dataset.postingId || "—";
    postingApprovalDialog.showModal();
  });
  postingApprovalDialog.querySelector("[data-approval-close]")?.addEventListener("click", closePostingApproval);
  postingApprovalDialog.addEventListener("click", event => {
    if (event.target === postingApprovalDialog) closePostingApproval();
  });
}

const transferDialog = document.querySelector("[data-folio-transfer-dialog]");
const transferFrame = transferDialog?.querySelector("[data-folio-transfer-frame]");
transferMenuButton?.addEventListener("click", () => {
  movementMenu.hidden = true;
  const values = [...movementRows.querySelectorAll(".movement-select:checked")].map((input) => input.value);
  if (!values.length || !transferDialog || !transferFrame) return;
  const transferPath = window.location.pathname.replace(/\/$/, "") + "/transfer/";
  const url = new URL(transferPath, window.location.href);
  const pageParams = new URL(window.location.href).searchParams;
  const sourceRoom = pageParams.get("room");
  const sourceRoomPlan = pageParams.get("room_plan");
  if (sourceRoom) url.searchParams.set("room", sourceRoom);
  if (sourceRoomPlan) url.searchParams.set("room_plan", sourceRoomPlan);
  url.searchParams.set("modal", "1");
  values.forEach((value) => url.searchParams.append("movement", value));
  transferFrame.src = url.href;
  transferDialog.showModal();
});

transferAllMenuButton?.addEventListener("click", () => {
  movementMenu.hidden = true;
  const inputs = [...movementRows.querySelectorAll(".movement-select")];
  if (!inputs.length || !transferMenuButton || !transferDialog || !transferFrame) return;
  inputs.forEach(input => {
    if (!input.checked) {
      input.checked = true;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    } else {
      selectedMovements.add(input.value);
    }
  });
  if (storageAvailable) {
    try { sessionStorage.setItem(storageKey, JSON.stringify([...selectedMovements])); }
    catch (error) { storageAvailable = false; selectionError.hidden = false; }
  }
  transferMenuButton.click();
});

transferDialog?.addEventListener("click", event => {
  if (event.target === transferDialog) transferDialog.close();
});
window.addEventListener("message", event => {
  if (event.origin !== window.location.origin || event.source !== transferFrame?.contentWindow) return;
  if (event.data === "folio-transfer-close") transferDialog.close();
  if (event.data === "folio-transfer-saved") { transferDialog.close(); window.location.reload(); }
});
transferFrame?.addEventListener("load", () => {
  try {
    const url = new URL(transferFrame.contentWindow.location.href);
    if (url.searchParams.get("transfer_saved") === "1") {
      transferDialog.close();
      window.location.reload();
    }
  } catch (_) {}
});

if (cancelDialog && cancelForm && cancelMenuButton) {
  movementMenu.addEventListener("click", (event) => {
    if (!event.target.closest("[data-movement-cancel]")) return;
    movementMenu.hidden = true;
    const checked = [...movementRows.querySelectorAll(".movement-select:checked")];
    if (checked.length !== 1) return;
    const input = checked[0];
    const [kind, id] = input.value.split("-");
    if (!["payment", "manual"].includes(kind) || !id) return;
    const row = input.closest("tr");
    const cell = index => [...row.cells].find(item => Number(item.dataset.columnIndex) === index);
    const amountIndex = kind === "payment" ? 8 : 9;
    cancelForm.querySelector("[data-cancel-type]").value = kind;
    cancelForm.querySelector("[data-cancel-id]").value = id;
    cancelDialog.querySelector("[data-cancel-date]").textContent = cell(1)?.textContent.trim() || "—";
    cancelDialog.querySelector("[data-cancel-amount]").textContent = `${cell(amountIndex)?.textContent.trim() || "—"} TL`;
    cancelDialog.querySelector("[data-cancel-account]").textContent = cell(6)?.textContent.trim() || "—";
    cancelDialog.showModal();
  });
  cancelDialog.querySelector("[data-cancel-close]")?.addEventListener("click", () => cancelDialog.close());
  cancelForm.addEventListener("submit", (event) => {
    const kind = cancelForm.querySelector("[data-cancel-type]")?.value;
    const label = kind === "manual" ? "posting" : "ödeme";
    if (!window.confirm(`Seçilen ${label} kaydı iptal edilsin mi?`)) event.preventDefault();
  });
}

const folioMenus = document.querySelectorAll(".folio-toolbar .folio-menu");
function closeOtherFolioMenus(activeMenu) {
  folioMenus.forEach((menu) => {
    if (menu !== activeMenu) menu.open = false;
  });
}
folioMenus.forEach((menu) => {
  let mouseInside = false;
  menu.addEventListener("pointerenter", (event) => {
    if (event.pointerType !== "mouse") return;
    mouseInside = true;
    closeOtherFolioMenus(menu);
    menu.open = true;
  });
  menu.addEventListener("pointerleave", (event) => {
    if (event.pointerType !== "mouse") return;
    // The submenu is absolutely positioned outside the summary's visual
    // bounds. Keep the menu open while the pointer moves into any descendant
    // (Kişi Detay / Kişi Ekle); close only after leaving the whole menu.
    if (event.relatedTarget instanceof Node && menu.contains(event.relatedTarget)) return;
    mouseInside = false;
    menu.open = false;
  });
  menu.querySelector("summary").addEventListener("click", (event) => {
    if (mouseInside && event.detail > 0 && (!event.pointerType || event.pointerType === "mouse")) {
      event.preventDefault();
    }
  });
  menu.addEventListener("toggle", () => {
    if (menu.open) closeOtherFolioMenus(menu);
  });
});

const guestRows = document.querySelector(".guest-table tbody");
const customerCheckoutForm = document.querySelector("[data-customer-checkout-form]");
const customerCheckoutDialog = document.querySelector("[data-customer-checkout-confirm]");
// Never leave a stale native confirmation dialog visible after page restore/navigation.
if (customerCheckoutDialog) {
  // A restored or stale dialog must never remain visible on folio page load.
  customerCheckoutDialog.removeAttribute("open");
  if (customerCheckoutDialog.open) customerCheckoutDialog.close();
  window.addEventListener("pageshow", () => {
    customerCheckoutDialog.removeAttribute("open");
    if (customerCheckoutDialog.open) customerCheckoutDialog.close();
  });
}
if (customerCheckoutForm && customerCheckoutDialog) {
  const guestName = customerCheckoutDialog.querySelector("[data-customer-checkout-name]");
  const checkoutButton = customerCheckoutForm.querySelector("[data-customer-checkout]");
  // The minus control opens the existing customer-checkout confirmation
  // directly. It must not rely on a native form-submit event being dispatched.
  checkoutButton?.addEventListener("click", (event) => {
    event.preventDefault();
    const checkoutId = customerCheckoutForm.querySelector('input[name="guest_id"]');
    const rows = [...(guestRows?.querySelectorAll("tr[data-guest-id]") || [])];
    const selectedId = guestRows?.dataset.selectedGuestId || checkoutId?.value || "";
    const activeRows = rows.filter((candidate) =>
      !candidate.classList.contains("guest-checked-out")
    );
    const selectedRow = rows.find((candidate) =>
      candidate.classList.contains("guest-row-active") ||
      candidate.getAttribute("aria-selected") === "true"
    ) || rows.find((candidate) => candidate.getAttribute("data-guest-id") === selectedId) ||
      (activeRows.length === 1 ? activeRows[0] : null);
    const guestId = selectedRow?.getAttribute("data-guest-id") || "";
    const row = rows.find((candidate) => candidate.getAttribute("data-guest-id") === guestId);
    if (!guestId || !row || row.classList.contains("guest-checked-out")) {
      window.alert("Check-Out için önce çıkış yapılacak misafir satırını seçin.");
      return;
    }
    if (checkoutId) checkoutId.value = guestId;
    guestName.textContent = `${row.cells[1]?.textContent.trim() || ""} ${row.cells[0]?.textContent.trim() || ""}`.trim();
    customerCheckoutDialog.showModal();
  });
  customerCheckoutDialog.querySelector("[data-customer-checkout-no]")?.addEventListener("click", () => customerCheckoutDialog.close());
  customerCheckoutDialog.querySelector("[data-customer-checkout-yes]")?.addEventListener("click", () => {
    customerCheckoutDialog.close();
    HTMLFormElement.prototype.submit.call(customerCheckoutForm);
  });
  customerCheckoutDialog.addEventListener("click", (event) => {
    if (event.target === customerCheckoutDialog) customerCheckoutDialog.close();
  });
}
const guestTransferLink = document.querySelector("[data-guest-transfer]");
const guestDetailLink = document.querySelector("[data-guest-detail]");
const cancelGuestInput = document.querySelector("[data-cancel-guest-id]");
let selectedGuestId = "";

// Kişi Transfer, seçili satırın gerçek guest_id değeriyle doğrudan link olur.
// Böylece mobil tarayıcıda menü açılırken JavaScript seçim state'ine bağımlı kalmaz.
if (guestTransferLink) {
  guestTransferLink.style.setProperty("pointer-events", "auto", "important");
  guestTransferLink.tabIndex = 0;
  // Read the selected row at the exact moment of activation. Do not rely on
  // a JS variable that can be reset by another event or mobile menu toggle.
  guestTransferLink.addEventListener("click", (event) => {
    event.preventDefault();
    const rows = [...(guestRows?.querySelectorAll("tr[data-guest-row]") || [])];
    const selectedRow = rows.find((row) =>
      row.classList.contains("guest-row-active") ||
      row.getAttribute("aria-selected") === "true" ||
      [...row.cells].some((cell) => {
        const color = cell.style.getPropertyValue("background-color").replace(/\\s/g, "");
        return color === "rgb(114,156,219)" || color === "#729cdb";
      })
    );
    const guestId = selectedRow?.getAttribute("data-guest-id") ||
      selectedRow?.dataset.guestId ||
      selectedGuestId ||
      guestTransferLink.dataset.selectedGuestId ||
      "";
    if (!guestId) {
      window.alert("Misafir satırı seçimi algılanmadı. Satırın üzerine tekrar dokunun.");
      return;
    }
    const transferUrl = new URL(guestTransferLink.dataset.baseUrl, window.location.origin);
    transferUrl.searchParams.set("guest_id", guestId);
    window.location.assign(transferUrl.href);
  });
}

function clearGuestSelection() {
  if (!guestRows) return;
  guestRows.querySelectorAll('input.guest-transfer-select[type="radio"]').forEach((input) => {
    input.checked = false;
  });
  guestRows.querySelectorAll("[data-guest-row].guest-row-active").forEach((row) => {
    row.classList.remove("guest-row-active");
    row.setAttribute("aria-selected", "false");
    row.querySelectorAll("td").forEach((cell) => {
      cell.style.removeProperty("background-color");
      cell.style.removeProperty("color");
    });
    row.querySelectorAll("a").forEach((link) => link.style.removeProperty("color"));
  });
  selectedGuestId = "";
  if (guestRows) delete guestRows.dataset.selectedGuestId;
  if (guestTransferLink) delete guestTransferLink.dataset.selectedGuestId;
  if (cancelGuestInput) cancelGuestInput.value = "";
  if (guestTransferLink) {
    // Bağlantıyı fiziksel olarak devre dışı bırakma: mobil tarayıcıda
    // pointer-events:none dokunmayı tamamen engelliyor. Tıklama işleyicisi
    // seçili misafir yoksa kullanıcıya uyarı gösterecek.
    guestTransferLink.href = "#";
    guestTransferLink.setAttribute("aria-disabled", "true");
    guestTransferLink.classList.remove("is-disabled");
    guestTransferLink.style.setProperty("pointer-events", "auto", "important");
    guestTransferLink.style.opacity = "1";
    guestTransferLink.tabIndex = 0;
    guestTransferLink.title = "Transfer için önce misafir satırını seçin";
  }
}

function selectGuestRow(row) {
  if (!row || !guestRows) return;
  clearGuestSelection();
  const transferRadio = row.querySelector('input.guest-transfer-select[type="radio"]');
  if (transferRadio) transferRadio.checked = true;
  row.classList.add("guest-row-active");
  row.setAttribute("aria-selected", "true");
  row.querySelectorAll("td").forEach((cell) => {
    cell.style.setProperty("background-color", "#729cdb", "important");
    cell.style.setProperty("color", "#fff", "important");
  });
  row.querySelectorAll("a").forEach((link) => link.style.setProperty("color", "#fff", "important"));
  const guestLink = row.querySelector('a[href*="/guests/"]');
  const guestId = row.getAttribute("data-guest-id") ||
    guestLink?.href.match(/\/(\d+)\/?(?:\?.*)?$/)?.[1] || "";
  selectedGuestId = guestId;
  if (guestDetailLink) {
    if (guestId) {
      guestDetailLink.href = guestDetailLink.dataset.guestBaseUrl.replace("/0/", `/${guestId}/`);
    } else {
      guestDetailLink.href = guestDetailLink.dataset.guestSlotUrl;
    }
  }
  if (guestTransferLink && guestId) {
    const transferUrl = new URL(guestTransferLink.dataset.baseUrl, window.location.origin);
    transferUrl.searchParams.set("guest_id", guestId);
    guestTransferLink.href = transferUrl.href;
    guestTransferLink.dataset.selectedGuestId = guestId;
  }
  if (guestRows) guestRows.dataset.selectedGuestId = guestId;
  if (guestTransferLink) guestTransferLink.dataset.selectedGuestId = guestId;
  if (cancelGuestInput) cancelGuestInput.value = guestId;
  const checkoutForm = document.querySelector("[data-customer-checkout-form]");
  if (checkoutForm) {
    const checkoutId = checkoutForm.querySelector('input[name="guest_id"]');
    const checkoutButton = checkoutForm.querySelector("[data-customer-checkout]");
    const eligibleGuests = [...(guestRows?.querySelectorAll("tr[data-guest-id]") || [])]
      .filter((guestRow) => !guestRow.classList.contains("guest-checked-out"));
    const selectedIsEligible = Boolean(
      guestId &&
      row.isConnected &&
      row.hasAttribute("data-guest-id") &&
      !row.classList.contains("guest-checked-out")
    );
    if (checkoutId) checkoutId.value = selectedIsEligible ? guestId : "";
    if (checkoutButton) {
      // Kişi Check-out, aktif misafir sayısından bağımsız olarak seçili
      // misafire uygulanır. Eksi butonu eski iki-kişi şartına takılmamalı.
      checkoutButton.disabled = !selectedIsEligible;
      checkoutButton.title = selectedIsEligible
        ? "Seçili misafiri Check-Out yap"
        : "Check-Out için aktif bir misafir seçin";
    }
  }
  if (guestTransferLink) {
    const allowed = Boolean(guestId);
    if (allowed) {
      const transferUrl = new URL(guestTransferLink.dataset.baseUrl, window.location.origin);
      transferUrl.searchParams.set("guest_id", guestId);
      guestTransferLink.href = transferUrl.href;
    }
    guestTransferLink.setAttribute("aria-disabled", allowed ? "false" : "true");
    guestTransferLink.classList.remove("is-disabled");
    guestTransferLink.style.setProperty("pointer-events", "auto", "important");
    guestTransferLink.style.opacity = allowed ? "1" : "";
    guestTransferLink.tabIndex = 0;
    guestTransferLink.title = allowed
      ? "Seçilen misafiri aynı rezervasyonun başka odasına aktar"
      : "Kayıtlı misafir seçin";
  }
}

// Mobil dokunmada seçim click olayından önce garanti altına alınır.
// Radio selection also updates the guest checkout control, including keyboard selection.
guestRows?.addEventListener("change", (event) => {
  const input = event.target instanceof Element
    ? event.target.closest('input.guest-transfer-select[type="radio"]')
    : null;
  if (!input || !input.checked) return;
  const row = input.closest("tr[data-guest-row]");
  if (row) selectGuestRow(row);
});

guestRows?.addEventListener("pointerdown", (event) => {
  const target = event.target instanceof Element ? event.target : event.target.parentElement;
  const row = target?.closest("tr[data-guest-row]");
  if (row && guestRows.contains(row)) selectGuestRow(row);
}, true);

guestRows?.addEventListener("click", (event) => {
  const target = event.target instanceof Element ? event.target : event.target.parentElement;
  const row = target?.closest("tr[data-guest-row]");
  if (!row || !guestRows.contains(row)) return;

  // A first click only selects the guest. Cancel native anchor navigation
  // and inline handlers so the row cannot open its detail accidentally.
  event.preventDefault();
  event.stopPropagation();
  selectGuestRow(row);

  // The second click opens the selected guest in the existing in-app detail
  // dialog, never in a new tab or through a first-click navigation.
  if (event.detail >= 2) {
    const link = target.closest("a[href]") || row.querySelector("a[href]");
    if (link) openCustomerDetail(link.href);
  }
}, true);

// Seçim, kullanıcı başka bir misafir satırına dokunana kadar korunur.
// Menü açma ve kapatma seçim durumunu artık sıfırlamaz.

const customerDialog = document.querySelector("[data-customer-detail-dialog]");
const customerFrame = customerDialog?.querySelector("[data-customer-detail-frame]");
function enableCustomerPopupDragging() {
  try {
    const titlebar = customerFrame?.contentDocument?.querySelector(".window-title");
    if (!titlebar || titlebar.dataset.dragReady) return;
    titlebar.dataset.dragReady = "1";
    titlebar.style.cursor = "move";
    titlebar.style.touchAction = "none";
    const frameDocument = titlebar.ownerDocument;
    titlebar.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || event.target.closest("button")) return;
      event.preventDefault();
      const rect = customerDialog.getBoundingClientRect();
      const startX = event.clientX;
      const startY = event.clientY;
      const startLeft = rect.left;
      const startTop = rect.top;
      customerDialog.style.position = "fixed";
      customerDialog.style.margin = "0";
      customerDialog.style.transform = "none";
      customerDialog.style.right = "auto";
      customerDialog.style.bottom = "auto";
      customerDialog.style.left = startLeft + "px";
      customerDialog.style.top = startTop + "px";
      try { titlebar.setPointerCapture(event.pointerId); } catch (_) {}
      const move = (moveEvent) => {
        if (moveEvent.pointerId !== event.pointerId) return;
        const left = Math.max(0, Math.min(startLeft + moveEvent.clientX - startX, window.innerWidth - rect.width));
        const top = Math.max(0, Math.min(startTop + moveEvent.clientY - startY, window.innerHeight - rect.height));
        customerDialog.style.left = left + "px";
        customerDialog.style.top = top + "px";
      };
      const stop = (stopEvent) => {
        if (stopEvent.pointerId !== event.pointerId) return;
        frameDocument.removeEventListener("pointermove", move, true);
        frameDocument.removeEventListener("pointerup", stop, true);
        frameDocument.removeEventListener("pointercancel", stop, true);
      };
      frameDocument.addEventListener("pointermove", move, true);
      frameDocument.addEventListener("pointerup", stop, true);
      frameDocument.addEventListener("pointercancel", stop, true);
    });
  } catch (error) {
    console.warn("Müşteri penceresi taşınabilir yapılamadı:", error);
  }
}
customerFrame?.addEventListener("load", enableCustomerPopupDragging);

// Folyo ekranındaki Kişi Detay ve Kişi Ekle bağlantılarının tamamı
// aynı modal akışını kullanır; hiçbirisi popup=1 sayfasına doğrudan gezinmez.
document.querySelectorAll("[data-guest-detail]").forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    if (!link.href || link.getAttribute("aria-disabled") === "true") return;
    openCustomerDetail(link.href);
  });
});

function openCustomerDetail(url) {
  if (!customerDialog || !customerFrame || !url) return;
  const popupUrl = new URL(url, window.location.href);
  popupUrl.searchParams.set("popup", "1");
  customerFrame.src = popupUrl.href;
  if (!customerDialog.open) customerDialog.showModal();
}
customerDialog?.addEventListener("click", event => {
  if (event.target === customerDialog) customerDialog.close();
});
window.addEventListener("message", event => {
  if (event.origin !== window.location.origin) return;
  if (event.data === "otelsys-customer-close") customerDialog?.close();
  if (event.data === "otelsys-customer-saved") { customerDialog?.close(); window.location.reload(); }
});

if (priceDialog && priceForm && rateTypeSelect && fixedRateField) {
  if (priceDialog.open) {
    priceDialog.close();
    priceDialog.showModal();
  }
  window.makeDialogDraggable?.(
    priceDialog, priceDialog.querySelector("[data-folio-price-drag-handle]"),
  );
  const updateFixedRateVisibility = () => {
    fixedRateField.hidden = rateTypeSelect.value !== "fixed";
  };
  document.querySelector("[data-folio-price-open]")?.addEventListener("click", () => {
    priceDialog.showModal();
    priceForm.querySelector('[name="price"]').focus();
    priceForm.querySelector('[name="price"]').select();
  });
  priceDialog.querySelector("[data-folio-price-close]").addEventListener("click", () => {
    priceDialog.close();
  });
  rateTypeSelect.addEventListener("change", updateFixedRateVisibility);
  updateFixedRateVisibility();
}

try {
  const saved = JSON.parse(sessionStorage.getItem(storageKey) || "[]");
  if (!Array.isArray(saved) || !saved.every((value) => typeof value === "string")) {
    throw new Error("Geçersiz hareket seçimi");
  }
  selectedMovements = new Set(saved);
} catch (error) {
  storageAvailable = false;
  selectionError.hidden = false;
  console.error("Hareket seçimleri yüklenemedi:", error);
}

movementRows.querySelectorAll(".movement-select").forEach((input) => {
  input.checked = selectedMovements.has(input.value);
});

function activateRow(row) {
  if (!row || !row.querySelector(".movement-select")) return;
  const previous = movementRows.querySelector(".movement-row-active");
  if (previous && previous !== row) {
    previous.classList.remove("movement-row-active");
    previous.querySelectorAll("td").forEach((cell) => {
      cell.style.removeProperty("background-color");
      cell.style.removeProperty("color");
    });
  }
  row.classList.add("movement-row-active");
  row.querySelectorAll("td").forEach((cell) => {
    cell.style.setProperty("background-color", "#729cdb", "important");
    cell.style.setProperty("color", "#fff", "important");
  });
}

movementRows.addEventListener("click", (event) => {
  const row = event.target.closest("tr");
  if (row && movementRows.contains(row)) activateRow(row);
});

movementRows.addEventListener("keydown", (event) => {
  if (event.target.matches("tr") && (event.key === "Enter" || event.key === " ")) {
    event.preventDefault();
    activateRow(event.target);
  }
});

movementRows.addEventListener("change", (event) => {
  const input = event.target;
  if (!input.matches(".movement-select")) return;
  if (input.checked) selectedMovements.add(input.value);
  else selectedMovements.delete(input.value);
  if (storageAvailable) {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify([...selectedMovements]));
    } catch (error) {
      storageAvailable = false;
      selectionError.hidden = false;
      console.error("Hareket seçimleri saklanamadı:", error);
    }
  }
});

ledgerBody.addEventListener("contextmenu", (event) => {
  const row = event.target.closest("tr");
  const rowInput = row?.querySelector(".movement-select");
  if (!rowInput) return;
  event.preventDefault();
  activateRow(row);
  // Preserve a multi-selection when right-clicking an already checked row.
  // Right-clicking an unchecked row selects only that row.
  if (!rowInput.checked) {
    movementRows.querySelectorAll(".movement-select").forEach((input) => { input.checked = false; });
    rowInput.checked = true;
    selectedMovements = new Set([rowInput.value]);
  } else {
    selectedMovements = new Set([...movementRows.querySelectorAll(".movement-select:checked")].map((input) => input.value));
  }
  if (storageAvailable) {
    try { sessionStorage.setItem(storageKey, JSON.stringify([...selectedMovements])); }
    catch (error) { storageAvailable = false; selectionError.hidden = false; }
  }
  const selectedValues = [...selectedMovements];
  cancelMenuButton.disabled = selectedValues.length !== 1 || !/^(payment|manual)-\d+$/.test(selectedValues[0] || "");
  if (postingViewButton) postingViewButton.disabled = selectedValues.length !== 1 || !/^posting-\d+$/.test(selectedValues[0] || "");
  if (printMovementsButton) printMovementsButton.disabled = selectedValues.length === 0;
  const transferButton = movementMenu.querySelector("[data-movement-transfer]");
  if (transferButton) transferButton.disabled = selectedValues.length === 0;
  const previousFocus = document.activeElement;
  movementMenu.hidden = false;
  const rect = movementMenu.getBoundingClientRect();
  const anchor = event.clientX || event.clientY
    ? { x: event.clientX, y: event.clientY }
    : { x: previousFocus.getBoundingClientRect().left, y: previousFocus.getBoundingClientRect().bottom };
  movementMenu.style.left = `${Math.max(0, Math.min(anchor.x, window.innerWidth - rect.width))}px`;
  movementMenu.style.top = `${Math.max(0, Math.min(anchor.y, window.innerHeight - rect.height))}px`;
  movementMenu.focus({ preventScroll: true });
});

document.addEventListener("pointerdown", (event) => {
  if (!movementMenu.contains(event.target)) movementMenu.hidden = true;
  if (!event.target.closest(".folio-toolbar .folio-menu")) closeOtherFolioMenus(null);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !movementMenu.hidden) {
    movementMenu.hidden = true;
    movementRows.querySelector(".movement-cell-active")?.focus?.({ preventScroll: true });
  }
});
window.addEventListener("resize", () => { movementMenu.hidden = true; });
window.addEventListener("scroll", () => { movementMenu.hidden = true; }, true);


guestTransferLink?.addEventListener("click", event => {
  if (guestTransferLink.getAttribute("aria-disabled") === "true") event.preventDefault();
});


// Close the parent room-dashboard popup from the folio's own Kapat action.
document.addEventListener("click", (event) => {
  const closeLink = event.target.closest("[data-folio-close]");
  if (!closeLink || window.parent === window) return;
  event.preventDefault();
  window.parent.postMessage("folio-close", window.location.origin);
});


// Folio popup window controls mirror the reservation window controls.
const folioScreen = document.querySelector("[data-folio-screen]");
document.querySelector("[data-folio-minimize]")?.addEventListener("click", () => {
  folioScreen?.classList.toggle("is-folio-minimized");
});
document.querySelector("[data-folio-maximize]")?.addEventListener("click", () => {
  folioScreen?.classList.toggle("is-folio-maximized");
});

// The folio popup header stays visible while the remaining folio content scrolls.
document.querySelector("[data-folio-popup-close]")?.addEventListener("click", () => {
  if (window.parent !== window) {
    window.parent.postMessage("folio-close", window.location.origin);
  } else {
    const fallback = document.querySelector("[data-folio-popup-close]")?.dataset.folioCloseHref || "/";
    window.close();
    window.setTimeout(() => { if (!window.closed) window.location.assign(fallback); }, 120);
  }
});

const folioNote = document.querySelector("[data-folio-reservation-description]");
const folioSaveButton = document.querySelector("#folio-save-form button[type=submit]");
if (folioNote && folioSaveButton) {
  folioNote.addEventListener("input", () => { folioSaveButton.textContent = "Kaydet *"; });
}

const folioSaveForm = document.querySelector("#folio-save-form");
if (folioSaveForm) {
  // Submit inside the dashboard iframe without navigating the iframe to the
  // POST response. Fetch follows Django's redirect, then reloads the final
  // folio GET URL in the same modal frame.
  folioSaveForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submitButton = folioSaveForm.querySelector('button[type="submit"]');
    if (submitButton?.disabled) return;
    if (submitButton) {
      submitButton.disabled = true;
      submitButton.textContent = "Kaydediliyor...";
    }
    try {
      const response = await fetch(folioSaveForm.action, {
        method: "POST",
        body: new FormData(folioSaveForm),
        credentials: "same-origin",
        redirect: "follow",
        headers: { "X-Requested-With": "XMLHttpRequest" },
      });
      if (!response.ok) {
        throw new Error(`Kaydetme başarısız (HTTP ${response.status}).`);
      }
      const result = await response.json();
      if (!result.ok) {
        throw new Error(result.message || "Folyo değişiklikleri kaydedilemedi.");
      }
      const finalUrl = new URL(response.url || window.location.href, window.location.origin);
      if (finalUrl.origin !== window.location.origin) {
        throw new Error("Güvenli olmayan yanıt adresi.");
      }
      // Let the room dashboard close the folio dialog and refresh its room
      // cards only after it has received this confirmed successful save.
      if (window.parent !== window) {
        window.parent.postMessage("folio-saved", window.location.origin);
        return;
      }
      const roomsUrl = document.querySelector("[data-folio-screen]")?.dataset.folioRoomsUrl || "/rooms/";
      window.location.replace(roomsUrl);
    } catch (error) {
      console.error("Folyo kaydetme hatası:", error);
      window.alert(error.message || "Folyo kaydedilemedi. Lütfen tekrar deneyin.");
      if (submitButton) {
        submitButton.disabled = false;
        submitButton.textContent = "Kaydet";
      }
    }
  });
  const saveButton = folioSaveForm.querySelector('button[type="submit"]');
  const folioNote = document.querySelector("[data-folio-reservation-description]");
  const initial = new FormData(folioSaveForm);
  const isDirty = () => [...new FormData(folioSaveForm).entries()].some(
    ([key, value]) => initial.get(key) !== value
  );
  const markDirty = () => {
    if (saveButton) saveButton.textContent = isDirty() ? "Kaydet *" : "Kaydet";
  };
  folioSaveForm.addEventListener("input", markDirty);
  folioSaveForm.addEventListener("change", markDirty);
  folioNote?.addEventListener("input", markDirty);
}

