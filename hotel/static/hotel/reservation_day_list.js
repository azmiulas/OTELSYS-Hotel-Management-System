document.addEventListener("DOMContentLoaded", () => {
  const rows = [...document.querySelectorAll(".reservation-day-table tbody tr[data-reservation-url]")];
  const selectRow = (row) => {
    rows.forEach((item) => item.classList.toggle("is-selected", item === row));
  };

  const openReservation = (row) => {
    const url = row.dataset.reservationUrl;
    if (!url) return;
    if (window.parent !== window) {
      window.parent.postMessage({ type: "otelsys-open-reservation", url }, window.location.origin);
    } else {
      window.location.assign(url);
    }
  };

  rows.forEach((row, index) => {
    if (index === 0) selectRow(row);
    row.addEventListener("click", () => {
      selectRow(row);
      openReservation(row);
    });
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        selectRow(row);
        openReservation(row);
      }
    });
  });

  document.querySelector("[data-day-list-close]")?.addEventListener("click", (event) => {
    event.preventDefault();
    if (window.parent !== window) {
      window.parent.postMessage({ type: "otelsys-close-daily-list" }, window.location.origin);
    } else {
      window.history.back();
    }
  });
});
