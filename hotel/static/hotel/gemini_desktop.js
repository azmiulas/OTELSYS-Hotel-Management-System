(() => {
  "use strict";
  const dialog=document.getElementById("otelsys-gemini-dialog");
  const opener=document.querySelector("[data-gemini-open]");
  if(!dialog||!opener) return;
  const closer=dialog.querySelector("[data-gemini-close]");
  const form=dialog.querySelector("[data-gemini-ask-form]");
  const input=dialog.querySelector("[data-gemini-ask-input]");
  const conversation=dialog.querySelector("[data-gemini-conversation]");
  const note=dialog.querySelector("[data-gemini-ask-note]");
  const csrf=(document.cookie.split("; ").find(v=>v.startsWith("csrftoken="))||"").slice(10);
  let reservationLookupState=null;
  const add=(role,value)=>{const el=document.createElement("div");el.className="gemini-beta-message "+role;el.textContent=value;conversation.appendChild(el);return el;};
  opener.addEventListener("click",()=>dialog.showModal());
  closer.addEventListener("click",()=>dialog.close());
  dialog.querySelectorAll("[data-gemini-quick-prompt]").forEach(card=>card.addEventListener("click",e=>{e.preventDefault();input.value=card.dataset.geminiQuickPrompt||"";input.focus();}));
  dialog.addEventListener("click",e=>{if(e.target===dialog)dialog.close();});
  form.addEventListener("submit",async e=>{
    e.preventDefault();const message=input.value.trim();if(!message)return;
    add("user",message);input.value="";note.hidden=false;note.textContent="Gemini yanıtı hazırlanıyor…";
    const send=form.querySelector("button");send.disabled=true;
    try{
      const controller=new AbortController();
      const timeoutId=setTimeout(()=>controller.abort(),12000);
      let response;
      try{
        response=await fetch(form.dataset.endpoint,{method:"POST",credentials:"same-origin",signal:controller.signal,headers:{"Content-Type":"application/json","X-CSRFToken":decodeURIComponent(csrf)},body:JSON.stringify({message,...(reservationLookupState?{reservation_lookup:reservationLookupState}:{})})});
      }finally{clearTimeout(timeoutId)}
      const data=await response.json();
      if(!response.ok||!data.ok)throw new Error(data.error||"Gemini yanıt veremedi.");
      const answer=add("assistant",data.answer);
      const checklistTitle="OTELSYS PROJE CHECKLIST";
      if(typeof data.answer==="string"&&data.answer.startsWith(checklistTitle+"\\n")){
        answer.classList.add("gemini-project-checklist");
        answer.replaceChildren();
        const heading=document.createElement("strong");
        heading.className="gemini-project-checklist-title";
        heading.textContent=checklistTitle;
        const body=document.createElement("div");
        body.className="gemini-project-checklist-body";
        body.textContent=data.answer.slice(checklistTitle.length).trimStart();
        answer.append(heading,body);
      }
      if(data.action&&typeof data.action.url==="string"&&data.action.url.startsWith("/")){
        const action=document.createElement("a");
        action.className="gemini-assistant-action";
        action.href=data.action.url;
        action.textContent=data.action.label||"Ekranı aç";
        answer.appendChild(document.createTextNode(" "));
        answer.appendChild(action);
      }
      reservationLookupState=data.mode==="reservation_lookup"?(data.lookup_state||null):null;
      if(Array.isArray(data.matches)&&data.matches.length){
        const list=document.createElement("div");list.className="gemini-beta-message assistant";
        const heading=document.createElement("strong");heading.textContent="En yakın isim eşleşmeleri";list.appendChild(heading);
        data.matches.forEach(item=>{
          const line=document.createElement("div");line.className="gemini-reservation-match";
          line.textContent=item.guest_name+" · Rez. No: "+item.reservation_id+" · "+item.check_in+" – "+item.check_out+" · Oda: "+item.room;
          list.appendChild(line);
        });
        conversation.appendChild(list);
      }
      note.hidden=true;
      requestAnimationFrame(()=>answer.scrollIntoView({block:"start",behavior:"smooth"}));
    }catch(err){note.textContent=err.name==="AbortError"?"Yanıt gecikti. Soruyu tekrar deneyin; OTELSYS kayıtları değişmedi.":(err.message||"Gemini bağlantısı kurulamadı.");}
    finally{send.disabled=false;}
  });
})();
