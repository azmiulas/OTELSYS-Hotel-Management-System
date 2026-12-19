
document.addEventListener("DOMContentLoaded", () => {
  const panel = document.querySelector("[data-plan-ai]");
  const mic = document.querySelector("[data-plan-ai-mic]");
  if (!panel || !mic) return;
  const status = panel.querySelector("[data-plan-ai-status]");
  const results = panel.querySelector("[data-plan-ai-results]");
  const start = panel.querySelector("[data-plan-ai-start]");
  const stop = panel.querySelector("[data-plan-ai-stop]");
  const close = panel.querySelector("[data-plan-ai-close]");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;

  const locale = () => (document.documentElement.lang || navigator.language || "tr-TR").toLowerCase();
  const turkish = () => locale().startsWith("tr");
  const speak = (message, lang = locale()) => {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(message);
    utterance.lang = lang;
    const voices = window.speechSynthesis.getVoices();
    const candidates = voices.filter(v => v.lang.toLowerCase().startsWith(lang.slice(0,2)));
    const voice = candidates.find(v => /female|woman|zira|samantha|filiz|seda|google.*female/i.test(v.name))
      || candidates.find(v => /natural|enhanced/i.test(v.name)) || candidates[0];
    if (voice) utterance.voice = voice;
    utterance.rate = 0.96;
    utterance.pitch = 1.08;
    window.speechSynthesis.speak(utterance);
  };
  const greeting = () => turkish()
    ? "Merhaba, ben OTEL S Y S asistanınız. Bugün size nasıl yardımcı olabilirim?"
    : "Hello, I'm your OTELSYS assistant. How can I help you today?";
  const open = () => {
    panel.hidden = false;
    if (!panel.dataset.greeted) {
      panel.dataset.greeted = "1";
      if ("speechSynthesis" in window) {
        const utterance = new SpeechSynthesisUtterance(greeting());
        utterance.lang = locale();
        const voices = window.speechSynthesis.getVoices().filter(v => v.lang.toLowerCase().startsWith(locale().slice(0,2)));
        const voice = voices.find(v => /female|woman|zira|samantha|filiz|seda|google.*female/i.test(v.name)) || voices.find(v => /natural|enhanced/i.test(v.name)) || voices[0];
        if (voice) utterance.voice = voice;
        utterance.rate = 0.96; utterance.pitch = 1.08;
        utterance.onend = () => listen();
        window.speechSynthesis.cancel();
        window.speechSynthesis.speak(utterance);
      } else {
        status.textContent = greeting();
        listen();
      }
    }
  };
  const csrf = () => document.cookie.split("; ").find(v => v.startsWith("csrftoken="))?.split("=").slice(1).join("=") || "";
  const stopListening = () => {
    mic.classList.remove("is-listening");
    try { recognition?.stop(); } catch (_) {}
  };

  async function search(query) {
    status.textContent = "Rezervasyon kayıtları aranıyor…";
    const response = await fetch("/api/ai/gemini/reservation-search/", {
      method: "POST", credentials: "same-origin",
      headers: {"Content-Type":"application/json","X-CSRFToken":decodeURIComponent(csrf())},
      body: JSON.stringify({query})
    });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || "Arama tamamlanamadı.");
    results.replaceChildren();
    if (!data.results.length) {
      status.textContent = "Bu ifadeyle eşleşen rezervasyon bulamadım. Adı veya rezervasyon numarasını tekrar söyleyebilirsiniz.";
      speak(status.textContent); return;
    }
    status.textContent = data.results.length === 1 && data.results[0].confidence >= 0.88
      ? "Bir güçlü eşleşme buldum. Rezervasyonu açmak için aşağıya dokunun."
      : "Olası eşleşmeleri buldum. Doğru rezervasyonu seçin.";
    data.results.forEach(item => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "plan-ai-candidate";
      button.textContent = item.guest_name + " · " + item.reservation_id;
      const detail = document.createElement("small");
      detail.textContent = item.check_in + " – " + item.check_out + " · Oda " + item.room + " · " + item.status + " · " + Math.round(item.confidence * 100) + "% eşleşme";
      button.append(detail);
      button.addEventListener("click", () => { window.location.href = item.url; });
      results.append(button);
    });
    speak(status.textContent);
  }

  function listen() {
    if (!Recognition) {
      status.textContent = "Bu tarayıcı sesli aramayı desteklemiyor. Chrome ile tekrar deneyin.";
      speak(status.textContent); return;
    }
    recognition = new Recognition();
    recognition.lang = turkish() ? "tr-TR" : locale();
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onstart = () => { mic.classList.add("is-listening"); status.textContent = "Dinliyorum…"; };
    recognition.onresult = event => {
      const transcript = event.results?.[0]?.[0]?.transcript?.trim();
      if (transcript) search(transcript).catch(error => { status.textContent = error.message; speak(error.message); });
    };
    recognition.onerror = event => {
      status.textContent = event.error === "not-allowed" ? "Mikrofon izni verilmedi." : "Ses algılanamadı. Tekrar deneyin.";
    };
    recognition.onend = () => mic.classList.remove("is-listening");
    try { recognition.start(); } catch (_) { status.textContent = "Mikrofon başlatılamadı. Tekrar deneyin."; }
  }
  mic.addEventListener("click", open);
  start.addEventListener("click", () => { open(); listen(); });
  stop.addEventListener("click", () => { stopListening(); window.speechSynthesis?.cancel(); status.textContent = "Konuşma durduruldu."; });
  close.addEventListener("click", () => { stopListening(); window.speechSynthesis?.cancel(); panel.hidden = true; });
  window.speechSynthesis?.getVoices();
});
