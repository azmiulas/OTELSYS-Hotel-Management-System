document.addEventListener("DOMContentLoaded", () => {
  const rows = [...document.querySelectorAll(".reservation-day-table tbody tr[data-reservation-url]")];
  const selectRow = (row) => {
    rows.forEach((item) => item.classList.toggle("is-selected", item === row));
  };

  const openReservation = (row) => {
    const url = row.dataset.reservationUrl;
    if (!url) return;
    const reservationWindow = window.open(
      new URL(url, window.location.href).href,
      "_blank",
      "popup=yes,width=1500,height=900,resizable=yes,scrollbars=yes"
    );
    reservationWindow?.focus();
  };

  rows.forEach((row, index) => {
    if (index === 0) selectRow(row);
    row.addEventListener("click", () => selectRow(row));
    row.addEventListener("dblclick", () => openReservation(row));
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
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
      window.close();
      if (!window.closed) window.history.back();
    }
  });
});
