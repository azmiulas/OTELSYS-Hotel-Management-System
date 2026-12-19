const statusContainer = document.querySelector("[data-housekeeping-sync]");
const roomDashboardContainer = document.querySelector("[data-room-dashboard-sync]");
const syncError = document.querySelector("[data-status-sync-error]");
let syncing = false;

function updateRoomCard(room) {
  const wrap = document.querySelector(`.room-card-wrap[data-room-id="${room.id}"]`);
  if (!wrap) return;
  const card = wrap.querySelector(".room-card");
  card.classList.toggle("dirty", room.status === "dirty");
  card.classList.toggle("dnd", room.status === "dnd");
}

function updateHousekeepingRow(room) {
  const checkbox = document.querySelector(`.housekeeping-form input[name="room"][value="${room.id}"]`);
  if (!checkbox) return;
  const row = checkbox.closest("tr");
  const badge = row.querySelector(".housekeeping-status");
  row.classList.toggle("housekeeping-dirty", room.status === "dirty");
  badge.className = `housekeeping-status ${room.status}`;
  badge.textContent = room.label;
}

async function syncHousekeeping() {
  if (!statusContainer || syncing || document.hidden) return;
  syncing = true;
  try {
    const response = await fetch(statusContainer.dataset.housekeepingSync, {
      cache: "no-store",
      headers: {Accept: "application/json"},
    });
    if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) {
      throw new Error("Durum sorgusu başarısız");
    }
    const data = await response.json();
    const counts = {clean: 0, dirty: 0, dnd: 0};
    for (const room of data.rooms) {
      if (!(room.status in counts)) throw new Error("Geçersiz oda durumu");
      counts[room.status] += 1;
      updateRoomCard(room);
      updateHousekeepingRow(room);
    }
    for (const [status, count] of Object.entries(counts)) {
      const countElement = document.querySelector(`.housekeeping-count.${status} strong`);
      if (countElement) countElement.textContent = count;
    }
    document.dispatchEvent(new CustomEvent("housekeeping:updated", {detail: data.rooms}));
    syncError.hidden = true;
    syncError.textContent = "";
  } catch (error) {
    syncError.textContent = syncError.dataset.message;
    syncError.hidden = false;
  } finally {
    syncing = false;
  }
}


let dashboardSyncing = false;
let dashboardRefreshQueued = false;

async function syncRoomDashboard() {
  if (!roomDashboardContainer || document.hidden) return;
  if (dashboardSyncing) {
    dashboardRefreshQueued = true;
    return;
  }
  dashboardSyncing = true;
  try {
    const response = await fetch(roomDashboardContainer.dataset.roomDashboardSync, {
      cache: "no-store",
      headers: {Accept: "application/json"},
    });
    if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) {
      throw new Error("Oda panosu güncellenemedi");
    }
    const payload = await response.json();
    if (typeof payload.html !== "string") throw new Error("Geçersiz oda panosu yanıtı");
    const freshDocument = new DOMParser().parseFromString(payload.html, "text/html");
    const freshGrid = freshDocument.querySelector(".room-grid");
    const currentGrid = document.querySelector(".room-grid");
    const freshFilters = freshDocument.querySelector("[data-room-filters]");
    const currentFilters = document.querySelector("[data-room-filters]");
    if (!freshGrid || !currentGrid || !freshFilters || !currentFilters) {
      throw new Error("Oda panosu verileri eksik");
    }
    freshFilters.querySelectorAll("[data-count]").forEach(freshCount => {
      const currentCount = currentFilters.querySelector(
        '[data-count="' + freshCount.dataset.count + '"]',
      );
      if (currentCount) currentCount.textContent = freshCount.textContent;
    });
    const gridSignature = grid => {
      const copy = grid.cloneNode(true);
      copy.querySelectorAll('input[name="csrfmiddlewaretoken"]').forEach(input => input.remove());
      return copy.innerHTML;
    };
    if (gridSignature(currentGrid) === gridSignature(freshGrid)) {
      document.dispatchEvent(new CustomEvent("rooms:counts-updated"));
      if (syncError) {
        syncError.hidden = true;
        syncError.textContent = "";
      }
      return;
    }
    currentGrid.replaceWith(freshGrid);
    document.dispatchEvent(new CustomEvent("rooms:updated", {detail: freshGrid}));
    if (syncError) {
      syncError.hidden = true;
      syncError.textContent = "";
    }
  } catch (error) {
    if (syncError) {
      syncError.textContent = syncError.dataset.message;
      syncError.hidden = false;
    }
  } finally {
    dashboardSyncing = false;
    if (dashboardRefreshQueued) {
      dashboardRefreshQueued = false;
      window.setTimeout(syncRoomDashboard, 0);
    }
  }
}

if (roomDashboardContainer) {
  // A reservation can be canceled in another tab. BroadcastChannel makes the
  // room plan refresh immediately after the server confirms the cancellation,
  // instead of waiting for the periodic safety poll.
  if ("BroadcastChannel" in window) {
    const roomUpdates = new BroadcastChannel("otelsys-room-dashboard");
    roomUpdates.addEventListener("message", event => {
      if (event.data?.type === "refresh") syncRoomDashboard();
    });
  }
  window.addEventListener("storage", event => {
    if (event.key === "otelsys-room-dashboard-refresh") syncRoomDashboard();
  });
  // Full dashboard rendering is a low-frequency safety poll.
  // Cross-tab updates still refresh immediately through BroadcastChannel/storage.
  window.setInterval(syncRoomDashboard, 60000);
  document.addEventListener("visibilitychange", syncRoomDashboard);
} else {
  window.setInterval(syncHousekeeping, 15000);
  document.addEventListener("visibilitychange", syncHousekeeping);
}
