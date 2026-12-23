(() => {
  const embedded = window.parent !== window;
  const send = (type) => {
    if (embedded) window.parent.postMessage(type, window.location.origin);
    else if (type === "reservation-list-close") window.location.href = "/";
    else if (type === "reservation-list-new") window.location.href = "/reservations/new/";
  };
  document.querySelectorAll("[data-reservation-list-close]").forEach((button) => {
    button.addEventListener("click", () => send("reservation-list-close"));
  });
  document.querySelector("[data-reservation-list-new]")?.addEventListener("click", () => send("reservation-list-new"));
  const search = document.querySelector("[data-reservation-search]");
  search?.addEventListener("input", () => {
    const query = search.value.trim().toLocaleLowerCase("tr");
    document.querySelectorAll("[data-reservation-row]").forEach((row) => {
      const haystack = (row.dataset.search || row.textContent).toLocaleLowerCase("tr");
      row.hidden = query !== "" && !haystack.includes(query);
    });
  });
})();
