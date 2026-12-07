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

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && event.key.toLowerCase() === "b") {
    event.preventDefault();
    window.location.href = document.querySelector(".block-shortcuts a.active").href;
  }
});
