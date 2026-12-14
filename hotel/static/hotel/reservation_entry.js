(() => {
  const form = document.querySelector("[data-reservation-form]");
  if (!form) return;

  const switcher = form.querySelector("[data-mobile-switch]");
  const panels = [...form.querySelectorAll("[data-responsive-panel]")];
  const switchButtons = switcher ? [...switcher.querySelectorAll("[data-panel-target]")] : [];

  const setPanel = (name) => {
    if (window.matchMedia("(max-width: 760px)").matches) {
      panels.forEach((panel) => {
        const active = panel.dataset.responsivePanel === name;
        panel.classList.toggle("is-mobile-hidden", !active && name === "details");
        panel.classList.toggle("is-mobile-active", active && name === "options");
        if (panel.dataset.responsivePanel === "options") {
          panel.style.display = active ? "block" : "none";
        } else {
          panel.style.display = active ? "block" : "none";
        }
      });
    } else {
      panels.forEach((panel) => {
        panel.style.display = "";
        panel.classList.remove("is-mobile-hidden", "is-mobile-active");
      });
    }
    switchButtons.forEach((button) => {
      const active = button.dataset.panelTarget === name;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-selected", String(active));
    });
  };

  switchButtons.forEach((button) => {
    button.addEventListener("click", () => setPanel(button.dataset.panelTarget));
  });

  const media = window.matchMedia("(max-width: 760px)");
  const handleBreakpoint = () => {
    if (media.matches) {
      const selected = switchButtons.find((button) => button.classList.contains("is-active"));
      setPanel(selected?.dataset.panelTarget || "details");
    } else {
      panels.forEach((panel) => {
        panel.style.display = "";
        panel.classList.remove("is-mobile-hidden", "is-mobile-active");
      });
    }
  };
  media.addEventListener?.("change", handleBreakpoint);
  handleBreakpoint();

  const days = form.querySelector("[name=stay_days]");
  const arrival = form.querySelector("[name=check_in]");
  const departure = form.querySelector("[name=check_out]");
  const formatDate = (date) => [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0")
  ].join("-");

  const updateDeparture = () => {
    if (!arrival?.value || !days?.value || Number(days.value) < 1) return;
    const date = new Date(arrival.value + "T12:00:00");
    date.setDate(date.getDate() + Number(days.value));
    departure.value = formatDate(date);
  };
  const updateDays = () => {
    if (!arrival?.value || !departure?.value || !days) return;
    const start = new Date(arrival.value + "T12:00:00");
    const end = new Date(departure.value + "T12:00:00");
    days.value = Math.round((end - start) / 86400000);
  };

  days?.addEventListener("input", updateDeparture);
  arrival?.addEventListener("change", updateDeparture);
  departure?.addEventListener("change", updateDays);

  form.addEventListener("reset", () => {
    window.setTimeout(() => {
      updateDays();
      handleBreakpoint();
    }, 0);
  });
})();
