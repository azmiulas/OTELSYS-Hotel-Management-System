(() => {
  "use strict";

  const root = document.querySelector("[data-room-type-plan-list]");
  if (!root) return;

  const installStepper = input => {
    if (input.dataset.countStepperReady === "true") return;
    input.dataset.countStepperReady = "true";
    input.readOnly = true;
    input.inputMode = "numeric";

    const wrapper = document.createElement("span");
    wrapper.className = "reservation-count-stepper";
    const makeButton = (direction, symbol, label) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = direction < 0 ? "reservation-count-stepper-down" : "reservation-count-stepper-up";
      button.textContent = symbol;
      button.setAttribute("aria-label", label);
      button.addEventListener("click", () => {
        if (input.disabled) return;
        const min = Number(input.min || 0);
        const max = Number(input.max || 65535);
        const current = Number.parseInt(input.value, 10);
        const safeCurrent = Number.isFinite(current) ? current : min;
        input.value = String(Math.max(min, Math.min(max, safeCurrent + direction)));
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.dispatchEvent(new Event("change", { bubbles: true }));
        button.focus();
      });
      return button;
    };

    const fieldLabel = input.getAttribute("aria-label") || input.name;
    const down = makeButton(-1, "−", fieldLabel + " azalt");
    const up = makeButton(1, "+", fieldLabel + " artır");
    input.parentNode.insertBefore(wrapper, input);
    wrapper.append(down, input, up);
    const syncDisabled = () => {
      down.disabled = input.disabled;
      up.disabled = input.disabled;
    };
    syncDisabled();
    new MutationObserver(syncDisabled).observe(input, { attributes: true, attributeFilter: ["disabled"] });
  };

  const scan = () => {
    root.querySelectorAll(
      'input[data-room-type-plan-field="room_count"], input[data-room-type-plan-field="guest_count"]'
    ).forEach(installStepper);
  };

  scan();
  new MutationObserver(scan).observe(root, { childList: true, subtree: true });
})();
