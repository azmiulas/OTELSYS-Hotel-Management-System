const entry = document.querySelector(".reservation-entry");
if (entry) {
  entry.querySelector("[data-window-minimize]")?.addEventListener("click", () => {
    entry.classList.toggle("is-window-minimized");
  });
  entry.querySelector("[data-window-maximize]")?.addEventListener("click", () => {
    entry.classList.toggle("is-window-maximized");
    entry.classList.remove("is-window-minimized");
  });
  entry.querySelector("[data-reservation-close]")?.addEventListener("click", (event) => {
    event.preventDefault();
    window.close();
    window.setTimeout(() => {
      if (!window.closed) window.location.assign(entry.dataset.closeHref || "/");
    }, 120);
  });
}