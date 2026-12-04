const statusContainer = document.querySelector("[data-housekeeping-sync]");
const syncError = document.querySelector("[data-status-sync-error]");
let syncing = false;

function updateRoomCard(room) {
  const wrap = document.querySelector(`.room-card-wrap[data-room-id="${room.id}"]`);
  if (!wrap) return;
  const card = wrap.querySelector(".room-card");
  card.classList.toggle("dirty", room.status === "dirty");
  card.classList.toggle("dnd", room.status === "dnd");
  const info = wrap.querySelector("[data-housekeeping-info]");
  if (info) info.textContent = `Temizlik: ${room.label}`;

  const checkout = wrap.dataset.checkout;
  let dates = card.querySelector(".room-dates");
  const text = checkout
    ? `${checkout} çıkış${room.status === "clean" ? "" : ` · ${room.label}`}`
    : room.status === "clean" ? "" : room.label;
  if (text) {
    if (!dates) {
      dates = document.createElement("div");
      dates.className = "room-dates";
      card.appendChild(dates);
    }
    dates.textContent = text;
  } else if (dates) {
    dates.remove();
  }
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
    syncError.hidden = true;
    syncError.textContent = "";
  } catch (error) {
    syncError.textContent = "Oda durumları güncellenemedi; bağlantınızı kontrol edin veya sayfayı yenileyin.";
    syncError.hidden = false;
  } finally {
    syncing = false;
  }
}

window.setInterval(syncHousekeeping, 15000);
document.addEventListener("visibilitychange", syncHousekeeping);
