document.addEventListener("DOMContentLoaded", () => {
  const forecastRows = document.querySelectorAll(".reservation-plan .plan-table tbody tr[data-reservation-day-url]");
  const dayDialog = document.querySelector(".reservation-day-dialog");
  const dayFrame = dayDialog?.querySelector("[data-reservation-day-frame]");

  forecastRows.forEach((row) => {
    row.addEventListener("click", () => {
      forecastRows.forEach((item) => item.classList.remove("is-selected"));
      row.classList.add("is-selected");
    });
    row.addEventListener("dblclick", () => {
      if (!dayDialog || !dayFrame) return;
      const url = new URL(row.dataset.reservationDayUrl, window.location.href);
      url.searchParams.set("modal", "1");
      dayFrame.src = url.href;
      dayDialog.showModal();
    });
  });

  window.addEventListener("message", (event) => {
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
