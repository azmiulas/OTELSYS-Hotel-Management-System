const walkInForm = document.querySelector("[data-walk-in-form]");

if (walkInForm) {
  const guestCountInput = walkInForm.querySelector(".entry-guest_count input");
  const guestList = walkInForm.querySelector("[data-walk-in-guest-list]");
  const guestTemplate = walkInForm.querySelector("[data-walk-in-guest-template]");
  const guestTotal = walkInForm.querySelector("[data-walk-in-guest-total]");

  function syncWalkInGuestCards() {
    if (!guestCountInput || !guestList || !guestTemplate) return;
    const parsed = Number.parseInt(guestCountInput.value, 10);
    const count = Number.isFinite(parsed) ? Math.min(50, Math.max(1, parsed)) : 1;
    guestCountInput.value = String(count);

    while (guestList.children.length > count) guestList.lastElementChild.remove();
    while (guestList.children.length < count) {
      const number = guestList.children.length + 1;
      const fragment = guestTemplate.content.cloneNode(true);
      const card = fragment.querySelector(".walk-in-guest-card");
      card.querySelector("h3").textContent = card.querySelector("h3").textContent.replace("__number__", number);
      guestList.appendChild(fragment);
    }
    [...guestList.children].forEach((card, index) => {
      const heading = card.querySelector("h3");
      heading.textContent = heading.textContent.replace(/\\d+$/, String(index + 1));
    });
    if (guestTotal) guestTotal.textContent = count + " kişi";
  }

  guestCountInput?.addEventListener("input", syncWalkInGuestCards);
  guestCountInput?.addEventListener("change", syncWalkInGuestCards);
  syncWalkInGuestCards();

  if (walkInForm.hasAttribute("data-modal")) {
    walkInForm.addEventListener("submit", () => window.parent.postMessage("reservation-submitting", window.location.origin));
    walkInForm.querySelectorAll("[data-walk-in-close]").forEach((link) => {
      link.addEventListener("click", (event) => {
        event.preventDefault();
        window.parent.postMessage("walk-in-close", window.location.origin);
      });
    });
  }
}
