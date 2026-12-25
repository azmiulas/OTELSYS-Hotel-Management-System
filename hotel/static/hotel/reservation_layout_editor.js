(() => {
  "use strict";

  const form = document.querySelector("[data-reservation-form][data-layout-api]");
  if (!form) return;

  const api = form.dataset.layoutApi;
  const controls = form.querySelector("[data-layout-editor-controls]");
  const editButton = controls?.querySelector("[data-layout-edit]");
  const saveButton = controls?.querySelector("[data-layout-save]");
  const cancelButton = controls?.querySelector("[data-layout-cancel]");
  const resetButton = controls?.querySelector("[data-layout-reset]");
  const status = controls?.querySelector("[data-layout-status]");
  if (!controls || !editButton || !saveButton || !cancelButton || !resetButton) return;

  let savedLayout = {};
  let editing = false;
  let dragged = null;
  let resizeState = null;
  let columnHandle = null;
  let activeItem = null;
  const UNIT = 5;

  const csrfToken = () => {
    const match = document.cookie.match(/(?:^|; )csrftoken=([^;]*)/);
    return match ? decodeURIComponent(match[1]) : "";
  };

  const setStatus = (message) => {
    if (status) status.textContent = message;
  };

  const safeKey = (value) => String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9:_-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);

  function prepareKeys() {
    form.querySelectorAll(".reservation-column .entry-row, .reservation-column .entry-date-range, .reservation-column .entry-description, .reservation-options .entry-row").forEach((item) => {
      let key = "";
      if (item.classList.contains("entry-date-range")) {
        key = "group:stay-dates";
      } else {
        const control = item.querySelector("input[name]:not([type=hidden]), select[name], textarea[name]");
        if (control?.name) key = "field:" + control.name;
        else key = "row:" + safeKey(item.textContent.trim().slice(0, 35));
      }
      item.dataset.layoutKey = safeKey(key);
      item.draggable = false;
    });

    form.querySelectorAll(".reservation-column label[for], .reservation-column input:not([type=hidden]), .reservation-column select, .reservation-column textarea, .reservation-toolbar button, .reservation-report-actions button, .reservation-shortcuts button, .reservation-tabs > button, .reservation-room-entry input:not([type=hidden]), .reservation-room-entry select, .reservation-room-entry button").forEach((item) => {
      if (item.dataset.layoutKey) return;
      const identity = item.name || item.id || item.getAttribute("for") || item.dataset.reservationTab || item.textContent.trim();
      if (!identity) return;
      const prefix = item.tagName.toLowerCase() === "label" ? "label:" : item.tagName.toLowerCase() === "button" ? "button:" : "control:";
      item.dataset.layoutKey = safeKey(prefix + identity);
      item.draggable = false;
    });

    form.querySelectorAll(".reservation-tabs > button[data-reservation-tab]").forEach((item) => {
      item.dataset.layoutKey = safeKey("tab:" + item.dataset.reservationTab);
      item.draggable = false;
    });
  }

  function layoutItems() {
    return [...form.querySelectorAll("[data-layout-key]")];
  }

  function applyLayout(layout) {
    const order = layout?.order && typeof layout.order === "object" ? layout.order : {};
    const groups = new Map();
    layoutItems().forEach((item) => {
      if (!groups.has(item.parentElement)) groups.set(item.parentElement, []);
      groups.get(item.parentElement).push(item);
    });
    groups.forEach((items, parent) => {
      const sorted = items.slice().sort((a, b) => {
        const av = Number.isInteger(order[a.dataset.layoutKey]) ? order[a.dataset.layoutKey] : items.indexOf(a);
        const bv = Number.isInteger(order[b.dataset.layoutKey]) ? order[b.dataset.layoutKey] : items.indexOf(b);
        return av - bv;
      });
      sorted.forEach((item) => parent.appendChild(item));
    });

    const split = Number(layout?.columns?.workspace);
    if (Number.isFinite(split) && split >= 20 && split <= 80) {
      form.classList.add("layout-width-custom");
      form.style.setProperty("--layout-left", split + "%");
      form.style.setProperty("--layout-right", (100 - split) + "%");
      form.style.setProperty("--layout-split", split + "%");
    } else {
      form.classList.remove("layout-width-custom");
      form.style.removeProperty("--layout-left");
      form.style.removeProperty("--layout-right");
      form.style.removeProperty("--layout-split");
    }

    const widths = layout?.table_widths && typeof layout.table_widths === "object" ? layout.table_widths : {};
    form.querySelectorAll("table.room-assignment-table, table.classic-grid").forEach((table, tableIndex) => {
      table.querySelectorAll("thead th").forEach((th, columnIndex) => {
        const width = widths["table-" + tableIndex + "-col-" + columnIndex];
        if (Number.isInteger(width) && width >= 36 && width <= 1200) th.style.width = width + "px";
        else th.style.removeProperty("width");
      });
    });
  }

  function currentLayout() {
    const order = {};
    const groups = new Map();
    layoutItems().forEach((item) => {
      if (!groups.has(item.parentElement)) groups.set(item.parentElement, []);
      groups.get(item.parentElement).push(item);
    });
    groups.forEach((items) => items.forEach((item, index) => {
      order[item.dataset.layoutKey] = index;
    }));

    const split = parseFloat(getComputedStyle(form).getPropertyValue("--layout-left")) ||
      parseFloat(getComputedStyle(form.querySelector(".reservation-columns") || form).getPropertyValue("--layout-left"));
    const columns = {};
    if (Number.isFinite(split)) columns.workspace = Math.max(20, Math.min(80, split));

    const table_widths = {};
    form.querySelectorAll("table.room-assignment-table, table.classic-grid").forEach((table, tableIndex) => {
      table.querySelectorAll("thead th").forEach((th, columnIndex) => {
        const width = Math.round(th.getBoundingClientRect().width);
        if (width >= 36 && width <= 1200) table_widths["table-" + tableIndex + "-col-" + columnIndex] = width;
      });
    });
    const items = {};
    layoutItems().forEach((item) => {
      const tx = item.style.translate.split(/\\s+/);
      const x = Math.max(1, Math.min(48, Math.round((parseFloat(tx[0]) || 0) / UNIT) + 1));
      const y = Math.max(1, Math.min(200, Math.round((parseFloat(tx[1]) || 0) / UNIT) + 1));
      const rect = item.getBoundingClientRect();
      const w = Math.max(1, Math.min(48, Math.round(rect.width / UNIT)));
      const h = Math.max(1, Math.min(100, Math.round(rect.height / UNIT)));
      if (item.style.translate || item.style.width || item.style.height) items[item.dataset.layoutKey] = {x, y, w: Math.min(w, 49 - x), h};
    });
    return {order, columns, table_widths, items};
  }

  function addColumnHandle() {
    const workspace = form.querySelector(".reservation-columns");
    if (!workspace || workspace.querySelector(".layout-column-resizer")) return;
    columnHandle = document.createElement("div");
    columnHandle.className = "layout-column-resizer";
    columnHandle.setAttribute("role", "separator");
    columnHandle.setAttribute("aria-label", "Rezervasyon panellerinin genişliğini ayarla");
    columnHandle.tabIndex = 0;
    workspace.appendChild(columnHandle);
  }

  function addTableHandles() {
    form.querySelectorAll("table.room-assignment-table, table.classic-grid").forEach((table) => {
      table.querySelectorAll("thead th").forEach((th) => {
        if (th.querySelector(".layout-th-resizer")) return;
        const handle = document.createElement("span");
        handle.className = "layout-th-resizer";
        handle.setAttribute("aria-hidden", "true");
        th.appendChild(handle);
      });
    });
  }

  function addItemHandles() {
    layoutItems().forEach((item) => {
      if (item.querySelector(":scope > .layout-item-handles")) return;
      const overlay = document.createElement("div");
      overlay.className = "layout-item-handles";
      overlay.dataset.layoutOwner = item.dataset.layoutKey;
      const rect = item.getBoundingClientRect();
      overlay.style.left = rect.left + "px";
      overlay.style.top = rect.top + "px";
      overlay.style.width = rect.width + "px";
      overlay.style.height = rect.height + "px";
      ["n","ne","e","se","s","sw","w","nw"].forEach((direction) => {
        const handle = document.createElement("i");
        handle.className = "layout-resize-" + direction;
        handle.dataset.resize = direction;
        overlay.appendChild(handle);
      });
      document.body.appendChild(overlay);
    });
  }

  function removeHandles() {
    form.querySelectorAll(".layout-column-resizer, .layout-th-resizer").forEach((node) => node.remove());
    document.querySelectorAll(".layout-item-handles").forEach((node) => node.remove());
    columnHandle = null;
  }

  function setEditing(value) {
    editing = value;
    form.classList.toggle("layout-editing", value);
    editButton.hidden = value;
    saveButton.hidden = !value;
    cancelButton.hidden = !value;
    resetButton.hidden = !value;
    layoutItems().forEach((item) => { item.draggable = false; });
    if (value) addItemHandles();
    if (value) {
      addColumnHandle();
      addTableHandles();
      setStatus("Alanları sürükleyin; kenarları tutup genişlikleri ayarlayın.");
    } else {
      removeHandles();
      form.querySelectorAll(".layout-dragging, .layout-drop-target").forEach((node) => {
        node.classList.remove("layout-dragging", "layout-drop-target");
      });
      setStatus("");
    }
  }

  async function saveLayout(layout) {
    const response = await fetch(api, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken(),
      },
      body: JSON.stringify({layout}),
    });
    if (!response.ok) throw new Error("Layout save failed: " + response.status);
    return response.json();
  }

  form.addEventListener("dragstart", (event) => {
    if (!editing) return;
    const item = event.target.closest("[data-layout-key]");
    if (!item || !form.contains(item)) return;
    dragged = item;
    item.classList.add("layout-dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", item.dataset.layoutKey);
  });

  form.addEventListener("dragover", (event) => {
    if (!editing || !dragged) return;
    const target = event.target.closest("[data-layout-key]");
    if (!target || target === dragged || target.parentElement !== dragged.parentElement) return;
    event.preventDefault();
    target.classList.add("layout-drop-target");
  });

  form.addEventListener("dragleave", (event) => {
    const target = event.target.closest("[data-layout-key]");
    target?.classList.remove("layout-drop-target");
  });

  form.addEventListener("drop", (event) => {
    if (!editing || !dragged) return;
    const target = event.target.closest("[data-layout-key]");
    if (!target || target === dragged || target.parentElement !== dragged.parentElement) return;
    event.preventDefault();
    const bounds = target.getBoundingClientRect();
    const after = event.clientY > bounds.top + bounds.height / 2;
    target.parentElement.insertBefore(dragged, after ? target.nextSibling : target);
    target.classList.remove("layout-drop-target");
  });

  form.addEventListener("dragend", () => {
    dragged?.classList.remove("layout-dragging");
    dragged = null;
    form.querySelectorAll(".layout-drop-target").forEach((node) => node.classList.remove("layout-drop-target"));
  });

  form.addEventListener("pointerdown", (event) => {
    if (!editing) return;
    const itemHandle = event.target.closest("[data-resize]");
    if (itemHandle) {
      const item = form.querySelector(`[data-layout-key="${CSS.escape(itemHandle.parentElement.dataset.layoutOwner)}"]`);
      const rect = item.getBoundingClientRect();
      activeItem = item;
      resizeState = {kind: "item", direction: itemHandle.dataset.resize, pointerId: event.pointerId, startX: event.clientX, startY: event.clientY, left: rect.left, top: rect.top, width: rect.width, height: rect.height, translate: item.style.translate};
      itemHandle.setPointerCapture(event.pointerId); event.preventDefault(); event.stopPropagation(); return;
    }
    const moveItem = event.target.closest("[data-layout-key]");
    if (moveItem && !event.target.closest("button, input, select, textarea, a, label, .layout-item-handles")) {
      const rect = moveItem.getBoundingClientRect(); activeItem = moveItem;
      resizeState = {kind: "move-item", pointerId: event.pointerId, startX: event.clientX, startY: event.clientY, baseX: parseFloat(moveItem.style.translate.split(/\\s+/)[0]) || 0, baseY: parseFloat(moveItem.style.translate.split(/\\s+/)[1]) || 0};
      moveItem.setPointerCapture?.(event.pointerId); event.preventDefault(); return;
    }
    const column = event.target.closest(".layout-column-resizer");
    if (column) {
      const workspace = form.querySelector(".reservation-columns");
      const bounds = workspace.getBoundingClientRect();
      resizeState = {kind: "workspace", bounds, pointerId: event.pointerId};
      column.setPointerCapture(event.pointerId);
      event.preventDefault();
      return;
    }
    const tableHandle = event.target.closest(".layout-th-resizer");
    if (tableHandle) {
      const th = tableHandle.closest("th");
      resizeState = {kind: "table", th, startX: event.clientX, startWidth: th.getBoundingClientRect().width, pointerId: event.pointerId};
      tableHandle.setPointerCapture(event.pointerId);
      event.preventDefault();
    }
  });

  form.addEventListener("pointermove", (event) => {
    if (!resizeState || event.pointerId !== resizeState.pointerId) return;
    if (resizeState.kind === "item") {
      const s = resizeState, dx = event.clientX - s.startX, dy = event.clientY - s.startY, d = s.direction;
      let w = s.width, h = s.height, x = s.left, y = s.top;
      if (d.includes("e")) w = Math.max(24, s.width + dx); if (d.includes("s")) h = Math.max(18, s.height + dy);
      if (d.includes("w")) { w = Math.max(24, s.width - dx); x = s.left + s.width - w; }
      if (d.includes("n")) { h = Math.max(18, s.height - dy); y = s.top + s.height - h; }
      const parent = activeItem.parentElement.getBoundingClientRect();
      activeItem.style.translate = `${Math.round((x - parent.left) / UNIT) * UNIT}px ${Math.round((y - parent.top) / UNIT) * UNIT}px`;
      activeItem.style.width = Math.round(w / UNIT) * UNIT + "px"; activeItem.style.height = Math.round(h / UNIT) * UNIT + "px";
    } else if (resizeState.kind === "move-item") {
      activeItem.style.translate = `${Math.round((resizeState.baseX + event.clientX - resizeState.startX) / UNIT) * UNIT}px ${Math.round((resizeState.baseY + event.clientY - resizeState.startY) / UNIT) * UNIT}px`;
    } else if (resizeState.kind === "workspace") {
      const percent = Math.max(20, Math.min(80, ((event.clientX - resizeState.bounds.left) / resizeState.bounds.width) * 100));
      form.classList.add("layout-width-custom");
      form.style.setProperty("--layout-left", percent + "%");
      form.style.setProperty("--layout-right", (100 - percent) + "%");
      form.style.setProperty("--layout-split", percent + "%");
    } else {
      const width = Math.max(36, Math.min(1200, resizeState.startWidth + event.clientX - resizeState.startX));
      resizeState.th.style.width = Math.round(width) + "px";
    }
  });

  form.addEventListener("pointerup", (event) => {
    if (resizeState && event.pointerId === resizeState.pointerId) { resizeState = null; activeItem = null; }
  });
  form.addEventListener("pointercancel", () => { resizeState = null; activeItem = null; });
  form.addEventListener("click", (event) => { if (editing && event.target.closest("[data-layout-key]") && !event.target.closest("[data-layout-editor-controls]")) { event.preventDefault(); event.stopPropagation(); } }, true);
  form.addEventListener("submit", (event) => { if (editing) event.preventDefault(); }, true);

  editButton.addEventListener("click", () => setEditing(true));
  cancelButton.addEventListener("click", () => {
    applyLayout(savedLayout);
    setEditing(false);
  });
  saveButton.addEventListener("click", async () => {
    saveButton.disabled = true;
    try {
      const layout = currentLayout();
      await saveLayout(layout);
      savedLayout = layout;
      setEditing(false);
      setStatus("Düzen hesabınıza kaydedildi.");
    } catch (error) {
      setStatus("Kaydedilemedi. Bağlantıyı kontrol edip tekrar deneyin.");
    } finally {
      saveButton.disabled = false;
    }
  });
  resetButton.addEventListener("click", async () => {
    if (!window.confirm("Rezervasyon ekranını varsayılan düzene döndürmek istiyor musunuz?")) return;
    resetButton.disabled = true;
    try {
      await saveLayout({});
      savedLayout = {};
      applyLayout({});
      setEditing(false);
      setStatus("Varsayılan düzen kaydedildi.");
    } catch (error) {
      setStatus("Varsayılan düzen kaydedilemedi.");
    } finally {
      resetButton.disabled = false;
    }
  });

  prepareKeys();
  fetch(api, {credentials: "same-origin", headers: {"Accept": "application/json"}})
    .then((response) => {
      if (!response.ok) throw new Error("Layout load failed");
      return response.json();
    })
    .then((data) => {
      savedLayout = data.layout && typeof data.layout === "object" ? data.layout : {};
      applyLayout(savedLayout);
    })
    .catch(() => setStatus("Kayıtlı düzen yüklenemedi; varsayılan düzen gösteriliyor."));
})();
