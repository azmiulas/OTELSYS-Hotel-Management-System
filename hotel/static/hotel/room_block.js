const dateInput = document.querySelector(".block-date-form input[type='date']");
dateInput?.addEventListener("change", () => dateInput.form.requestSubmit());

document.querySelector("[data-block-refresh]")?.addEventListener("click", () => {
  window.location.reload();
});

const normalize = (value) => value.toLocaleLowerCase("tr").trim();
const filterRows = (input, selector) => {
  input?.addEventListener("input", () => {
    const query = normalize(input.value);
    document.querySelectorAll(selector).forEach((row) => {
      row.hidden = query !== "" && !normalize(row.dataset.search || "").includes(query);
    });
  });
};

filterRows(document.querySelector("[data-reservation-filter]"), "[data-arrival-row]");
filterRows(document.querySelector("[data-room-filter]"), "[data-room-row]");

document.querySelectorAll("[data-arrival-row]").forEach(row => {
  const open = () => { window.location.href = row.dataset.url; };
  row.addEventListener("click", event => { if (!event.target.closest("a")) open(); });
  row.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(); }
  });
});
document.querySelectorAll("[data-grid-cell]").forEach(cell => {
  cell.addEventListener("click", () => {
    document.querySelector(".block-calendar .is-selected")?.classList.remove("is-selected");
    cell.classList.add("is-selected");
  });
});
const contextMenu = document.querySelector("[data-block-context-menu]");
document.querySelectorAll("[data-block-date-cell]").forEach(cell => {
  cell.addEventListener("contextmenu", event => {
    event.preventDefault();
    document.querySelector(".block-calendar .is-selected")?.classList.remove("is-selected");
    cell.classList.add("is-selected");
    const form = contextMenu.querySelector("[data-block-lock-form]");
    form.elements.room.value = cell.dataset.room;
    form.elements.stay_date.value = cell.dataset.date;
    contextMenu.querySelector("[data-block-lock]").disabled = cell.dataset.locked === "true" || cell.dataset.occupied === "true";
    contextMenu.querySelector("[data-block-unlock]").disabled = cell.dataset.locked !== "true";
    const link = contextMenu.querySelector("[data-block-new-reservation]");
    const url = new URL(link.href, window.location.href);
    url.searchParams.set("block_room", cell.dataset.room);
    url.searchParams.set("block_date", cell.dataset.date);
    link.href = url.href;
    contextMenu.hidden = false;
    const rect = contextMenu.getBoundingClientRect();
    contextMenu.style.left = `${Math.max(0, Math.min(event.clientX, window.innerWidth - rect.width))}px`;
    contextMenu.style.top = `${Math.max(0, Math.min(event.clientY, window.innerHeight - rect.height))}px`;
    link.focus();
  });
});
document.addEventListener("click", event => {
  if (!event.target.closest("[data-block-context-menu]") || event.target.closest("[data-block-new-reservation]")) contextMenu.hidden = true;
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !contextMenu.hidden) contextMenu.hidden = true;
});
const confirmation = document.querySelector("[data-block-confirmation]");
if (confirmation) {
  confirmation.removeAttribute("open");
  confirmation.showModal();
  window.makeDialogDraggable(confirmation, confirmation.querySelector("[data-drag-handle]"));
  confirmation.addEventListener("cancel", event => {
    event.preventDefault();
    confirmation.close();
    document.querySelector("#block-room-number")?.focus();
  });
  confirmation.querySelector("a").addEventListener("click", event => {
    event.preventDefault();
    confirmation.close();
    document.querySelector("#block-room-number")?.focus();
  });
}

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && event.key.toLowerCase() === "b") {
    event.preventDefault();
    window.location.href = document.querySelector(".block-shortcuts a.active").href;
  }
});
