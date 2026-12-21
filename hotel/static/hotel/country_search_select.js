(() => {
"use strict";
const selector='select[name*="country" i],select[name*="nationality" i],select[id*="country" i],select[id*="nationality" i]';
const style=document.createElement("style");
style.textContent=".otelsys-country-picker{position:relative;display:block;width:100%;min-width:0}.otelsys-country-picker-input{box-sizing:border-box;width:100%;min-height:36px;padding:7px 34px 7px 10px;border:1px solid #aebdce;border-radius:6px;background:#fff;color:#24364b;font:inherit}.otelsys-country-picker-input::placeholder{color:#78899d}.otelsys-country-picker-input:focus{outline:2px solid #80b5e8;outline-offset:1px}.otelsys-country-picker-menu{position:absolute;z-index:10050;top:calc(100% + 4px);left:0;right:0;max-height:260px;overflow:auto;padding:4px;border:1px solid #bdcada;border-radius:8px;background:#fff;box-shadow:0 8px 24px #203b5926}.otelsys-country-picker-menu[hidden]{display:none}.otelsys-country-picker-option{display:block;width:100%;padding:8px 10px;border:0;border-radius:5px;background:#fff;color:#24364b;text-align:left;font:inherit;cursor:pointer}.otelsys-country-picker-option:hover,.otelsys-country-picker-option[aria-selected=true]{background:#eaf3fc}.otelsys-country-picker-empty{padding:10px;color:#718096}.otelsys-country-native{position:absolute!important;width:1px!important;height:1px!important;overflow:hidden!important;clip:rect(0,0,0,0)!important;white-space:nowrap!important}@media(max-width:640px){.otelsys-country-picker-menu{position:fixed;left:12px;right:12px;top:auto;bottom:12px;max-height:min(65vh,440px);border-radius:12px;padding:8px;box-shadow:0 12px 40px #10253d55}.otelsys-country-picker-option{padding:12px}}";
document.head.append(style);
const norm=v=>String(v||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLocaleLowerCase("tr-TR").trim();
document.querySelectorAll(selector).forEach(select=>{
if(select.dataset.otelsysCountryReady||!select.options.length)return;
select.dataset.otelsysCountryReady="1";
const wrap=document.createElement("div");wrap.className="otelsys-country-picker";
const input=document.createElement("input");input.type="text";input.className="otelsys-country-picker-input";input.placeholder="Ülke adı yazın veya seçin";input.autocomplete="off";input.setAttribute("role","combobox");input.setAttribute("aria-autocomplete","list");input.setAttribute("aria-expanded","false");
const menu=document.createElement("div");menu.className="otelsys-country-picker-menu";menu.setAttribute("role","listbox");menu.hidden=true;
const options=Array.from(select.options).filter(o=>o.value!=="");let active=-1,shown=[];
const selected=()=>select.selectedOptions[0];
const setDisplay=()=>{const o=selected();input.value=o&&o.value?o.textContent.trim():"";};
const close=()=>{menu.hidden=true;input.setAttribute("aria-expanded","false");};
const choose=o=>{select.value=o.value;select.dispatchEvent(new Event("input",{bubbles:true}));select.dispatchEvent(new Event("change",{bubbles:true}));setDisplay();close();};
const render=()=>{const q=norm(input.value);shown=options.filter(o=>norm(o.textContent).includes(q)||norm(o.value).includes(q));menu.replaceChildren();active=-1;if(!shown.length){const empty=document.createElement("div");empty.className="otelsys-country-picker-empty";empty.textContent="Eşleşen ülke bulunamadı";menu.append(empty);return;}shown.forEach(o=>{const b=document.createElement("button");b.type="button";b.className="otelsys-country-picker-option";b.setAttribute("role","option");b.setAttribute("aria-selected",o.value===select.value?"true":"false");b.textContent=o.textContent.trim();b.addEventListener("mousedown",e=>e.preventDefault());b.addEventListener("click",()=>choose(o));menu.append(b);});};
const open=()=>{render();menu.hidden=false;input.setAttribute("aria-expanded","true");};
input.addEventListener("focus",()=>{input.value="";open();});input.addEventListener("click",()=>{if(menu.hidden)open();});input.addEventListener("input",()=>{if(menu.hidden)open();else render();});
input.addEventListener("keydown",e=>{if(e.key==="Escape"){close();setDisplay();return;}if(e.key==="ArrowDown"||e.key==="ArrowUp"){if(menu.hidden)open();e.preventDefault();active=Math.max(0,Math.min(shown.length-1,active+(e.key==="ArrowDown"?1:-1)));menu.querySelectorAll(".otelsys-country-picker-option").forEach((n,i)=>{n.setAttribute("aria-selected",i===active?"true":"false");if(i===active)n.scrollIntoView({block:"nearest"});});}else if(e.key==="Enter"&&!menu.hidden&&shown.length){e.preventDefault();choose(shown[active>=0?active:0]);}});
document.addEventListener("mousedown",e=>{if(!wrap.contains(e.target)){close();setDisplay();}});
select.classList.add("otelsys-country-native");select.tabIndex=-1;select.insertAdjacentElement("afterend",wrap);wrap.append(input,menu);select.addEventListener("change",setDisplay);setDisplay();
});
})();