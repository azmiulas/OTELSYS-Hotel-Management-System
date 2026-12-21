(() => {
  const grid = document.querySelector(".room-grid[data-room-dashboard-sync]");
  if (!grid || !window.matchMedia("(pointer: coarse)").matches) return;

  const threshold = 76;
  const maxPull = 112;
  let startY = 0;
  let pulling = false;
  let refreshing = false;
  let reloadTimer = null;
  let indicator = document.querySelector("[data-room-pull-refresh]");

  if (!indicator) {
    indicator = document.createElement("div");
    indicator.className = "room-pull-refresh";
    indicator.dataset.roomPullRefresh = "";
    indicator.setAttribute("role", "status");
    indicator.setAttribute("aria-live", "polite");
    indicator.innerHTML = '<span class="room-pull-refresh-icon" aria-hidden="true"></span><span data-room-pull-label>Yenilemek için aşağı çek</span>';
    grid.parentNode.insertBefore(indicator, grid);
  }

  const label = indicator.querySelector("[data-room-pull-label]");
  const atTop = () => window.scrollY <= 2 && document.documentElement.scrollTop <= 2;
  const setDistance = distance => {
    const bounded = Math.min(maxPull, distance);
    indicator.style.setProperty("--pull-distance", bounded + "px");
    indicator.style.setProperty("--pull-progress", String(Math.min(1, distance / threshold)));
    indicator.style.height = bounded + "px";
  };
  const reset = () => {
    pulling = false;
    indicator.classList.remove("is-pulling", "is-refreshing");
    label.textContent = "Yenilemek için aşağı çek";
    indicator.style.removeProperty("height");
    indicator.style.setProperty("--pull-distance", "0px");
    indicator.style.setProperty("--pull-progress", "0");
  };

  document.addEventListener("touchstart", event => {
    if (refreshing || event.touches.length !== 1 || !atTop()) return;
    const target = event.target instanceof Element ? event.target : null;
    if (!target || !grid.contains(target)) return;
    if (target.closest("button, input, select, textarea, summary, details")) return;
    if (target.closest("a") && !target.closest(".room-card")) return;
    startY = event.touches[0].clientY;
    pulling = true;
  }, {passive: true});

  document.addEventListener("touchmove", event => {
    if (!pulling || refreshing || event.touches.length !== 1 || !atTop()) return;
    const distance = Math.max(0, event.touches[0].clientY - startY);
    if (distance < 4) return;
    indicator.classList.add("is-pulling");
    setDistance(distance * 0.72);
    label.textContent = distance >= threshold ? "Bırakınca yenilenecek" : "Yenilemek için aşağı çek";
    if (distance >= 10) event.preventDefault();
  }, {passive: false});

  document.addEventListener("touchend", event => {
    if (!pulling || refreshing) return;
    const distance = event.changedTouches.length
      ? Math.max(0, event.changedTouches[0].clientY - startY) : 0;
    pulling = false;
    if (distance >= threshold && atTop()) {
      refreshing = true;
      indicator.classList.remove("is-pulling");
      indicator.classList.add("is-refreshing");
      setDistance(58);
      label.textContent = "Odalar yenileniyor…";
      // Keep the indicator visible briefly so the user sees the refresh feedback.
      reloadTimer = window.setTimeout(() => window.location.reload(), 320);
      return;
    }
    reset();
  }, {passive: true});

  document.addEventListener("touchcancel", () => {
    if (!refreshing) reset();
  }, {passive: true});

  window.addEventListener("pageshow", () => {
    refreshing = false;
    if (reloadTimer) window.clearTimeout(reloadTimer);
    reset();
  });
})();
