{
  const key = "otelsys-room-theme";
  const root = document.documentElement;
  let storageError = false;

  try {
    if (localStorage.getItem(key) === "dark") root.dataset.roomTheme = "dark";
  } catch (error) {
    storageError = true;
    console.error("Room theme preference could not be read:", error);
  }

  document.addEventListener("DOMContentLoaded", () => {
    const button = document.querySelector("[data-room-theme-toggle]");
    const warning = document.querySelector("[data-room-theme-error]");
    const updateButton = () => {
      button.setAttribute("aria-pressed", String(root.dataset.roomTheme === "dark"));
      warning.hidden = !storageError;
    };

    updateButton();
    button.addEventListener("click", () => {
      const dark = root.dataset.roomTheme !== "dark";
      if (dark) root.dataset.roomTheme = "dark";
      else delete root.dataset.roomTheme;
      try {
        localStorage.setItem(key, dark ? "dark" : "light");
        storageError = false;
      } catch (error) {
        storageError = true;
        console.error("Room theme preference could not be saved:", error);
      }
      updateButton();
    });
  });
}
