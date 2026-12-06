const planPickers = [...document.querySelectorAll(".plan-picker")];

document.addEventListener("click", (event) => {
  const close = event.target.closest("[data-plan-picker-close]");
  for (const picker of planPickers) {
    if (close && picker.contains(close)) {
      picker.open = false;
      picker.querySelector("summary").focus();
    } else if (!picker.contains(event.target)) {
      picker.open = false;
    }
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const picker = planPickers.find((item) => item.open);
  if (!picker) return;
  event.preventDefault();
  picker.open = false;
  picker.querySelector("summary").focus();
});
