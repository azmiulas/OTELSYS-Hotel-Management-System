(() => {
  const grid = document.querySelector(".room-grid[data-room-dashboard-sync]");
  if (!grid || !window.matchMedia("(pointer: coarse)").matches) return;

  const threshold = 76;
  let startY = 0;
  let pulling = false;
  let refreshing = false;
  let indicator = document.querySelector("[data-room-pull-refresh]");

  if (!indicator) {
    indicator = document.createElement("div");
    indicator.className = "room-pull-refresh";
    indicator.dataset.roomPullRefresh = "";
    indicator.setAttribute("role", "status");
    indicator.setAttribute("aria-live", "polite");
    indicator.textContent = "Yenilemek için aşağı çek";
    grid.parentNode.insertBefore(indicator, grid);
  }

  const atTop = () => window.scrollY <= 2 || document.documentElement.scrollTop <= 2;
  const reset = () => {
    pulling = false;
    indicator.classList.remove("is-pulling", "is-refreshing");
    indicator.textContent = "Yenilemek için aşağı çek";
    indicator.style.setProperty("--pull-progress", "0");
  };

  document.addEventListener("touchstart", event => {
    if (refreshing || event.touches.length !== 1 || !atTop()) return;
    const target = event.target instanceof Element ? event.target : null;
    if (!target || !grid.contains(target)) return;
    if (target.closest("button, a, input, select, textarea, summary")) return;
    const roomCard = target.closest(".room-card");
    if (roomCard?.closest(".room-card-wrap")?.dataset.transferUrl) return;
    startY = event.touches[0].clientY;
    pulling = true;
  }, {passive: true});

  document.addEventListener("touchmove", event => {
    if (!pulling || refreshing || event.touches.length !== 1 || !atTop()) return;
    const distance = Math.max(0, event.touches[0].clientY - startY);
    if (distance < 4) return;
    indicator.classList.add("is-pulling");
    indicator.style.setProperty("--pull-progress", String(Math.min(1, distance / threshold)));
    indicator.textContent = distance >= threshold ? "Bırakınca yenilenecek" : "Yenilemek için aşağı çek";
  }, {passive: true});

  document.addEventListener("touchend", event => {
    if (!pulling || refreshing) return;
    const distance = event.changedTouches.length
      ? Math.max(0, event.changedTouches[0].clientY - startY) : 0;
    pulling = false;
    if (distance >= threshold && atTop()) {
      refreshing = true;
      indicator.classList.remove("is-pulling");
      indicator.classList.add("is-refreshing");
      indicator.textContent = "Odalar yenileniyor…";
      window.location.reload();
      return;
    }
    reset();
  }, {passive: true});

  document.addEventListener("touchcancel", () => {
    if (!refreshing) reset();
  }, {passive: true});

  window.addEventListener("pageshow", () => {
    refreshing = false;
    reset();
  });
})();
