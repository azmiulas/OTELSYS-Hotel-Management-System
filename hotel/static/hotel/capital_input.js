(() => {
  "use strict";
  const locale = (document.documentElement.lang || "en").toLowerCase().startsWith("tr") ? "tr-TR" : "en-US";
  const excluded = (el) => /note|notes|notu|aciklama|description|remarks/i.test(
    [el.name, el.id, el.getAttribute("aria-label"), el.closest("label")?.textContent].join(" ")
  );
  const shouldUppercase = (el) => {
    if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) return false;
    if (el.disabled || el.readOnly || excluded(el)) return false;
    // Email addresses must retain their original lowercase/mixed-case form.
    if (el instanceof HTMLInputElement && (el.type === "email" || /(^|[_-])email($|[_-])/i.test(el.name))) return false;
    if (el instanceof HTMLInputElement && /^(hidden|checkbox|radio|file|submit|button|reset|password)$/i.test(el.type)) return false;
    return true;
  };
  const convert = (el) => {
    if (!shouldUppercase(el)) return;
    const start = el.selectionStart, end = el.selectionEnd;
    const upper = el.value.toLocaleUpperCase(locale);
    if (upper === el.value) return;
    el.value = upper;
    if (start !== null && end !== null) {
      const before = el.value.slice(0, start).length;
      el.setSelectionRange(before, Math.min(el.value.length, end));
    }
  };
  document.querySelectorAll("input, textarea").forEach(convert);
  document.addEventListener("input", (event) => convert(event.target), true);
  document.addEventListener("change", (event) => convert(event.target), true);
  document.addEventListener("focusout", (event) => convert(event.target), true);
  document.addEventListener("submit", (event) => {
    event.target.querySelectorAll?.("input, textarea").forEach(convert);
  }, true);
  new MutationObserver((records) => {
    for (const record of records) for (const node of record.addedNodes) {
      if (node.nodeType === 1) {
        if (node.matches?.("input, textarea")) convert(node);
        node.querySelectorAll?.("input, textarea").forEach(convert);
      }
    }
  }).observe(document.documentElement, { childList: true, subtree: true });
})();