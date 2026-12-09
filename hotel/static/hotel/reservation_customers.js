const guestEditStatus = document.querySelector("[data-guest-edit-status]");
const guestCsrfToken = document.querySelector('[data-reservation-form] input[name="csrfmiddlewaretoken"]').value;
const guestRemoveForm = document.querySelector("[data-guest-remove-form]");

document.querySelectorAll("[data-guest-remove]").forEach((button) => {
  button.addEventListener("click", () => {
    guestRemoveForm.action = button.dataset.url;
    guestRemoveForm.requestSubmit();
  });
});

document.querySelectorAll("[data-guest-field]").forEach((input) => {
  let savedValue = input.value;
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      input.blur();
    }
  });
  input.addEventListener("blur", async () => {
    const value = input.value.trim();
    if (value === savedValue) {
      input.value = savedValue;
      return;
    }
    input.disabled = true;
    guestEditStatus.hidden = true;
    try {
      const body = new URLSearchParams({
        field: input.dataset.guestField, value, expected: savedValue,
      });
      const response = await fetch(input.closest("[data-guest-edit-row]").dataset.updateUrl, {
        method: "POST",
        headers: {"X-CSRFToken": guestCsrfToken, "Content-Type": "application/x-www-form-urlencoded"},
        body,
      });
      if (!response.headers.get("content-type")?.includes("application/json")) {
        throw new Error(guestEditStatus.dataset.error);
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || guestEditStatus.dataset.error);
      savedValue = result.value;
      input.value = savedValue;
    } catch (error) {
      input.value = savedValue;
      guestEditStatus.textContent = error instanceof TypeError ? guestEditStatus.dataset.error : error.message;
      guestEditStatus.hidden = false;
    } finally {
      input.disabled = false;
    }
  });
});
