(() => {
  const root = document.querySelector("[data-audit-workspace]");
  if (!root) return;
  const tabs = [...root.querySelectorAll("button[data-audit-tab]")];
  const panels = [...root.querySelectorAll("[data-audit-panel]")];
  const title = root.querySelector("[data-audit-current-title]");
  const subtitle = root.querySelector("[data-audit-current-subtitle]");
  const step = root.querySelector("[data-audit-step-count]");
  const search = root.querySelector("[data-audit-search]");
  const order = ["missing","departures","problems","rates","printed"];
  const labels = {
    missing:["Gelmeyenler","Check-in yapmayan (No Show) rezervasyonlar"],
    departures:["Checkout Olacaklar","Çıkış tarihi gelen odalar"],
    problems:["Sorunlu Folyolar","Kontrol edilmesi gereken folyo ve fiyat kayıtları"],
    rates:["Basılacak Fiyatlar","Gün sonu folyo kayıtlarına işlenecek konaklama fiyatları"],
    printed:["Basılmış Fiyatlar","Daha önce gün sonuna işlenmiş fiyat kayıtları"]
  };
  let active = "missing", selected = null;
  const actionForm = root.querySelector("#audit-selected-action");
  const generalToolbar = root.querySelector("[data-audit-general-toolbar]");
  const reservationButton = root.querySelector("[data-audit-open-reservation]");
  const folioButton = root.querySelector("[data-audit-open-folio]");
  const actionButtons = [...root.querySelectorAll("[data-audit-action]")];
  const bulkButtons = [...root.querySelectorAll("[data-audit-bulk-action]")];

  function updateActions() {
    if (reservationButton) reservationButton.disabled = !selected?.dataset.reservationUrl;
    const unpriced = selected?.dataset.auditKind === "unpriced";
    if (folioButton) folioButton.disabled = !unpriced;
    actionButtons.forEach(button => {
      if (button.dataset.auditAction === "approve_complimentary") { button.disabled = !unpriced; return; }
      const reserved = selected?.dataset.reservationStatus === "Rezervasyon";
      const paid = selected?.dataset.hasPayment === "true";
      button.disabled = !reserved || (button.dataset.auditAction === "cancel_no_show" ? paid : !paid);
    });
  }
  function showPanel(key) {
    if (!order.includes(key)) return;
    active = key;
    tabs.forEach(tab => tab.setAttribute("aria-selected", String(tab.dataset.auditTab === key)));
    panels.forEach(panel => { panel.hidden = panel.dataset.auditPanel !== key; });
    if (generalToolbar) generalToolbar.hidden = ["problems","rates","printed"].includes(key);
    if (title) title.textContent = labels[key][0];
    if (subtitle) subtitle.textContent = labels[key][1];
    if (step) step.textContent = (order.indexOf(key)+1) + " / 5. Adım";
    if (search) search.value = "";
    selected = null;
    root.querySelectorAll("[data-audit-row]").forEach(row => row.classList.remove("is-selected"));
    updateActions();
  }
  tabs.forEach(tab => tab.addEventListener("click", () => showPanel(tab.dataset.auditTab)));
  root.querySelectorAll("[data-audit-row]").forEach(row => row.addEventListener("click", event => {
    const radio = row.querySelector('input[type="radio"]');
    if (radio && event.target !== radio) radio.checked = true;
    selected = row;
    root.querySelectorAll("[data-audit-row]").forEach(item => item.classList.toggle("is-selected", item === row));
    updateActions();
  }));
  if (reservationButton) reservationButton.addEventListener("click", () => {
    if (selected?.dataset.reservationUrl) window.location.assign(selected.dataset.reservationUrl);
  });
  if (folioButton) folioButton.addEventListener("click", () => {
    if (selected?.dataset.reservationUrl) window.location.assign(selected.dataset.reservationUrl);
  });
  actionButtons.forEach(button => button.addEventListener("click", () => {
    if (!selected || !actionForm) return;
    actionForm.querySelector('[name="action"]').value = button.dataset.auditAction;
    actionForm.querySelector('[name="reservation"]').value = selected.dataset.reservationId;
    actionForm.requestSubmit();
  }));
  bulkButtons.forEach(button => button.addEventListener("click", () => {
    if (!actionForm) return;
    actionForm.querySelector('[name="action"]').value = button.dataset.auditBulkAction;
    actionForm.querySelector('[name="reservation"]').value = "";
    actionForm.requestSubmit();
  }));

  // Excel-like column sorting and resizing for each step's grid.
  root.querySelectorAll(".audit-grid").forEach(table => {
    const head = table.tHead?.rows[0];
    if (!head) return;
    [...head.cells].forEach((th,index) => {
      const grip = document.createElement("span");
      grip.className = "audit-col-resize";
      grip.setAttribute("aria-hidden","true");
      th.appendChild(grip);
      th.addEventListener("click", event => {
        if (event.target.closest(".audit-col-resize")) return;
        const body = table.tBodies[0];
        if (!body) return;
        const dataRows = [...body.rows].filter(row => row.cells.length === head.cells.length);
        const ascending = th.dataset.sortDirection !== "asc";
        const getValue = cell => cell.querySelector("input")?.value ?? cell.textContent.trim();
        dataRows.sort((a,b) => {
          const av=getValue(a.cells[index]), bv=getValue(b.cells[index]);
          const an=Number(av.replace(",", ".")), bn=Number(bv.replace(",", "."));
          return av && bv && Number.isFinite(an) && Number.isFinite(bn)
            ? (ascending ? an-bn : bn-an)
            : (ascending ? av.localeCompare(bv,"tr") : bv.localeCompare(av,"tr"));
        });
        dataRows.forEach(row => body.appendChild(row));
        [...head.cells].forEach(cell => delete cell.dataset.sortDirection);
        th.dataset.sortDirection = ascending ? "asc" : "desc";
      });
      grip.addEventListener("pointerdown", event => {
        event.preventDefault(); event.stopPropagation();
        const x=event.clientX, width=th.getBoundingClientRect().width;
        const move=e => {
          const next=Math.max(55,width+e.clientX-x);
          [...table.rows].forEach(row => { if(row.cells[index]) { row.cells[index].style.width=next+"px"; row.cells[index].style.minWidth=next+"px"; }});
        };
        const up=() => { document.removeEventListener("pointermove",move); document.removeEventListener("pointerup",up); };
        document.addEventListener("pointermove",move); document.addEventListener("pointerup",up);
      });
      th.draggable = true;
      th.addEventListener("dragstart",event => event.dataTransfer.setData("text/plain",String(index)));
      th.addEventListener("dragover",event => event.preventDefault());
      th.addEventListener("drop",event => {
        event.preventDefault();
        const from=Number(event.dataTransfer.getData("text/plain")), to=index;
        if (!Number.isInteger(from) || from===to) return;
        [...table.rows].forEach(row => {
          const source=row.cells[from], target=row.cells[to];
          if(source && target) row.insertBefore(source,from<to ? target.nextSibling : target);
        });
      });
    });
  });
  if (search) search.addEventListener("input",() => {
    const panel=panels.find(item => item.dataset.auditPanel===active);
    panel?.querySelectorAll("tbody tr").forEach(row => {
      row.hidden=!row.textContent.toLocaleLowerCase("tr").includes(search.value.toLocaleLowerCase("tr"));
    });
  });
  root.querySelector("[data-audit-next]")?.addEventListener("click",() => showPanel(order[Math.min(order.length-1,order.indexOf(active)+1)]));
  root.querySelector("[data-audit-skip]")?.addEventListener("click",() => {
    tabs.find(tab => tab.dataset.auditTab===active)?.classList.add("is-checked");
    showPanel(order[Math.min(order.length-1,order.indexOf(active)+1)]);
  });
  root.querySelector("[data-audit-cancel]")?.addEventListener("click",() => {
    if(window.confirm("Gün sonu kontrolünden çıkmak istiyor musunuz?")) window.location.assign("/rooms/");
  });
  root.querySelector("[data-audit-print]")?.addEventListener("click",() => window.print());
  root.querySelector("[data-audit-columns]")?.addEventListener("click",() => {
    const panel=panels.find(item => item.dataset.auditPanel===active);
    const table=panel?.querySelector("table");
    if(!table) return;
    [...table.rows].forEach(row => [...row.cells].forEach((cell,index) => {
      if(row===table.tHead?.rows[0]) return;
      const text=cell.querySelector("input")?.value ?? cell.textContent.trim();
      const width=Math.max(55,Math.min(360,(text.length+3)*8));
      cell.style.width=width+"px"; cell.style.minWidth=width+"px";
    }));
  });
  root.querySelector("[data-audit-note]")?.addEventListener("click",() => {
    window.alert("Gün sonu notları için OTELSYS Not alanını kullanın.");
  });
  root.querySelector("[data-audit-export]")?.addEventListener("click",() => {
    const panel=panels.find(item => item.dataset.auditPanel===active), table=panel?.querySelector("table");
    if(!table) return;
    const csv=[...table.rows].map(row => [...row.cells].map(cell => {
      const value=cell.querySelector("input")?.value ?? cell.textContent.trim();
      return '"' + value.replaceAll('"','""') + '"';
    }).join(";")).join("\n");
    const blob=new Blob(["\ufeff"+csv],{type:"text/csv;charset=utf-8"});
    const url=URL.createObjectURL(blob), link=document.createElement("a");
    link.href=url; link.download="OTELSYS-"+active+".csv"; link.click(); URL.revokeObjectURL(url);
  });
  root.querySelectorAll("[data-audit-price]").forEach(input => {
    const update=() => {
      const total=input.closest("tr")?.querySelector("[data-audit-total]");
      const amount=Number(input.value||0), rate=Number(input.dataset.rate||1), rooms=Number(input.dataset.roomCount||1);
      if(total) total.textContent=(amount*rate*rooms).toLocaleString("tr-TR",{minimumFractionDigits:2,maximumFractionDigits:2});
    };
    input.addEventListener("input",update); update();
  });
  showPanel("missing");
})();