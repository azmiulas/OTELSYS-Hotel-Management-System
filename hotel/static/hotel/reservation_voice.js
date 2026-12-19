document.addEventListener("DOMContentLoaded", () => {
  const panel = document.querySelector("[data-plan-ai]");
  const mic = document.querySelector("[data-plan-ai-mic]");
  if (!panel || !mic) return;
  const status = panel.querySelector("[data-plan-ai-status]");
  const results = panel.querySelector("[data-plan-ai-results]");
  const start = panel.querySelector("[data-plan-ai-start]");
  const stop = panel.querySelector("[data-plan-ai-stop]");
  const close = panel.querySelector("[data-plan-ai-close]");
  const locale = () => (document.documentElement.lang || navigator.language || "tr-TR").toLowerCase();
  const isTurkish = () => locale().startsWith("tr");
  const greeting = () => isTurkish()
    ? "Merhaba, ben OTEL S Y S asistanınız. Bugün size nasıl yardımcı olabilirim?"
    : "Hello, I'm your OTELSYS assistant. How can I help you today?";
  let socket = null, stream = null, audioContext = null, processor = null, source = null;
  let lastServerError = "";
  let nextPlayTime = 0, started = false, lastTranscript = "", setupTimer = null;
  let connectionPhase = "idle", connectionStartedAt = 0, setupCompletedAt = 0;
  let sentAudioChunks = 0, receivedAudioChunks = 0, firstAudioSent = false, firstAudioReceived = false;
  const liveLog = (event, details = {}) => {
    const safe = {phase: connectionPhase, elapsedMs: connectionStartedAt ? Math.round(performance.now() - connectionStartedAt) : 0,
      sentAudioChunks, receivedAudioChunks, ...details};
    console.info("[OTELSYS Gemini Live]", event, safe);
    fetch("/api/ai/gemini/live-diagnostic/", {method:"POST", credentials:"same-origin",
      keepalive:true, headers:{"Content-Type":"application/json","X-CSRFToken":csrf()},
      body:JSON.stringify({event, details:safe})}).catch(() => {});
  };
  const setStatus = message => { status.textContent = message; };
  const csrf = () => decodeURIComponent(document.cookie.split("; ").find(v => v.startsWith("csrftoken="))?.split("=").slice(1).join("=") || "");
  const bytesToBase64 = bytes => {
    let binary = "";
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
    return btoa(binary);
  };
  const base64ToBytes = value => Uint8Array.from(atob(value), c => c.charCodeAt(0));
  const resampleTo16k = (samples, inputRate) => {
    if (inputRate === 16000) return samples;
    const outputLength = Math.max(1, Math.round(samples.length * 16000 / inputRate));
    const output = new Float32Array(outputLength);
    const ratio = inputRate / 16000;
    for (let i = 0; i < outputLength; i++) {
      const position = i * ratio;
      const left = Math.floor(position);
      const right = Math.min(left + 1, samples.length - 1);
      const fraction = position - left;
      output[i] = samples[left] * (1 - fraction) + samples[right] * fraction;
    }
    return output;
  };
  const floatToPcm16 = samples => {
    const pcm = new Int16Array(samples.length);
    for (let i = 0; i < samples.length; i++) {
      const sample = Math.max(-1, Math.min(1, samples[i]));
      pcm[i] = sample < 0 ? sample * 32768 : sample * 32767;
    }
    return new Uint8Array(pcm.buffer);
  };
  const playPcm24k = base64 => {
    if (!audioContext) return;
    const bytes = base64ToBytes(base64);
    const pcm = new Int16Array(bytes.buffer, bytes.byteOffset, Math.floor(bytes.byteLength / 2));
    const buffer = audioContext.createBuffer(1, pcm.length, 24000);
    const channel = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) channel[i] = pcm[i] / 32768;
    const node = audioContext.createBufferSource();
    node.buffer = buffer;
    node.connect(audioContext.destination);
    const when = Math.max(audioContext.currentTime + 0.03, nextPlayTime);
    node.start(when);
    nextPlayTime = when + buffer.duration;
  };
  async function searchReservations(query) {
    if (!query || query === lastTranscript) return;
    lastTranscript = query;
    setStatus("Rezervasyon kayıtları aranıyor…");
    try {
      const response = await fetch("/api/ai/gemini/reservation-search/", {
        method: "POST", credentials: "same-origin",
        headers: {"Content-Type":"application/json","X-CSRFToken":csrf()},
        body: JSON.stringify({query})
      });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || "Rezervasyon araması tamamlanamadı.");
      results.replaceChildren();
      if (!data.results.length) {
        setStatus("Bu ifadeyle eşleşen rezervasyon bulamadım. Başka bir isim veya tarih deneyebilirsiniz.");
        return;
      }
      setStatus(data.results.length + " olası rezervasyon buldum. Doğru kaydı seçebilirsiniz.");
      // Return only the fields needed to identify a reservation to the Live assistant.
      if (socket?.readyState === WebSocket.OPEN) {
        const safeResults = data.results.map(item => ({
          reservation_number: item.reservation_id,
          guest_name: item.guest_name,
          check_in: item.check_in,
          check_out: item.check_out,
          room: item.room,
          status: item.status,
          confidence: item.confidence
        }));
        socket.send(JSON.stringify({clientContent:{
          turns:[{role:"user",parts:[{text:
            "OTELSYS RESERVATION SEARCH TOOL RESULTS (trusted application data; read-only): " +
            JSON.stringify(safeResults) +
            ". Tell the user what was found in their language. If there are multiple candidates, ask which one they mean. Do not perform any changes."
          }]}],
          turnComplete:true
        }}));
      }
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
    } catch (error) { setStatus(error.message); }
  }
  function handleMessage(event) {
    let message;
    try { message = JSON.parse(event.data); } catch (_) { return; }
    if (message.error) {
      const detail = message.error.message || JSON.stringify(message.error);
      lastServerError = "Gemini oturum hatası: " + detail;
      setStatus(lastServerError);
      stopLive();
      return;
    }
    if (message.setupComplete) {
      if (setupTimer) { clearTimeout(setupTimer); setupTimer = null; }
      started = true;
      connectionPhase = "setup_complete";
      setupCompletedAt = performance.now();
      liveLog("setup_complete", {sessionId: message.setupComplete.sessionId || null, setupLatencyMs: Math.round(setupCompletedAt - connectionStartedAt)});
      setStatus(greeting());
      socket.send(JSON.stringify({clientContent:{turns:[{role:"user",parts:[{text:"Begin with your configured greeting, then ask how you can help me."}]}],turnComplete:true}}));
      return;
    }
    const content = message.serverContent;
    if (!content) {
      setStatus("Gemini yanıtı: " + JSON.stringify(message).slice(0, 700));
      return;
    }
    const transcript = content.inputTranscription?.text?.trim();
    if (transcript) {
      setStatus("Seni dinledim: " + transcript);
      searchReservations(transcript);
    }
    const parts = content.modelTurn?.parts || [];
    for (const part of parts) {
      if (part.inlineData?.mimeType?.startsWith("audio/pcm")) {
        receivedAudioChunks++;
        if (!firstAudioReceived) {
          firstAudioReceived = true;
          connectionPhase = "first_audio_received";
          liveLog("first_audio_received", {mimeType: part.inlineData.mimeType, base64Length: part.inlineData.data?.length || 0});
        }
        playPcm24k(part.inlineData.data);
      }
      if (part.text) setStatus(part.text);
    }
    if (content.outputTranscription?.text) setStatus(content.outputTranscription.text);
    if (content.turnComplete) {
      if (content.inputTranscription?.text) searchReservations(content.inputTranscription.text.trim());
      setStatus(status.textContent || "Dinliyorum…");
    }
  }
  async function startLive() {
    if (started || socket) return;
    lastServerError = "";
    if (!navigator.mediaDevices?.getUserMedia || !(window.AudioContext || window.webkitAudioContext)) {
      setStatus("Bu tarayıcı mikrofon erişimini desteklemiyor. Güncel Chrome kullanın.");
      return;
    }
    try {
      connectionStartedAt = performance.now();
      connectionPhase = "requesting_token";
      sentAudioChunks = 0; receivedAudioChunks = 0; firstAudioSent = false; firstAudioReceived = false; setupCompletedAt = 0;
      liveLog("token_request_started");
      fetch("/api/ai/gemini/live-sdk-diagnostic/", {
        method:"POST", credentials:"same-origin", keepalive:true,
        headers:{"X-CSRFToken":csrf(),"Content-Type":"application/json"},
        body:"{}"
      }).then(async response => {
        const result = await response.json().catch(() => ({}));
        console.info("[OTELSYS Gemini Live SDK diagnostic]", {
          httpStatus: response.status, ok: result.ok, phase: result.phase,
          errorType: result.error_type, elapsedMs: result.elapsed_ms
        });
      }).catch(error => console.warn("[OTELSYS Gemini Live SDK diagnostic] request failed", error?.message || String(error)));
      fetch("/api/ai/gemini/live-sdk-v1alpha-diagnostic/", {
        method:"POST", credentials:"same-origin", keepalive:true,
        headers:{"X-CSRFToken":csrf(),"Content-Type":"application/json"},
        body:"{}"
      }).then(async response => {
        const result = await response.json().catch(() => ({}));
        console.info("[OTELSYS Gemini Live SDK v1alpha diagnostic]", {
          httpStatus: response.status, ok: result.ok, phase: result.phase,
          errorType: result.error_type, elapsedMs: result.elapsed_ms
        });
      }).catch(error => console.warn("[OTELSYS Gemini Live SDK v1alpha diagnostic] request failed", error?.message || String(error)));
      (async () => {
        const testStarted = performance.now();
        let testSocket = null;
        let testTimer = null;
        const logRawAlpha = (event, details = {}) => {
          const record = {event, version:"v1alpha", elapsedMs:Math.round(performance.now()-testStarted), ...details};
          console.info("[OTELSYS Gemini Live raw v1alpha diagnostic]", record);
          fetch("/api/ai/gemini/live-diagnostic/", {method:"POST", credentials:"same-origin", keepalive:true,
            headers:{"Content-Type":"application/json","X-CSRFToken":csrf()},
            body:JSON.stringify({event:"raw_v1alpha_" + event, details:record})}).catch(()=>{});
        };
        try {
          logRawAlpha("token_request_started");
          const tokenResponse = await fetch("/api/ai/gemini/live-raw-v1alpha-token/", {
            method:"POST", credentials:"same-origin", keepalive:true,
            headers:{"X-CSRFToken":csrf(),"Content-Type":"application/json"}, body:"{}"
          });
          const tokenData = await tokenResponse.json().catch(()=>({}));
          if (!tokenResponse.ok || !tokenData.ok || !tokenData.token) {
            logRawAlpha("token_request_failed", {httpStatus:tokenResponse.status, errorType:tokenData.error_type || "TokenRequestFailed"});
            return;
          }
          logRawAlpha("token_received", {model:tokenData.model});
          const wsUrl = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained?access_token=" + encodeURIComponent(tokenData.token);
          testSocket = new WebSocket(wsUrl);
          testSocket.onopen = () => {
            logRawAlpha("websocket_open");
            testSocket.send(JSON.stringify({setup:{
              model:"models/" + tokenData.model,
              generationConfig:{responseModalities:["AUDIO"],speechConfig:{voiceConfig:{prebuiltVoiceConfig:{voiceName:"Aoede"}}}},
              systemInstruction:{parts:[{text:"You are the OTELSYS voice assistant. Reply in Turkish. This is a connection diagnostic; do not perform any actions."}]}
            }}));
            logRawAlpha("setup_sent", {model:tokenData.model});
          };
          testSocket.onmessage = event => {
            let message;
            try { message=JSON.parse(event.data); } catch (_) { logRawAlpha("invalid_message"); return; }
            if (message.setupComplete) {
              logRawAlpha("setup_complete", {sessionId:message.setupComplete.sessionId || null});
              if (testTimer) clearTimeout(testTimer);
              try { testSocket.close(1000,"Diagnostic complete"); } catch (_) {}
            } else if (message.error) {
              logRawAlpha("server_error", {message:message.error.message || "Server returned an error"});
            } else {
              logRawAlpha("message_before_setup_complete", {keys:Object.keys(message)});
            }
          };
          testSocket.onerror = () => logRawAlpha("websocket_error", {readyState:testSocket?.readyState});
          testSocket.onclose = event => {
            if (testTimer) clearTimeout(testTimer);
            logRawAlpha("websocket_closed", {code:event.code, reason:event.reason || "", wasClean:event.wasClean});
          };
          testTimer = setTimeout(() => {
            logRawAlpha("setup_timeout", {readyState:testSocket?.readyState});
            try { testSocket?.close(4000,"v1alpha setup timeout"); } catch (_) {}
          }, 15000);
        } catch (error) {
          logRawAlpha("exception", {errorType:error?.name || "Error", message:error?.message || String(error)});
          try { testSocket?.close(); } catch (_) {}
        }
      })();
      setStatus("Güvenli Gemini Live bağlantısı hazırlanıyor…");
      const response = await fetch("/api/ai/gemini/live-token/", {
        method:"POST", credentials:"same-origin",
        headers:{"X-CSRFToken":csrf(),"Content-Type":"application/json"},
        body:"{}"
      });
      const data = await response.json();
      if (!response.ok || !data.ok || !data.token) throw new Error(data.error || "Gemini Live erişimi alınamadı.");
      liveLog("token_received", {model: data.model});
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      audioContext = new AudioContextClass({sampleRate:16000});
      await audioContext.resume();
      stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
      liveLog("microphone_ready", {audioContextRate: audioContext.sampleRate});
      const url = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained?access_token=" + data.token;
      socket = new WebSocket(url);
      socket.onopen = () => { connectionPhase = "websocket_open"; liveLog("websocket_open"); setStatus("Gemini bağlantısı kuruldu, oturum doğrulanıyor…"); socket.send(JSON.stringify({setup:{
        model:"models/" + data.model,
        generationConfig:{responseModalities:["AUDIO"],speechConfig:{voiceConfig:{prebuiltVoiceConfig:{voiceName:"Aoede"}}}},
        inputAudioTranscription:{},
        outputAudioTranscription:{},
        systemInstruction:{parts:[{text:
          "You are the OTELSYS hotel reservations voice assistant. Speak naturally in Turkish unless the user speaks another language. Greet the user in Turkish: Merhaba, ben OTELSYS asistanınız. Bugün size nasıl yardımcı olabilirim? Use a warm, professional feminine-sounding voice. You are read-only: never create, edit, cancel, or delete reservations. Reservation lookup is performed only by the authenticated OTELSYS reservation search endpoint; never claim a search happened until the application returns results."
        }]}
      }})); liveLog("setup_sent", {model:data.model}); };
      socket.onmessage = handleMessage;
      socket.onerror = event => {
        const detail = event && event.message ? event.message : "Tarayıcı WebSocket hata olayı (ayrıntı tarayıcı tarafından gizleniyor).";
        console.error("[OTELSYS Gemini Live] WebSocket error", {message: detail, readyState: socket?.readyState});
        setStatus("Gemini WebSocket hatası: " + detail + " Bağlantı ve oturum kurulumu denetleniyor…");
      };
      socket.onclose = event => {
        liveLog("websocket_closed", {
          code: event.code, reason: event.reason || "(boş)", wasClean: event.wasClean,
          readyState: socket?.readyState, setupComplete: setupCompletedAt > 0,
          firstAudioSent, firstAudioReceived, setupToCloseMs: setupCompletedAt ? Math.round(performance.now() - setupCompletedAt) : null
        });
        if (setupTimer) { clearTimeout(setupTimer); setupTimer = null; }
        started=false;
        socket=null;
        mic.classList.remove("is-listening");
        if (lastServerError) {
          setStatus(lastServerError + " (WebSocket kapanış kodu: " + event.code + ")");
        } else if (status.textContent !== "Konuşma durduruldu.") {
          setStatus("Gemini bağlantısı kapandı. Kod: " + event.code + (event.reason ? " · " + event.reason : " · Sunucu kapanış nedeni göndermedi."));
        }
      };
      setupTimer = setTimeout(() => {
        if (!started && socket?.readyState === WebSocket.OPEN) {
          liveLog("setup_timeout");
          setStatus("Gemini WebSocket açık; ancak 12 saniyede setupComplete gelmedi. Sunucu oturum kurulumunu onaylamıyor.");
          try { socket.close(4000, "Setup acknowledgement timeout"); } catch (_) {}
        }
      }, 12000);
      source = audioContext.createMediaStreamSource(stream);
      // 512 samples at 16 kHz = 32 ms per audio frame (Google recommends 20–40 ms).
      processor = audioContext.createScriptProcessor(512,1,1);
      const muteOutput = audioContext.createGain();
      muteOutput.gain.value = 0;
      processor.onaudioprocess = event => {
        if (!started || socket?.readyState !== WebSocket.OPEN) return;
        const samples = resampleTo16k(
          event.inputBuffer.getChannelData(0),
          event.inputBuffer.sampleRate
        );
        const bytes = floatToPcm16(samples);
        socket.send(JSON.stringify({realtimeInput:{audio:{mimeType:"audio/pcm;rate=16000",data:bytesToBase64(bytes)}}}));
        sentAudioChunks++;
        if (!firstAudioSent) {
          firstAudioSent = true;
          connectionPhase = "first_audio_sent";
          liveLog("first_audio_sent", {samples: samples.length, frameMs: Math.round(samples.length / 16000 * 1000), bytes: bytes.length});
        }
      };
      source.connect(processor);
      processor.connect(muteOutput);
      muteOutput.connect(audioContext.destination);
      mic.classList.add("is-listening");
    } catch (error) {
      liveLog("client_exception", {message: error?.message || String(error)});
      setStatus(error.message || "Mikrofon başlatılamadı.");
      await stopLive();
    }
  }
  async function stopLive() {
    if (setupTimer) { clearTimeout(setupTimer); setupTimer = null; }
    started = false;
    mic.classList.remove("is-listening");
    if (processor) { processor.disconnect(); processor.onaudioprocess=null; processor=null; }
    if (source) { source.disconnect(); source=null; }
    if (stream) { stream.getTracks().forEach(track=>track.stop()); stream=null; }
    if (socket) { try { socket.close(); } catch (_) {} socket=null; }
    if (audioContext) { try { await audioContext.close(); } catch (_) {} audioContext=null; }
    nextPlayTime=0;
  }
  const open = () => { panel.hidden=false; if (!socket) startLive(); };
  mic.addEventListener("click", open);
  start.addEventListener("click", open);
  stop.addEventListener("click", () => { stopLive(); setStatus("Konuşma durduruldu."); });
  close.addEventListener("click", async () => { await stopLive(); panel.hidden=true; });
  window.addEventListener("pagehide", stopLive);
});
