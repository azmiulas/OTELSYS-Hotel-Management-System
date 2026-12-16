(() => {
 const dialog=document.querySelector("[data-cash-voucher-dialog]");
 if(!dialog)return;
 const form=dialog.querySelector("#cash-voucher-form");
 const close=()=>{if(dialog.open)dialog.close()};
 document.querySelector("[data-cash-new-voucher-open]")?.addEventListener("click",()=>{if(!dialog.open)dialog.showModal()});
 dialog.querySelectorAll("[data-cash-voucher-close]").forEach(b=>b.addEventListener("click",close));
 dialog.addEventListener("click",e=>{if(e.target===dialog)close()});
 dialog.querySelector("[data-cash-voucher-new]")?.addEventListener("click",()=>{form.reset();form.elements.business_date.value=document.querySelector('[name="date"]')?.value||form.elements.business_date.value});
 dialog.querySelector("[data-cash-voucher-reset]")?.addEventListener("click",()=>form.reset());
 const currency=form.querySelector("[data-cash-voucher-currency]");
 const rate=form.querySelector("[data-cash-voucher-rate]");
 const syncRate=()=>{if(currency.value==="TRY"){rate.value="1";rate.readOnly=true}else{rate.readOnly=false}};
 currency.addEventListener("change",syncRate);syncRate();
 if(new URLSearchParams(location.search).get("voucher")==="1")dialog.showModal();
 document.addEventListener("keydown",e=>{if(e.key==="Escape"&&dialog.open)close()});
})();