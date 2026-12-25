(() => {
  const panel = document.querySelector("[data-room-filters]");
  panel.querySelector("[data-refresh-rooms]").addEventListener("click", () => window.location.reload());
  const toggle = document.querySelector("[data-filters-toggle]");
  const search = panel.querySelector("[data-room-search]");
  const buttons = [...panel.querySelectorAll("[data-filter]")];
  let cards = [...document.querySelectorAll(".room-card-wrap")];
  const empty = document.querySelector("[data-filter-empty]");
  let selected = "all";

  const normalize = (value) => value.toLocaleLowerCase("tr")
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "").replaceAll("ı", "i");
  const matches = (card, filter) => {
    const data = card.dataset;
    const occupied = data.occupied === "1";
    const vacant = !occupied && data.reserved !== "1" && data.arrival !== "1";
    switch (filter) {
      case "all": return true;
      case "occupied": case "staying": case "guests": return occupied;
      case "vacant": return vacant;
      case "blocked": return data.arrival === "1";
      case "children": return occupied && Number(data.children) > 0;
      case "arrivals": return data.arrival === "1";
      case "arrived": return data.arrived === "1";
      case "departing": return data.departing === "1";
      case "dnd": return data.status === "dnd";
      case "dirty_occupied": return data.status === "dirty" && occupied;
      case "dirty_vacant": return data.status === "dirty" && vacant;
      case "clean_occupied": return data.status === "clean" && occupied;
      case "clean_vacant": return data.status === "clean" && vacant;
      default: return false;
    }
  };
  const applyFilter = () => {
    const query = normalize(search.value.trim());
    for (const card of cards) {
      const visible = matches(card, selected) && (!query || normalize(card.querySelector(".room-info").textContent).includes(query));
      card.hidden = !visible;
      if (!visible) {
        card.querySelectorAll("details").forEach((details) => { details.open = false; });
        card.querySelector(".room-info")?.setAttribute("hidden", "");
      }
    }
    empty.hidden = cards.length === 0 || cards.some((card) => !card.hidden);
    buttons.forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.filter === selected));
    });
  };
  const updateCounts = () => {
    panel.querySelectorAll("[data-count]").forEach((element) => {
      const key = element.dataset.count;
      if (key === "departed") return;
      element.textContent = key === "guests" || key === "children"
        ? cards.reduce((sum, card) => sum + Number(card.dataset[key]), 0)
        : cards.filter((card) => matches(card, key)).length;
    });
  };
  const closePanel = () => {
    panel.classList.remove("is-open");
    toggle.setAttribute("aria-expanded", "false");
  };

  // Allow the mobile filter panel to be moved by its title bar.
  const dragHandle = panel.querySelector(".room-filters-heading");
  let dragState = null;
  dragHandle.style.touchAction = "none";
  dragHandle.addEventListener("pointerdown", (event) => {
    if (!window.matchMedia("(max-width: 760px)").matches) return;
    if (event.target.closest("[data-filters-close]")) return;
    const rect = panel.getBoundingClientRect();
    dragState = { pointerId: event.pointerId, x: event.clientX, y: event.clientY, left: rect.left, top: rect.top };
    dragHandle.setPointerCapture(event.pointerId);
    panel.style.left = rect.left + "px";
    panel.style.top = rect.top + "px";
    panel.style.right = "auto";
    panel.style.bottom = "auto";
    panel.style.transform = "none";
    event.preventDefault();
  });
  dragHandle.addEventListener("pointermove", (event) => {
    if (!dragState || event.pointerId !== dragState.pointerId) return;
    const maxLeft = Math.max(0, window.innerWidth - panel.offsetWidth);
    const maxTop = Math.max(0, window.innerHeight - panel.offsetHeight);
    const left = Math.min(maxLeft, Math.max(0, dragState.left + event.clientX - dragState.x));
    const top = Math.min(maxTop, Math.max(0, dragState.top + event.clientY - dragState.y));
    panel.style.left = left + "px";
    panel.style.top = top + "px";
  });
  const stopDragging = (event) => {
    if (dragState && event.pointerId === dragState.pointerId) dragState = null;
  };
  dragHandle.addEventListener("pointerup", stopDragging);
  dragHandle.addEventListener("pointercancel", stopDragging);
  toggle.addEventListener("click", () => {
    const open = panel.classList.toggle("is-open");
    toggle.setAttribute("aria-expanded", String(open));
  });
  panel.querySelector("[data-filters-close]").addEventListener("click", () => {
    closePanel();
    toggle.focus();
  });
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && panel.classList.contains("is-open")) {
      closePanel();
      toggle.focus();
    }
  });
  buttons.forEach((button) => button.addEventListener("click", () => {
    const filter = button.dataset.filter;
    if (filter === "guests" || filter === "children") {
      const guestsUrl = new URL(panel.dataset.guestsUrl, window.location.href);
      if (filter === "children") guestsUrl.searchParams.set("age", "child");
      window.location.assign(guestsUrl.toString());
      return;
    }
    selected = filter === selected ? "all" : filter;
    applyFilter();
    if (window.matchMedia("(max-width: 760px)").matches) {
      closePanel();
      toggle.focus();
    }
  }));
  search.addEventListener("input", applyFilter);
  const statistics = document.querySelector("[data-room-statistics]");
  const statisticsOpen = panel.querySelector("[data-statistics-open]");
  const statisticsClose = [...statistics.querySelectorAll("[data-statistics-close]")];
  const countValue = (key) => panel.querySelector('[data-count="' + key + '"]')?.textContent.trim() || "0";
  const updateStatistics = () => {
    const values = {
      all: countValue("all"), occupied: countValue("occupied"), vacant: countValue("vacant"),
      guests: countValue("guests"), arrivals: countValue("arrivals"), blocked: countValue("blocked"),
      departing: countValue("departing"), departed: countValue("departed"),
      net: String(Number(countValue("arrivals")) + Number(countValue("staying"))),
      occupancy: (Number(countValue("all")) ? (100 * Number(countValue("occupied")) / Number(countValue("all"))).toFixed(2).replace(".", ",") : "0,00") + "%",
    };
    statistics.querySelectorAll("[data-stat]").forEach((node) => { node.textContent = values[node.dataset.stat] ?? "0"; });
  };
  statisticsOpen.addEventListener("click", () => { updateStatistics(); statistics.showModal(); });
  statisticsClose.forEach((button) => button.addEventListener("click", () => statistics.close()));
  statistics.addEventListener("click", (event) => { if (event.target === statistics) statistics.close(); });
  document.addEventListener("rooms:updated", () => {
    cards = [...document.querySelectorAll(".room-card-wrap")];
    updateCounts();
    applyFilter();
    if (statistics.open) updateStatistics();
  });
  document.addEventListener("rooms:counts-updated", () => {
    if (statistics.open) updateStatistics();
  });
  document.addEventListener("housekeeping:updated", (event) => {
    for (const room of event.detail) {
      const card = cards.find((item) => item.dataset.roomId === String(room.id));
      if (card) card.dataset.status = room.status;
    }
    updateCounts();
    applyFilter();
  });
})();
