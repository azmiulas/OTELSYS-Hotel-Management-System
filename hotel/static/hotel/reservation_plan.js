document.addEventListener("DOMContentLoaded", () => {
  const forecastRows = [...document.querySelectorAll(".reservation-plan .plan-table tbody tr[data-reservation-day-url]")];
  const dayDialog = document.querySelector(".reservation-day-dialog");
  const dayFrame = dayDialog?.querySelector("[data-reservation-day-frame]");

  const selectRow = (row, focus = false) => {
    forecastRows.forEach(item => item.classList.toggle("is-selected", item === row));
    if (focus) {
      row.focus({ preventScroll: true });
      row.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  };

  const openDay = row => {
    if (!dayDialog || !dayFrame) return;
    const url = new URL(row.dataset.reservationDayUrl, window.location.href);
    url.searchParams.set("modal", "1");
    dayFrame.src = url.href;
    dayDialog.showModal();
  };

  forecastRows.forEach((row, index) => {
    row.addEventListener("click", () => selectRow(row, true));
    row.addEventListener("focus", () => selectRow(row));
    row.addEventListener("dblclick", () => openDay(row));
    row.addEventListener("keydown", event => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const direction = event.key === "ArrowDown" ? 1 : -1;
        const next = forecastRows[Math.max(0, Math.min(forecastRows.length - 1, index + direction))];
        if (next && next !== row) selectRow(next, true);
      } else if (event.key === "Home" || event.key === "End") {
        event.preventDefault();
        selectRow(event.key === "Home" ? forecastRows[0] : forecastRows[forecastRows.length - 1], true);
      } else if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openDay(row);
      }
    });
  });

  window.addEventListener("message", event => {
    if (event.origin !== window.location.origin || event.source !== dayFrame?.contentWindow) return;
    if (event.data?.type === "otelsys-open-reservation" && event.data.url) {
      dayDialog.close();
      const link = document.createElement("a");
      link.href = event.data.url;
      window.openReservationDialog?.(link);
    }
    if (event.data?.type === "otelsys-close-daily-list") dayDialog.close();
  });

  dayDialog?.addEventListener("close", () => {
    dayFrame?.removeAttribute("src");
  });
});
