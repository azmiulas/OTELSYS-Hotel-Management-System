(() => {
"use strict";
const enhance=(root)=>{
 const fields=[];
 if(root instanceof HTMLInputElement&&root.type==="number")fields.push(root);
 root.querySelectorAll?.('input[type="number"]').forEach(f=>fields.push(f));
 for(const field of fields){
  if(field.dataset.keyboardSwitcherReady==="1")continue;
  field.dataset.keyboardSwitcherReady="1";
  const step=field.getAttribute("step"),fractional=step&&step!=="1"&&step!=="any";
  field.dataset.numericOriginalInputmode=fractional?"decimal":"numeric";
  field.setAttribute("inputmode",field.dataset.numericOriginalInputmode);
  const wrap=document.createElement("div");wrap.className="otelsys-keyboard-field";
  field.parentNode.insertBefore(wrap,field);wrap.appendChild(field);
  const btn=document.createElement("button");btn.type="button";btn.className="otelsys-keyboard-toggle";
  btn.textContent="ABC";btn.setAttribute("aria-label","Normal klavyeye geç");wrap.appendChild(btn);
  const mode=(normal)=>{
   const start=field.selectionStart,end=field.selectionEnd;
   field.type=normal?"text":"number";
   field.setAttribute("inputmode",normal?"text":field.dataset.numericOriginalInputmode);
   btn.textContent=normal?"123":"ABC";
   btn.setAttribute("aria-label",normal?"Numerik klavyeye geç":"Normal klavyeye geç");
   field.dataset.keyboardMode=normal?"text":"numeric";
   field.focus({preventScroll:true});
   if(normal&&start!==null&&end!==null){try{field.setSelectionRange(start,end)}catch(e){}}
  };
  btn.addEventListener("pointerdown",e=>e.preventDefault());
  btn.addEventListener("click",()=>mode(field.dataset.keyboardMode!=="text"));
  field.dataset.keyboardMode="numeric";
 }
};
enhance(document);
new MutationObserver(records=>records.forEach(r=>r.addedNodes.forEach(n=>{if(n.nodeType===1)enhance(n)}))).observe(document.documentElement,{childList:true,subtree:true});
})();