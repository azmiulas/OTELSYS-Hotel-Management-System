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
  const roomStatusIcons={
    bed:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 18v-7m0 4h18v3M5 15V9a2 2 0 0 1 2-2h3a3 3 0 0 1 3 3v5M13 12h5a3 3 0 0 1 3 3v3M3 20v-2m18 2v-2"/></svg>',
    calendar:'<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18M8 14h2m4 0h2m-8 3h2"/></svg>',
    broom:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14 4 6 6M4 20l8-8m-4 8 8-8M3 21h8M13 5l3-3 6 6-3 3"/></svg>',
    bell:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/></svg>',
    recycle:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 7 2-4 3 1m5 5 4 1-1 4m-8 5-3 3-3-3M9 3l3 5m8 2-5 2m-6 7 2-5"/></svg>',
    balance:'<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3 10h18m-14 5h4"/></svg>'
  };
  const makeRoomStatusCard=(answer)=>{
    const lines=String(answer||"").split("\n");
    const starts=["Konaklayan:","Rezervasyon:"];
    if(!starts.some(prefix=>lines[0]?.startsWith(prefix))||!lines.some(line=>line.startsWith("Çıkış:"))||!lines.some(line=>line.startsWith("Bakiye:")))return null;
    const card=document.createElement("section");card.className="gemini-room-note-card";
    const fields=[
      ["bed","Konaklayan",lines.find(x=>starts.some(p=>x.startsWith(p)))?.replace(/^(Konaklayan|Rezervasyon):\s*/,"")||""],
      ["calendar","Çıkış",lines.find(x=>x.startsWith("Çıkış:"))?.replace(/^Çıkış:\s*/,"")||""],
      ["broom","Temizlik",lines.find(x=>x.startsWith("Temizlik:"))?.replace(/^Temizlik:\s*/,"")||""],
      ["bell","Servis / OOO",lines.find(x=>x.startsWith("Servis/OOO kontrolü:"))?.replace(/^Servis\/OOO kontrolü:\s*/,"")||""],
      ["recycle","Temizlik kaydı son güncelleme",lines.find(x=>x.startsWith("Temizlik kaydı son güncelleme:"))?.replace(/^Temizlik kaydı son güncelleme:\s*/,"")||""],
    ];
    fields.forEach(([icon,label,value])=>{
      const row=document.createElement("div");row.className="gemini-room-note-row";
      const glyph=document.createElement("span");glyph.className="gemini-room-note-icon";glyph.innerHTML=roomStatusIcons[icon];
      const copy=document.createElement("div");copy.className="gemini-room-note-copy";
      const caption=document.createElement("strong");caption.textContent=label;
      const detail=document.createElement("span");detail.textContent=value;
      copy.append(caption,detail);row.append(glyph,copy);card.appendChild(row);
    });
    const balance=lines.find(x=>x.startsWith("Bakiye:"));
    if(balance){
      const row=document.createElement("div");row.className="gemini-room-note-balance";
      const glyph=document.createElement("span");glyph.className="gemini-room-note-icon";glyph.innerHTML=roomStatusIcons.balance;
      const copy=document.createElement("div");copy.className="gemini-room-note-copy";
      const caption=document.createElement("strong");caption.textContent="Bakiye";
      const detail=document.createElement("b");detail.textContent=balance.replace(/^Bakiye:\s*/,"");
      copy.append(caption,detail);row.append(glyph,copy);card.appendChild(row);
    }
    const noteIndex=lines.indexOf("REZERVASYON NOTU");
    if(noteIndex>=0){
      const note=document.createElement("div");note.className="gemini-room-note-reservation";
      const heading=document.createElement("strong");heading.textContent="REZERVASYON NOTU";note.appendChild(heading);
      lines.slice(noteIndex+1).filter(line=>line&&!line.startsWith("Açık temizlik iş emri:")&&!line.startsWith("⚠️")&&!line.startsWith("Not:")).forEach(line=>{const p=document.createElement("p");p.textContent=line.replace(/^\-\s*/,"");note.appendChild(p);});
      card.appendChild(note);
    }
    const extras=lines.filter((line,index)=>index>5&&line&&!line.startsWith("Bakiye:")&&line!=="REZERVASYON NOTU"&&!line.startsWith("Açık temizlik iş emri:")&&!line.startsWith("⚠️")&&!line.startsWith("Not:")&&!(noteIndex>=0&&index>noteIndex));
    if(extras.length){const extra=document.createElement("div");extra.className="gemini-room-note-extra";extra.textContent=extras.join("\n");card.appendChild(extra);}
    return card;
  };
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
      const roomCard=makeRoomStatusCard(data.answer);
      if(roomCard){answer.replaceChildren(roomCard);answer.classList.add("gemini-room-status-message");}
      const checklistTitle="OTELSYS PROJE CHECKLIST";
      if(typeof data.answer==="string"&&data.answer.startsWith(checklistTitle+"\n")){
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
