(() => {
  const rows = [...document.querySelectorAll("[data-guest-row]")];
  const selectAll = document.querySelector("[data-select-all]");
  const searchInput = document.querySelector("[data-guest-live-search]");
  const emptySearchRow = document.querySelector("[data-search-empty]");
  const guestCount = document.querySelector("[data-visible-guest-count]");
  const roomCount = document.querySelector("[data-visible-room-count]");
  const personCount = document.querySelector("[data-visible-person-count]");

  const normalizeSearch = value => String(value || "").toLocaleLowerCase("tr-TR").normalize("NFC");
  const applyGuestSearch = () => {
    const query = normalizeSearch(searchInput?.value).trim();
    const visibleRows = [];
    rows.forEach(row => {
      const searchable = normalizeSearch((row.dataset.search || "") + " " + row.textContent);
      const visible = !query || searchable.includes(query);
      row.hidden = !visible;
      if (visible) visibleRows.push(row);
    });
    if (emptySearchRow) emptySearchRow.hidden = visibleRows.length > 0 || rows.length === 0;
    const visibleRooms = new Set(visibleRows.map(row => row.dataset.roomNumber).filter(Boolean));
    if (guestCount) guestCount.textContent = String(visibleRows.length);
    if (personCount) personCount.textContent = String(visibleRows.length);
    if (roomCount) roomCount.textContent = String(visibleRooms.size);
    if (selectAll) {
      const boxes = visibleRows.map(row => row.querySelector("[data-guest-select]")).filter(Boolean);
      selectAll.checked = boxes.length > 0 && boxes.every(box => box.checked);
      selectAll.indeterminate = boxes.some(box => box.checked) && !selectAll.checked;
    }
  };
  searchInput?.addEventListener("input", applyGuestSearch);
  searchInput?.form?.addEventListener("submit", event => event.preventDefault());
  applyGuestSearch();

  const selectRow = (row, focus = false) => {
    rows.forEach(item => item.classList.toggle("is-selected", item === row));
    if (focus) {
      row.focus({ preventScroll: true });
      row.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  };

  const openGuest = row => {
    if (row.dataset.detailUrl) window.open(row.dataset.detailUrl, "_blank", "noopener");
  };

  const updateSelectAll = () => {
    if (!selectAll) return;
    const boxes = rows.filter(row => !row.hidden).map(row => row.querySelector("[data-guest-select]")).filter(Boolean);
    selectAll.checked = boxes.length > 0 && boxes.every(box => box.checked);
    selectAll.indeterminate = boxes.some(box => box.checked) && !selectAll.checked;
  };

  rows.forEach((row, index) => {
    row.addEventListener("click", event => {
      if (event.target.closest("a, input, button, select, textarea")) return;
      selectRow(row, true);
      openGuest(row);
    });
    row.addEventListener("focus", () => selectRow(row));
    row.addEventListener("dblclick", event => {
      if (event.target.closest("a, input, button, select, textarea")) return;
      openGuest(row);
    });
    row.addEventListener("keydown", event => {
      if (event.altKey || event.ctrlKey || event.metaKey ||
          event.target.closest("a, input, button, select, textarea")) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const direction = event.key === "ArrowDown" ? 1 : -1;
        const visibleRows = rows.filter(item => !item.hidden);
        const currentIndex = visibleRows.indexOf(row);
        const next = visibleRows[Math.max(0, Math.min(visibleRows.length - 1, currentIndex + direction))];
        if (next && next !== row) selectRow(next, true);
      } else if (event.key === "Home" || event.key === "End") {
        event.preventDefault();
        const visibleRows = rows.filter(item => !item.hidden);
        const next = event.key === "Home" ? visibleRows[0] : visibleRows[visibleRows.length - 1];
        if (next) selectRow(next, true);
      } else if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openGuest(row);
      }
    });
    row.querySelector("[data-guest-select]")?.addEventListener("change", updateSelectAll);
  });

  selectAll?.addEventListener("change", () => {
    rows.filter(row => !row.hidden).forEach(row => {
      const box = row.querySelector("[data-guest-select]");
      if (box) box.checked = selectAll.checked;
    });
    updateSelectAll();
  });

  const firstVisibleRow = rows.find(row => !row.hidden);
  if (firstVisibleRow) selectRow(firstVisibleRow);

  // Excel-like column controls: resize, reorder, sort, and remember per-browser layout.
  const table = document.querySelector(".guests-table");
  const headerRow = table?.tHead?.rows?.[0];
  if (table && headerRow) {
    const storageKey = "otelsys:guest-table-layout:" + location.pathname;
    const headers = () => [...headerRow.cells];
    const rows = () => [...(table.tBodies[0]?.rows || [])].filter(row => row.matches("[data-guest-row]"));
    const keyOf = th => th.dataset.columnKey || th.textContent.trim().replace(/[↑↓↕]/g, "").trim();
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(storageKey) || "{}"); } catch (_) {}
    const hiddenColumns = new Set(Array.isArray(saved.hidden) ? saved.hidden : []);

    const saveLayout = () => {
      const widths = {};
      headers().forEach(th => {
        const width = Math.round(th.getBoundingClientRect().width);
        if (width > 0) widths[keyOf(th)] = width;
      });
      try { localStorage.setItem(storageKey, JSON.stringify({ order: headers().map(keyOf), widths, hidden: [...hiddenColumns] })); } catch (_) {}
    };

    const moveColumn = (from, to) => {
      if (from < 1 || to < 1 || from === to) return;
      [...table.tHead.rows, ...table.tBodies[0].rows].forEach(row => {
        const cells = [...row.cells];
        if (from >= cells.length || to >= cells.length) return;
        const moved = cells.splice(from, 1)[0];
        cells.splice(to, 0, moved);
        cells.forEach(cell => row.appendChild(cell));
      });
    };

    if (Array.isArray(saved.order)) {
      saved.order.forEach((key, targetIndex) => {
        const from = headers().findIndex(th => keyOf(th) === key);
        if (from > 0 && targetIndex > 0 && from !== targetIndex) moveColumn(from, targetIndex);
      });
    }
    if (saved.widths && typeof saved.widths === "object") {
      headers().forEach((th, index) => {
        const width = Number(saved.widths[keyOf(th)]);
        if (!Number.isFinite(width) || width < 48) return;
        [th, ...[...table.tBodies[0].rows].map(row => row.cells[index]).filter(Boolean)]
          .forEach(cell => { cell.style.width = width + "px"; cell.style.minWidth = width + "px"; });
      });
    }

    const resizeColumn = (th, width) => {
      const index = headers().indexOf(th);
      const safeWidth = Math.max(48, Math.min(600, Math.round(width)));
      [th, ...[...table.tBodies[0].rows].map(row => row.cells[index]).filter(Boolean)]
        .forEach(cell => { cell.style.width = safeWidth + "px"; cell.style.minWidth = safeWidth + "px"; });
    };

    const filterRow = table.querySelector("[data-guest-filter-row]");
    const filterInputs = [...(filterRow?.querySelectorAll("[data-column-filter]") || [])];
    const applyColumnFilters = () => {
      const active = [...(filterRow?.cells || [])].map((cell, index) => ({
        index, value: cell.querySelector("[data-column-filter]")?.value.trim().toLocaleLowerCase("tr") || ""
      })).filter(item => item.value);
      rows().forEach(row => {
        const visible = active.every(({index, value}) => {
          const cell = row.cells[index];
          const content = (cell?.innerText || cell?.textContent || "").trim().toLocaleLowerCase("tr");
          return content.includes(value);
        });
        row.hidden = !visible;
      });
    };
    filterInputs.forEach(input => input.addEventListener("input", applyColumnFilters));
    const applyHiddenColumns = () => {
      headers().forEach((header, index) => {
        const key = keyOf(header);
        if (header.classList.contains("select-col")) return;
        const hidden = hiddenColumns.has(key);
        [...table.rows].forEach(row => {
          if (row.cells[index]) row.cells[index].hidden = hidden;
        });
      });
    };
    applyHiddenColumns();

    // The funnel opens the same visible-columns chooser used by Oda Bakım.
    const funnel = filterRow?.querySelector("[data-guest-filter-clear]");
    if (funnel) {
      funnel.setAttribute("aria-label", "Görünen sütunları düzenle");
      funnel.setAttribute("title", "Görünen sütunlar");
      const panel = document.createElement("section");
      panel.className = "guest-column-picker-panel";
      panel.hidden = true;
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-label", "Görünen sütunlar");
      const panelHeader = document.createElement("div");
      panelHeader.className = "guest-column-picker-header";
      const panelTitle = document.createElement("strong");
      panelTitle.textContent = "Görünen sütunlar";
      const close = document.createElement("button");
      close.type = "button";
      close.className = "guest-column-picker-close";
      close.textContent = "×";
      close.setAttribute("aria-label", "Menüyü kapat");
      panelHeader.append(panelTitle, close);
      const options = document.createElement("div");
      options.className = "guest-column-picker-options";
      const optionInputs = new Map();
      headers().forEach(header => {
        if (header.classList.contains("select-col")) return;
        const key = keyOf(header);
        const label = document.createElement("label");
        label.className = "guest-column-picker-option";
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.checked = !hiddenColumns.has(key);
        checkbox.addEventListener("change", () => {
          if (checkbox.checked) hiddenColumns.delete(key);
          else hiddenColumns.add(key);
          applyHiddenColumns();
          saveLayout();
        });
        const caption = document.createElement("span");
        caption.textContent = key;
        label.append(checkbox, caption);
        options.appendChild(label);
        optionInputs.set(key, checkbox);
      });
      const reset = document.createElement("button");
      reset.type = "button";
      reset.className = "guest-column-picker-reset";
      reset.textContent = "Varsayılan düzene dön";
      reset.addEventListener("click", () => {
        hiddenColumns.clear();
        optionInputs.forEach(input => { input.checked = true; });
        applyHiddenColumns();
        saveLayout();
      });
      panel.append(panelHeader, options, reset);
      document.body.appendChild(panel);

      const closePanel = () => { panel.hidden = true; funnel.setAttribute("aria-expanded", "false"); };
      const openPanel = () => {
        panel.hidden = false;
        funnel.setAttribute("aria-expanded", "true");
        const mobile = window.matchMedia("(max-width: 760px)").matches;
        if (mobile) {
          panel.style.position = "fixed";
          panel.style.left = "50%";
          panel.style.top = "50%";
          panel.style.transform = "translate(-50%, -50%)";
        } else {
          const rect = funnel.getBoundingClientRect();
          panel.style.position = "fixed";
          panel.style.left = Math.max(12, Math.min(rect.left, window.innerWidth - 340)) + "px";
          panel.style.top = Math.max(12, Math.min(rect.bottom + 8, window.innerHeight - 480)) + "px";
          panel.style.transform = "none";
        }
      };
      funnel.setAttribute("aria-haspopup", "dialog");
      funnel.setAttribute("aria-expanded", "false");
      funnel.addEventListener("click", event => {
        event.preventDefault();
        event.stopPropagation();
        panel.hidden ? openPanel() : closePanel();
      });
      close.addEventListener("click", closePanel);
      document.addEventListener("click", event => {
        if (!panel.hidden && !panel.contains(event.target) && !funnel.contains(event.target)) closePanel();
      });
      document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !panel.hidden) {
          closePanel();
          funnel.focus();
        }
      });
    }

    let sortState = { key: "", direction: 1 };
    const sortValue = (row, index) => {
      const raw = (row.cells[index]?.innerText || row.cells[index]?.textContent || "").trim();
      const date = raw.match(/^(\d{2})\.(\d{2})\.(\d{4})$/);
      if (date) return new Date(Number(date[3]), Number(date[2]) - 1, Number(date[1])).getTime();
      const numeric = raw.replace(/[^\d,.-]/g, "").replace(",", ".");
      if (numeric && /^-?\d+(?:\.\d+)?$/.test(numeric)) return Number(numeric);
      return raw.toLocaleLowerCase("tr");
    };

    headers().forEach(th => {
      th.classList.add("guest-column-header");
      if (!th.classList.contains("select-col")) {
        const indicator = document.createElement("span");
        indicator.className = "guest-sort-indicator";
        indicator.setAttribute("aria-hidden", "true");
        th.appendChild(indicator);
        th.addEventListener("click", event => {
          if (event.target.closest(".guest-column-resizer") || th.dataset.justDragged === "1") {
            th.dataset.justDragged = "0";
            return;
          }
          const index = headers().indexOf(th);
          const key = keyOf(th);
          sortState = { key, direction: sortState.key === key ? -sortState.direction : 1 };
          rows().sort((a, b) => {
            const av = sortValue(a, index), bv = sortValue(b, index);
            const result = typeof av === "number" && typeof bv === "number"
              ? av - bv : String(av).localeCompare(String(bv), "tr", { numeric: true, sensitivity: "base" });
            return result * sortState.direction;
          }).forEach(row => table.tBodies[0].appendChild(row));
          headers().forEach(item => {
            const mark = item.querySelector(".guest-sort-indicator");
            if (mark) mark.textContent = item === th ? (sortState.direction === 1 ? " ↑" : " ↓") : "";
          });
        });
      }
      const resizer = document.createElement("span");
      resizer.className = "guest-column-resizer";
      resizer.setAttribute("role", "separator");
      resizer.setAttribute("aria-orientation", "vertical");
      resizer.setAttribute("aria-label", "Sütun genişliğini ayarla");
      resizer.tabIndex = 0;
      th.appendChild(resizer);
      resizer.addEventListener("keydown", event => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        resizeColumn(th, th.getBoundingClientRect().width + (event.key === "ArrowRight" ? 16 : -16));
        saveLayout();
      });
    });

    let resizeState = null;
    table.addEventListener("pointerdown", event => {
      const handle = event.target.closest(".guest-column-resizer");
      if (!handle) return;
      const th = handle.closest("th");
      resizeState = { th, x: event.clientX, width: th.getBoundingClientRect().width };
      event.preventDefault();
      handle.setPointerCapture?.(event.pointerId);
    });
    table.addEventListener("pointermove", event => {
      if (resizeState) resizeColumn(resizeState.th, resizeState.width + event.clientX - resizeState.x);
    });
    table.addEventListener("pointerup", () => { if (resizeState) { resizeState = null; saveLayout(); } });
    table.addEventListener("pointercancel", () => { resizeState = null; });

    let dragState = null;
    headerRow.addEventListener("pointerdown", event => {
      if (event.target.closest(".guest-column-resizer") || (event.pointerType === "mouse" && event.button !== 0)) return;
      const th = event.target.closest("th");
      if (!th || th.classList.contains("select-col")) return;
      dragState = { th, x: event.clientX, y: event.clientY, active: false };
    });
    document.addEventListener("pointermove", event => {
      if (!dragState) return;
      if (!dragState.active && Math.hypot(event.clientX - dragState.x, event.clientY - dragState.y) > 9) {
        dragState.active = true;
        dragState.th.classList.add("is-column-dragging");
      }
      if (!dragState.active) return;
      const target = document.elementFromPoint(event.clientX, event.clientY)?.closest("thead th");
      if (!target || target.closest("table") !== table) return;
      moveColumn(headers().indexOf(dragState.th), headers().indexOf(target));
    });
    document.addEventListener("pointercancel", () => { dragState?.th.classList.remove("is-column-dragging"); dragState = null; });
    document.addEventListener("pointerup", () => {
      if (!dragState) return;
      if (dragState.active) {
        dragState.th.dataset.justDragged = "1";
        dragState.th.classList.remove("is-column-dragging");
        saveLayout();
      }
      dragState = null;
    });
  }

})();