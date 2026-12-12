(() => {
  "use strict";
  const form = document.querySelector("[data-reservation-form]");
  if (!form) return;

  const language = (document.documentElement.lang || "tr").toLowerCase();
  const upper = (value) => value.toLocaleUpperCase(language);

  const isFreeTextException = (field) => {
    if (!field) return false;
    if (field.tagName === "TEXTAREA") return true;
    const name = (field.name || "").toLowerCase();
    const marker = (field.getAttribute("aria-label") || "").toLowerCase();
    return /description|reservation_description|ota_guest_note|(^|_)note(s)?($|_)/.test(name)
      || /açıklama|aciklama|notlar?/.test(marker)
      || field.closest('[data-reservation-panel="notes"], [data-reservation-panel="descriptions"]') !== null;
  };

  const normalize = (field) => {
    if (!(field instanceof HTMLInputElement) && !(field instanceof HTMLTextAreaElement)) return;
    if (field.disabled || field.readOnly || isFreeTextException(field)) return;
    if (!["text", "search", "tel", "url"].includes(field.type)) return;
    const start = field.selectionStart;
    const end = field.selectionEnd;
    const next = upper(field.value);
    if (next === field.value) return;
    field.value = next;
    if (document.activeElement === field && start !== null && end !== null) {
      try { field.setSelectionRange(start, end); } catch (_) {}
    }
  };

  const prepare = (root) => {
    if (root.matches?.('input[type="text"], input[type="search"], input[type="tel"], input[type="url"]')) {
      normalize(root);
      root.addEventListener("input", () => normalize(root));
      root.addEventListener("change", () => normalize(root));
    }
    root.querySelectorAll?.('input[type="text"], input[type="search"], input[type="tel"], input[type="url"]').forEach((field) => {
      normalize(field);
      field.addEventListener("input", () => normalize(field));
      field.addEventListener("change", () => normalize(field));
    });
  };

  prepare(form);
  new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) if (node.nodeType === 1) prepare(node);
    }
  }).observe(form, {childList: true, subtree: true});

  form.addEventListener("submit", () => {
    form.querySelectorAll('input[type="text"], input[type="search"], input[type="tel"], input[type="url"]').forEach(normalize);
  }, true);
})();