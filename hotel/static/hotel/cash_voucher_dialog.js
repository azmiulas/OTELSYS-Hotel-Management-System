(() => {
 const dialog=document.querySelector("[data-cash-voucher-dialog]");
 if(!dialog)return;
 const close=()=>{if(dialog.open)dialog.close()};
 document.querySelector("[data-cash-new-voucher-open]")?.addEventListener("click",()=>{if(!dialog.open)dialog.showModal()});
 dialog.querySelectorAll("[data-cash-voucher-close]").forEach(b=>b.addEventListener("click",close));
 dialog.addEventListener("click",e=>{if(e.target===dialog)close()});
 document.addEventListener("keydown",e=>{if(e.key==="Escape"&&dialog.open)close()});
})();