(() => {
 const dialog=document.querySelector("[data-cash-voucher-dialog]");
 if(!dialog)return;
 const form=dialog.querySelector("#cash-voucher-form");
 const close=()=>{if(dialog.open)dialog.close()};
 document.querySelector("[data-cash-new-voucher-open]")?.addEventListener("click",()=>{if(!dialog.open)dialog.showModal()});
 dialog.querySelectorAll("[data-cash-voucher-close]").forEach(b=>b.addEventListener("click",close));
 dialog.addEventListener("click",e=>{if(e.target===dialog)close()});
 dialog.querySelector("[data-cash-voucher-new]")?.addEventListener("click",()=>{form.reset();form.elements.business_date.value=document.querySelector('[name="date"]')?.value||form.elements.business_date.value;dialog.querySelector("[data-cash-voucher-title]").textContent="KASA HAREKET EKRANI";dialog.querySelector("[data-cash-voucher-total]").value="0,00 TL"});
 dialog.querySelector("[data-cash-voucher-reset]")?.addEventListener("click",()=>{form.reset();dialog.querySelector("[data-cash-voucher-total]").value="0,00 TL"});
 const currency=form.querySelector("[data-cash-voucher-currency]");
 const rate=form.querySelector("[data-cash-voucher-rate]");
 const amount=form.querySelector('[name="amount"]');
 const operation=form.querySelector("[data-cash-operation-type]");
 const title=dialog.querySelector("[data-cash-voucher-title]");
 const total=dialog.querySelector("[data-cash-voucher-total]");
 const syncRate=()=>{if(currency.value==="TRY"){rate.value="1";rate.readOnly=true}else{rate.readOnly=false}syncTotal()};
 const syncTotal=()=>{const value=(Number(amount.value)||0)*(Number(rate.value)||0);total.value=value.toLocaleString("tr-TR",{minimumFractionDigits:2,maximumFractionDigits:2})+" TL"};
 currency.addEventListener("change",syncRate);rate.addEventListener("input",syncTotal);amount.addEventListener("input",syncTotal);syncRate();
 const openExchange=(kind)=>{
   form.reset();
   form.elements.business_date.value=document.querySelector('[name="date"]')?.value||form.elements.business_date.value;
   operation.value=kind==="buy"?"exchange_buy":"exchange_sell";
   form.elements.direction.value=kind==="buy"?"out":"in";
   title.textContent=kind==="buy"?"DÖVİZ ALIŞ":"DÖVİZ SATIŞ";
   currency.value="EUR";rate.value="1.000000";amount.value="";
   syncRate();
   if(!dialog.open)dialog.showModal();
 };
 document.querySelectorAll("[data-cash-fx-open]").forEach(button=>button.addEventListener("click",()=>openExchange(button.dataset.cashFxOpen)));
 document.querySelector("[data-cash-new-voucher-open]")?.addEventListener("click",()=>{
   operation.value="cash";title.textContent="KASA HAREKET EKRANI";syncRate();
 });
 if(new URLSearchParams(location.search).get("voucher")==="1")dialog.showModal();
 document.addEventListener("keydown",e=>{if(e.key==="Escape"&&dialog.open)close()});
})();