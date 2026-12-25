/* Shared Excel-like column controls for OTELSYS list tables. */
(() => {
  const tables = document.querySelectorAll(
    ".table-wrap table, .plan-table-wrap table, .report-table-wrap table, .housekeeping-table-wrap table, .activity-table-wrap table, .cash-table-wrap table"
  );
  const normalize = value => String(value || "").trim().toLocaleLowerCase("tr");
  const sortValue = value => {
    const text = String(value || "").trim();
    const date = text.match(/^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$/);
    if (date) return { numeric: true, value: Number(date[3] + date[2].padStart(2,"0") + date[1].padStart(2,"0")) };
    const number = text.replace(/\s/g,"").replace(/\.(?=\d{3}(?:\D|$))/g,"").replace(",",".");
    if (number && /^-?\d+(?:\.\d+)?$/.test(number)) return { numeric: true, value: Number(number) };
    return { numeric: false, value: normalize(text) };
  };

  tables.forEach(table => {
    if (table.dataset.columnControlsReady === "true") return;
    const head = table.tHead?.rows?.[0];
    const body = table.tBodies?.[0];
    if (!head || !body || head.cells.length < 2) return;
    table.dataset.columnControlsReady = "true";
    const allRows = [...table.rows];
    const headers = [...head.cells];
    const minWidth = 42;

    headers.forEach((header, initialIndex) => {
      const controlsDisabled = header.dataset.noColumnControls === "true";
      const movableOnly = controlsDisabled && header.dataset.columnMovable === "true";
      if (initialIndex === 0 || (controlsDisabled && !movableOnly)) return;

      header.classList.add("otelsys-column-header");
      header.draggable = true;
      if (movableOnly) header.classList.add("otelsys-column-movable-only");

      // Drag-and-drop is available to regular columns and to action-only
      // columns explicitly marked as movable. The latter do not get resize
      // grips or sort handlers, so their operation buttons remain untouched.
      header.addEventListener("dragstart", event => {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", String([...head.cells].indexOf(header)));
        header.classList.add("otelsys-column-dragging");
      });
      header.addEventListener("dragend", () => headers.forEach(cell => cell.classList.remove("otelsys-column-dragging","otelsys-column-target")));
      header.addEventListener("dragover", event => {
        event.preventDefault();
        header.classList.add("otelsys-column-target");
      });
      header.addEventListener("dragleave", () => header.classList.remove("otelsys-column-target"));
      header.addEventListener("drop", event => {
        event.preventDefault();
        header.classList.remove("otelsys-column-target");
        const from = Number(event.dataTransfer.getData("text/plain"));
        const to = [...head.cells].indexOf(header);
        if (!Number.isInteger(from) || from <= 0 || to <= 0 || from === to) return;
        allRows.forEach(row => {
          const moving = row.cells[from];
          const target = row.cells[to];
          if (!moving || !target) return;
          if (from < to) target.after(moving);
          else target.before(moving);
        });
      });

      if (movableOnly) return;

      const grip = document.createElement("span");
      grip.className = "otelsys-column-grip";
      grip.setAttribute("role", "separator");
      grip.setAttribute("aria-orientation", "vertical");
      grip.setAttribute("aria-label", (header.textContent || "").trim() + " sütun genişliği");
      header.append(grip);

      grip.addEventListener("pointerdown", event => {
        event.preventDefault();
        event.stopPropagation();
        const startX = event.clientX;
        const startWidth = header.getBoundingClientRect().width;
        const index = [...head.cells].indexOf(header);
        const cells = allRows.map(row => row.cells[index]).filter(Boolean);
        const move = e => {
          const width = Math.max(minWidth, startWidth + e.clientX - startX);
          cells.forEach(cell => {
            cell.style.width = width + "px";
            cell.style.minWidth = width + "px";
          });
        };
        const stop = () => {
          grip.removeEventListener("pointermove", move);
          grip.removeEventListener("pointerup", stop);
          grip.removeEventListener("pointercancel", stop);
        };
        grip.addEventListener("pointermove", move);
        grip.addEventListener("pointerup", stop);
        grip.addEventListener("pointercancel", stop);
      });

      header.classList.add("otelsys-column-sortable");
      header.tabIndex = 0;
      header.setAttribute("role","button");
      let direction = 0;
      const sort = () => {
        direction = direction === 1 ? -1 : 1;
        headers.forEach(cell => cell.removeAttribute("aria-sort"));
        header.setAttribute("aria-sort", direction === 1 ? "ascending" : "descending");
        const column = [...head.cells].indexOf(header);
        const rows = [...body.rows];
        rows.sort((a,b) => {
          const av = sortValue(a.cells[column]?.textContent);
          const bv = sortValue(b.cells[column]?.textContent);
          const result = av.numeric && bv.numeric
            ? av.value - bv.value
            : String(av.value).localeCompare(String(bv.value),"tr",{numeric:true,sensitivity:"base"});
          return result * direction;
        });
        rows.forEach(row => body.append(row));
      };
      header.addEventListener("click", event => {
        if (event.target === grip || header.classList.contains("otelsys-column-dragging")) return;
        sort();
      });
      header.addEventListener("keydown", event => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); sort(); }
      });
    });
  });
})();
