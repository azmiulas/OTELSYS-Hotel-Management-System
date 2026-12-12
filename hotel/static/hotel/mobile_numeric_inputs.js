(() => {
  "use strict";

  const setNumericKeyboard = (root) => {
    const fields = [];
    if (root instanceof HTMLInputElement && root.type === "number") fields.push(root);
    root.querySelectorAll?.('input[type="number"]').forEach((field) => fields.push(field));

    for (const field of fields) {
      const step = field.getAttribute("step");
      const fractional = step && step !== "1" && step !== "any";
      field.setAttribute("inputmode", fractional ? "decimal" : "numeric");
      field.setAttribute("pattern", fractional ? "[0-9]*[.,]?[0-9]*" : "[0-9]*");
    }
  };

  setNumericKeyboard(document);
  new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        if (node.nodeType === 1) setNumericKeyboard(node);
      }
    }
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
