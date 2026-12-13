(() => {
  const key = "otelsys-room-theme";
  const root = document.documentElement;
  let storageError = false;
  let currentTheme = "light";

  // These operational screens must stay light even when the global preference is dark.
  const isLightOnlyPage = (doc = document) => Boolean(doc.body?.matches("body.reservation-list-view, body.reservation-plan-view, body.reservation-day-view, body.room-block-view"));

  const readTheme = () => {
    try {
      currentTheme = localStorage.getItem(key) === "dark" ? "dark" : "light";
    } catch (error) {
      storageError = true;
      console.error("OTELSYS theme preference could not be read:", error);
    }
    return currentTheme;
  };

  const syncFrame = (frame) => {
    try {
      const frameRoot = frame.contentDocument?.documentElement;
      if (!frameRoot) return;
      if (currentTheme === "dark" && !isLightOnlyPage(frame.contentDocument)) frameRoot.dataset.roomTheme = "dark";
      else delete frameRoot.dataset.roomTheme;
      frame.contentDocument.querySelectorAll("iframe").forEach(syncFrame);
    } catch (error) {
      // Cross-origin frames are intentionally left isolated.
    }
  };

  const syncFrames = () => {
    document.querySelectorAll("iframe").forEach(syncFrame);
  };

  const updateButton = () => {
    const button = document.querySelector("[data-room-theme-toggle]");
    const warning = document.querySelector("[data-room-theme-error]");
    if (button) {
      button.setAttribute("aria-pressed", String(currentTheme === "dark"));
      button.setAttribute("aria-label", currentTheme === "dark" ? "Açık moda geç" : "Koyu moda geç");
      button.title = currentTheme === "dark" ? "Açık moda geç" : "Koyu moda geç";
    }
    if (warning) warning.hidden = !storageError;
  };

  const applyTheme = (theme, persist = false) => {
    currentTheme = theme === "dark" ? "dark" : "light";
    if (currentTheme === "dark" && !isLightOnlyPage()) root.dataset.roomTheme = "dark";
    else delete root.dataset.roomTheme;

    if (persist) {
      try {
        localStorage.setItem(key, currentTheme);
        storageError = false;
      } catch (error) {
        storageError = true;
        console.error("OTELSYS theme preference could not be saved:", error);
      }
    }
    updateButton();
    syncFrames();
  };

  applyTheme(readTheme());

  document.addEventListener("DOMContentLoaded", () => {
    updateButton();
    const button = document.querySelector("[data-room-theme-toggle]");
    button?.addEventListener("click", () => {
      applyTheme(currentTheme === "dark" ? "light" : "dark", true);
    });

    document.querySelectorAll("iframe").forEach(frame => {
      frame.addEventListener("load", () => syncFrame(frame));
      syncFrame(frame);
    });

    // Catch popup iframes created after the page has loaded.
    const observer = new MutationObserver(records => {
      for (const record of records) {
        for (const node of record.addedNodes) {
          if (node.nodeType !== 1) continue;
          if (node.matches?.("iframe")) {
            node.addEventListener("load", () => syncFrame(node));
            syncFrame(node);
          }
          node.querySelectorAll?.("iframe").forEach(frame => {
            frame.addEventListener("load", () => syncFrame(frame));
            syncFrame(frame);
          });
        }
      }
    });
    observer.observe(document.documentElement, { childList: true, subtree: true });
  });

  window.addEventListener("storage", event => {
    if (event.key === key) applyTheme(event.newValue === "dark" ? "dark" : "light");
  });
})();