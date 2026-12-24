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
    bed:'<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M7 10v28M41 10v28M7 17h34M11 18v8m26-8v8M11 26h26a4 4 0 0 1 4 4v8H7v-8a4 4 0 0 1 4-4Z"/><path d="M13 22h8a4 4 0 0 1 4 4H13a4 4 0 0 1 0-4Zm12 0h8a4 4 0 0 1 0 4h-8a4 4 0 0 1 0-4Z"/><path d="M4 38h40v5H4z"/></svg>',
    calendar:'<svg viewBox="0 0 48 48" aria-hidden="true"><rect x="7" y="10" width="34" height="32" rx="4"/><path d="M15 5v10m18-10v10M7 19h34M16 27h4m8 0h4m-16 8h4"/></svg>',
    broom:'<svg viewBox="0 0 48 48" aria-hidden="true"><path d="m37 5 5 5-22 24-5-5L37 5Z"/><path d="m16 27 8 7-7 9-12-4 11-12Z"/><path d="m12 31-6 8m11-5-7 9m13-12-7 10m-8-8 10 4"/></svg>',
    bell:'<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M24 8a5 5 0 0 0-5 5c-8 4-7 14-7 19l-5 5h34l-5-5c0-5 1-15-7-19a5 5 0 0 0-5-5Zm-4 34h8"/></svg>',
    recycle:'<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M9 17a17 17 0 0 1 28-6l4 4m0-9v9h-9M39 31a17 17 0 0 1-28 6l-4-4m0 9v-9h9"/></svg>',
    balance:'<svg viewBox="0 0 48 48" aria-hidden="true"><ellipse cx="20" cy="15" rx="12" ry="5"/><path d="M8 15v15c0 3 5 5 12 5 2 0 4 0 6-1M8 23c0 3 5 5 12 5 2 0 4 0 6-1"/><ellipse cx="32" cy="28" rx="9" ry="4"/><path d="M23 28v10c0 2 4 4 9 4s9-2 9-4V28"/></svg>',
    note:'<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M11 5h19l9 9v29H11zM29 5v10h10M18 24h14M18 32h14"/></svg>'
  };
  const makeRoomStatusCard=(answer,guestCounts={})=>{
    // Accept both actual line breaks and escaped line-breaks from older/backend responses.
    const normalized=String(answer||"").replace(/\\r\\n/g,"\n").replace(/\\n/g,"\n").replace(/\\r/g,"\n");
    const lines=normalized.split("\n").map(line=>line.trim()).filter(Boolean);
    const findLine=(prefix)=>lines.find(line=>line.startsWith(prefix))||"";
    const value=(prefix)=>findLine(prefix).slice(prefix.length).trim();
    const isEmptyRoom=lines.some(line=>/^\\d+ numaralı oda: Oda müsait/i.test(line));
    if(isEmptyRoom){
      const card=document.createElement("section");card.className="gemini-room-note-card gemini-room-note-empty";
      const hero=document.createElement("div");hero.className="gemini-room-note-guest";
      const icon=document.createElement("span");icon.className="gemini-room-note-icon gemini-room-note-icon-large";icon.innerHTML=roomStatusIcons.bed;
      const name=document.createElement("div");name.className="gemini-room-note-guest-name";
      const title=document.createElement("strong");title.textContent="Oda durumu";
      const statusText=document.createElement("b");statusText.textContent=lines.find(line=>/^\\d+ numaralı oda:/i.test(line))||"Oda müsait";
      name.append(title,statusText);
      const status=document.createElement("span");status.className="gemini-room-note-status";status.innerHTML=roomStatusIcons.bed+'<span>Müsait</span>';
      hero.append(icon,name,status);card.appendChild(hero);
      const fields=[
        ["broom","Temizlik",value("Temizlik:")],
        ["bell","Servis/OOO",value("Servis/OOO kontrolü:")],
        ["recycle","Temizlik kaydı son güncelleme",value("Temizlik kaydı son güncelleme:")]
      ];
      fields.forEach(([key,label,detailText])=>{
        if(!detailText)return;
        const row=document.createElement("div");row.className="gemini-room-note-row";
        const glyph=document.createElement("span");glyph.className="gemini-room-note-icon";glyph.innerHTML=roomStatusIcons[key];
        const caption=document.createElement("strong");caption.className="gemini-room-note-label";caption.textContent=label+":";
        const detail=document.createElement("span");detail.className="gemini-room-note-value";detail.textContent=detailText;
        row.append(glyph,caption,detail);card.appendChild(row);
      });
      const workOrder=lines.find(line=>/^Açık temizlik iş emri/i.test(line));
      if(workOrder){
        const row=document.createElement("div");row.className="gemini-room-note-row";
        const glyph=document.createElement("span");glyph.className="gemini-room-note-icon";glyph.innerHTML=roomStatusIcons.note;
        const caption=document.createElement("strong");caption.className="gemini-room-note-label";caption.textContent="İş emri:";
        const detail=document.createElement("span");detail.className="gemini-room-note-value";detail.textContent=workOrder.replace(/^Açık temizlik iş emri:?\\s*/,"");
        row.append(glyph,caption,detail);card.appendChild(row);
      }
      return card;
    }
    if(!findLine("Konaklayan:")&&!findLine("Rezervasyon:"))return null;
    if(!findLine("Çıkış:")||!findLine("Bakiye:"))return null;
    const card=document.createElement("section");card.className="gemini-room-note-card";
    const guest=document.createElement("div");guest.className="gemini-room-note-guest";
    const guestIcon=document.createElement("span");guestIcon.className="gemini-room-note-icon gemini-room-note-icon-large";guestIcon.innerHTML=roomStatusIcons.bed;
    const guestName=document.createElement("div");guestName.className="gemini-room-note-guest-name";
    const guestLabel=document.createElement("strong");guestLabel.textContent="Konaklayan:";
    const guestValue=document.createElement("b");guestValue.textContent=value("Konaklayan:")||value("Rezervasyon:");
    guestName.append(guestLabel,guestValue);
    const checkedInCount=Math.max(0,Number(guestCounts.checked_in_guest_count)||0);
    const totalGuestCount=Math.max(checkedInCount,Number(guestCounts.total_guest_count)||0);
    if(totalGuestCount){
      const people=document.createElement("span");people.className="gemini-room-note-people";
      for(let index=0;index<totalGuestCount;index++){
        const person=document.createElement("span");
        person.className="gemini-room-note-person "+(index<checkedInCount?"is-checked-in":"is-reserved");
        person.setAttribute("aria-hidden","true");
        person.innerHTML='<svg viewBox="0 0 20 20"><circle cx="10" cy="5.5" r="3.2"/><path d="M3.2 17c.3-4 2.8-6.4 6.8-6.4s6.5 2.4 6.8 6.4Z"/></svg>';
        people.appendChild(person);
      }
      guestName.appendChild(people);
    }
    const status=document.createElement("span");status.className="gemini-room-note-status";status.innerHTML=roomStatusIcons.bed+'<span>Konaklayan</span>';
    guest.append(guestIcon,guestName,status);card.appendChild(guest);
    const fields=[
      ["calendar","Çıkış",value("Çıkış:")],
      ["broom","Temizlik",value("Temizlik:")],
      ["bell","Servis/OOO",value("Servis/OOO kontrolü:")],
      ["recycle","Temizlik kaydı son güncelleme",value("Temizlik kaydı son güncelleme:")]
    ];
    fields.forEach(([key,label,detailText])=>{
      if(!detailText)return;
      const row=document.createElement("div");row.className="gemini-room-note-row";
      const glyph=document.createElement("span");glyph.className="gemini-room-note-icon";glyph.innerHTML=roomStatusIcons[key];
      const caption=document.createElement("strong");caption.className="gemini-room-note-label";caption.textContent=label+":";
      const detail=document.createElement("span");detail.className="gemini-room-note-value";detail.textContent=detailText;
      row.append(glyph,caption,detail);card.appendChild(row);
    });
    const balance=document.createElement("div");balance.className="gemini-room-note-balance";
    const balanceIcon=document.createElement("span");balanceIcon.className="gemini-room-note-icon";balanceIcon.innerHTML=roomStatusIcons.balance;
    const balanceLabel=document.createElement("strong");balanceLabel.textContent="Bakiye:";
    const balanceValue=document.createElement("b");balanceValue.textContent=value("Bakiye:");
    balance.append(balanceIcon,balanceLabel,balanceValue);card.appendChild(balance);
    const noteIndex=lines.indexOf("REZERVASYON NOTU");
    if(noteIndex>=0){
      const note=document.createElement("div");note.className="gemini-room-note-reservation";
      const noteIcon=document.createElement("span");noteIcon.className="gemini-room-note-reservation-icon";noteIcon.innerHTML=roomStatusIcons.note;
      const noteContent=document.createElement("div");noteContent.className="gemini-room-note-reservation-content";
      const heading=document.createElement("strong");heading.textContent="REZERVASYON NOTU";
      noteContent.appendChild(heading);
      lines.slice(noteIndex+1).filter(line=>!line.startsWith("Açık temizlik iş emri:")&&!line.startsWith("⚠️")&&!line.startsWith("Not:")).forEach(line=>{const p=document.createElement("p");p.textContent=line.replace(/^\\-\\s*/,"");noteContent.appendChild(p);});
      note.append(noteIcon,noteContent);card.appendChild(note);
    }
    const knownPrefixes=["Konaklayan:","Rezervasyon:","Çıkış:","Temizlik:","Servis/OOO kontrolü:","Temizlik kaydı son güncelleme:","Bakiye:"];
    const extras=lines.filter(line=>line!=="REZERVASYON NOTU"&&!knownPrefixes.some(prefix=>line.startsWith(prefix))&&!line.startsWith("Açık temizlik iş emri:")&&!line.startsWith("⚠️")&&!line.startsWith("Not:")&&!(noteIndex>=0&&lines.indexOf(line)>noteIndex));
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
      const responseText=await response.text();
      let data;
      try{data=JSON.parse(responseText);}catch(parseError){
        const contentType=response.headers.get("content-type")||"";
        if(!contentType.includes("application/json"))throw new Error("Gemini servisi JSON yerine geçersiz bir sunucu yanıtı döndürdü. Sayfayı yenileyip tekrar deneyin.");
        throw new Error("Gemini yanıtı okunamadı. Lütfen tekrar deneyin.");
      }
      if(!response.ok||!data.ok)throw new Error(data.error||"Gemini yanıt veremedi.");
      const answer=add("assistant",data.answer);
      const roomCard=makeRoomStatusCard(data.answer,data);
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
