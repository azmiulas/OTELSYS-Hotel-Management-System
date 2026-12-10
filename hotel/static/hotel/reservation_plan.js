document.addEventListener("DOMContentLoaded", () => {
  const rows = document.querySelectorAll(".reservation-plan .plan-table tbody tr[data-reservation-day-url]");
  if (rows.length) rows[0].classList.add("is-selected");
  rows.forEach((row) => {
    row.addEventListener("click", () => {
      rows.forEach((item) => item.classList.remove("is-selected"));
      row.classList.add("is-selected");
    });
    row.addEventListener("dblclick", () => {
      const url = row.dataset.reservationDayUrl;
      if (url) window.location.assign(url);
    });
  });
});
