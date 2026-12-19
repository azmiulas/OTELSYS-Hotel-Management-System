(() => {
"use strict";
const isPaymentWindow = document.body.classList.contains("payment-window") || Boolean(document.querySelector(".payment-window"));
const selector = 'input[type="password"]' + (isPaymentWindow ? ',input[type="number"],input[inputmode="numeric"],input[inputmode="decimal"],input[data-numeric-keyboard]' : '');
const enhance = root => {
 const fields = [];
 if (root instanceof HTMLInputElement && root.matches(selector)) fields.push(root);
 root.querySelectorAll?.(selector).forEach(field => fields.push(field));
 for (const field of fields) {
  if (field.dataset.keyboardSwitcherReady === "1" || field.disabled || field.readOnly) continue;
  field.dataset.keyboardSwitcherReady = "1";
  const isPassword = field.type === "password";
  field.dataset.keyboardOriginalType = field.type;
  const step = field.getAttribute("step");
  const mode = field.getAttribute("inputmode") || (step && step !== "1" && step !== "any" ? "decimal" : "numeric");
  field.dataset.numericOriginalInputmode = isPassword ? (field.getAttribute("inputmode") || "text") : mode;
  if (!isPassword) field.setAttribute("inputmode", mode);
  const wrap = document.createElement("div");
  wrap.className = "otelsys-keyboard-field";
  field.parentNode.insertBefore(wrap, field);
  wrap.appendChild(field);
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "otelsys-keyboard-toggle";
  btn.textContent = "ABC";
  btn.setAttribute("aria-label", "Normal klavyeye geç");
  wrap.appendChild(btn);
  const setMode = normal => {
   let start = null, end = null;
   try { start = field.selectionStart; end = field.selectionEnd; } catch (_) {}
   if (!isPassword && field.dataset.keyboardOriginalType === "number") field.type = normal ? "text" : "number";
   field.setAttribute("inputmode", normal ? "text" : field.dataset.numericOriginalInputmode);
   btn.textContent = normal ? "123" : "ABC";
   btn.setAttribute("aria-label", normal ? "Numerik klavyeye geç" : "Normal klavyeye geç");
   field.dataset.keyboardMode = normal ? "text" : "numeric";
   field.focus({preventScroll:true});
   if (start !== null && end !== null) { try { field.setSelectionRange(start, end); } catch (_) {} }
  };
  btn.addEventListener("pointerdown", event => event.preventDefault());
  btn.addEventListener("click", () => setMode(field.dataset.keyboardMode !== "text"));
  field.dataset.keyboardMode = isPassword ? "text" : "numeric";
 }
};
enhance(document);
new MutationObserver(records => records.forEach(record => record.addedNodes.forEach(node => {
 if (node.nodeType === 1) enhance(node);
}))).observe(document.documentElement, {childList:true, subtree:true});
})();