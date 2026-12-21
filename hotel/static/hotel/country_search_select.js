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
const options=Array.from(select.options).filter(o=>o.value!=="");
const iso3ByIso2=Object.fromEntries("AD:AND AE:ARE AF:AFG AG:ATG AI:AIA AL:ALB AM:ARM AO:AGO AQ:ATA AR:ARG AS:ASM AT:AUT AU:AUS AW:ABW AX:ALA AZ:AZE BA:BIH BB:BRB BD:BGD BE:BEL BF:BFA BG:BGR BH:BHR BI:BDI BJ:BEN BL:BLM BM:BMU BN:BRN BO:BOL BQ:BES BR:BRA BS:BHS BT:BTN BV:BVT BW:BWA BY:BLR BZ:BLZ CA:CAN CC:CCK CD:COD CF:CAF CG:COG CH:CHE CI:CIV CK:COK CL:CHL CM:CMR CN:CHN CO:COL CR:CRI CU:CUB CV:CPV CW:CUW CX:CXR CY:CYP CZ:CZE DE:DEU DJ:DJI DK:DNK DM:DMA DO:DOM DZ:DZA EC:ECU EE:EST EG:EGY EH:ESH ER:ERI ES:ESP ET:ETH FI:FIN FJ:FJI FK:FLK FM:FSM FO:FRO FR:FRA GA:GAB GB:GBR GD:GRD GE:GEO GF:GUF GG:GGY GH:GHA GI:GIB GL:GRL GM:GMB GN:GIN GP:GLP GQ:GNQ GR:GRC GS:SGS GT:GTM GU:GUM GW:GNB GY:GUY HK:HKG HM:HMD HN:HND HR:HRV HT:HTI HU:HUN ID:IDN IE:IRL IL:ISR IM:IMN IN:IND IO:IOT IQ:IRQ IR:IRN IS:ISL IT:ITA JE:JEY JM:JAM JO:JOR JP:JPN KE:KEN KG:KGZ KH:KHM KI:KIR KM:COM KN:KNA KP:PRK KR:KOR KW:KWT KY:CYM KZ:KAZ LA:LAO LB:LBN LC:LCA LI:LIE LK:LKA LR:LBR LS:LSO LT:LTU LU:LUX LV:LVA LY:LBY MA:MAR MC:MCO MD:MDA ME:MNE MF:MAF MG:MDG MH:MHL MK:MKD ML:MLI MM:MMR MN:MNG MO:MAC MP:MNP MQ:MTQ MR:MRT MS:MSR MT:MLT MU:MUS MV:MDV MW:MWI MX:MEX MY:MYS MZ:MOZ NA:NAM NC:NCL NE:NER NF:NFK NG:NGA NI:NIC NL:NLD NO:NOR NP:NPL NR:NRU NU:NIU NZ:NZL OM:OMN PA:PAN PE:PER PF:PYF PG:PNG PH:PHL PK:PAK PL:POL PM:SPM PN:PCN PR:PRI PS:PSE PT:PRT PW:PLW PY:PRY QA:QAT RE:REU RO:ROU RS:SRB RU:RUS RW:RWA SA:SAU SB:SLB SC:SYC SD:SDN SE:SWE SG:SGP SH:SHN SI:SVN SJ:SJM SK:SVK SL:SLE SM:SMR SN:SEN SO:SOM SR:SUR SS:SSD ST:STP SV:SLV SX:SXM SY:SYR SZ:SWZ TC:TCA TD:TCD TF:ATF TG:TGO TH:THA TJ:TJK TK:TKL TL:TLS TM:TKM TN:TUN TO:TON TR:TUR TT:TTO TV:TUV TW:TWN TZ:TZA UA:UKR UG:UGA UM:UMI US:USA UY:URY UZ:UZB VA:VAT VC:VCT VE:VEN VG:VGB VI:VIR VN:VNM VU:VUT WF:WLF WS:WSM YE:YEM YT:MYT ZA:ZAF ZM:ZMB ZW:ZWE".split(/\\s+/).map(pair=>pair.split(":")));
const activeIso3=o=>String(o.value||"").trim().toUpperCase();
const aliases={
  GBR:["GBR","GB","UK","ENG","ENGLAND","UNITED KINGDOM","GREAT BRITAIN"],
  USA:["USA","US","AMERICA","UNITED STATES","UNITED STATES OF AMERICA"],
  DEU:["DEU","DE","GER","GERMANY"],
  TUR:["TUR","TR","TURKEY"],
  BEL:["BEL","BE","BELGIUM"],
  IND:["IND","IN","INE","INDIA"],
  IDN:["IDN","ID","INDONESIA"],
  FRA:["FRA","FR","FRANCE"]
};
const englishNames={
  GBR:"United Kingdom",USA:"United States",DEU:"Germany",TUR:"Turkey",
  BEL:"Belgium",IND:"India",IDN:"Indonesia",FRA:"France"
};
options.forEach(o=>{const code=String(o.value||"").trim().toUpperCase();if(englishNames[code])o.textContent=code+" — "+englishNames[code];});
const searchAliases=o=>aliases[String(o.value||"").trim().toUpperCase()]||[];
let active=-1,shown=[];
const selected=()=>select.selectedOptions[0];
const setDisplay=()=>{const o=selected();input.value=o&&o.value?o.textContent.trim():"";};
const close=()=>{menu.hidden=true;input.setAttribute("aria-expanded","false");};
const choose=o=>{select.value=o.value;select.dispatchEvent(new Event("input",{bubbles:true}));select.dispatchEvent(new Event("change",{bubbles:true}));setDisplay();close();};
const render=()=>{const q=norm(input.value);shown=options.filter(o=>norm(o.textContent).includes(q)||norm(o.value).includes(q)||norm(activeIso3(o)).includes(q)||searchAliases(o).some(alias=>norm(alias).includes(q)));menu.replaceChildren();active=-1;if(!shown.length){const empty=document.createElement("div");empty.className="otelsys-country-picker-empty";empty.textContent="Eşleşen ülke bulunamadı";menu.append(empty);return;}shown.forEach(o=>{const b=document.createElement("button");b.type="button";b.className="otelsys-country-picker-option";b.setAttribute("role","option");b.setAttribute("aria-selected",o.value===select.value?"true":"false");b.textContent=o.textContent.trim();b.addEventListener("mousedown",e=>e.preventDefault());b.addEventListener("click",()=>choose(o));menu.append(b);});};
const open=()=>{render();menu.hidden=false;input.setAttribute("aria-expanded","true");};
input.addEventListener("focus",()=>{input.value="";open();});input.addEventListener("click",()=>{if(menu.hidden)open();});input.addEventListener("input",()=>{if(menu.hidden)open();else render();});
input.addEventListener("keydown",e=>{if(e.key==="Escape"){close();setDisplay();return;}if(e.key==="ArrowDown"||e.key==="ArrowUp"){if(menu.hidden)open();e.preventDefault();active=Math.max(0,Math.min(shown.length-1,active+(e.key==="ArrowDown"?1:-1)));menu.querySelectorAll(".otelsys-country-picker-option").forEach((n,i)=>{n.setAttribute("aria-selected",i===active?"true":"false");if(i===active)n.scrollIntoView({block:"nearest"});});}else if(e.key==="Enter"&&!menu.hidden&&shown.length){e.preventDefault();choose(shown[active>=0?active:0]);}});
document.addEventListener("mousedown",e=>{if(!wrap.contains(e.target)){close();setDisplay();}});
select.classList.add("otelsys-country-native");select.tabIndex=-1;select.insertAdjacentElement("afterend",wrap);wrap.append(input,menu);select.addEventListener("change",setDisplay);setDisplay();
});
})();