const reservationTotalForm = document.querySelector("[data-reservation-form]");
const roomTotal = reservationTotalForm?.querySelector("[data-room-total]");

if (reservationTotalForm && roomTotal) {
  const { check_in: checkIn, check_out: checkOut, price, currency, room_count: roomCount } =
    reservationTotalForm.elements;

  const updateRoomTotal = () => {
    const start = Date.parse(`${checkIn.value}T00:00:00Z`);
    const end = Date.parse(`${checkOut.value}T00:00:00Z`);
    const nights = (end - start) / 86400000;
    const nightlyPrice = Number(price.value);
    const rooms = Number(roomCount.value);

    if (!Number.isFinite(nights) || nights <= 0 || !Number.isFinite(nightlyPrice) ||
        nightlyPrice <= 0 || !Number.isInteger(rooms) || rooms <= 0) {
      roomTotal.textContent = "";
      return;
    }

    const amount = new Intl.NumberFormat(document.documentElement.lang || "tr-TR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(nightlyPrice * nights * rooms);
    roomTotal.textContent = `${amount} ${currency.value}`;
  };

  for (const field of [checkIn, checkOut, price, currency, roomCount]) {
    field.addEventListener("input", updateRoomTotal);
    field.addEventListener("change", updateRoomTotal);
  }
  updateRoomTotal();
}
