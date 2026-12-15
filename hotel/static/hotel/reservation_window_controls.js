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

// Keep the full reservation tab strip reachable on touch screens and desktop.
document.querySelectorAll(".reservation-entry .reservation-tabs").forEach((tabs) => {
  let touchStartX = 0;
  let touchStartY = 0;
  let touchStartScroll = 0;
  let touchScrolling = false;

  tabs.addEventListener("touchstart", (event) => {
    if (!event.touches || event.touches.length !== 1) return;
    touchStartX = event.touches[0].clientX;
    touchStartY = event.touches[0].clientY;
    touchStartScroll = tabs.scrollLeft;
    touchScrolling = false;
  }, { passive: true });

  tabs.addEventListener("touchmove", (event) => {
    if (!event.touches || event.touches.length !== 1) return;
    const dx = event.touches[0].clientX - touchStartX;
    const dy = event.touches[0].clientY - touchStartY;
    if (!touchScrolling && Math.abs(dx) > 7 && Math.abs(dx) > Math.abs(dy)) {
      touchScrolling = true;
    }
    if (touchScrolling) {
      tabs.scrollLeft = touchStartScroll - dx;
      event.preventDefault();
    }
  }, { passive: false });

  let mouseDown = false;
  let mouseStartX = 0;
  let mouseStartScroll = 0;
  tabs.addEventListener("mousedown", (event) => {
    if (event.button !== 0) return;
    mouseDown = true;
    mouseStartX = event.clientX;
    mouseStartScroll = tabs.scrollLeft;
  });
  window.addEventListener("mousemove", (event) => {
    if (!mouseDown) return;
    const dx = event.clientX - mouseStartX;
    if (Math.abs(dx) > 4) {
      tabs.scrollLeft = mouseStartScroll - dx;
      event.preventDefault();
    }
  });
  window.addEventListener("mouseup", () => { mouseDown = false; });

  tabs.addEventListener("click", (event) => {
    const tab = event.target.closest("[data-reservation-tab]");
    if (!tab) return;
    const left = tab.offsetLeft;
    const right = left + tab.offsetWidth;
    if (left < tabs.scrollLeft) tabs.scrollTo({ left, behavior: "smooth" });
    else if (right > tabs.scrollLeft + tabs.clientWidth) {
      tabs.scrollTo({ left: right - tabs.clientWidth, behavior: "smooth" });
    }
  });
});
