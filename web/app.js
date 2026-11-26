(() => {
  const TARGET_RATE = 16000;
  const FRAME_SAMPLES = 512;

  const $ = (id) => document.getElementById(id);
  const authCard = $("authCard");
  const consoleGrid = $("consoleGrid");
  const logoutBtn = $("logoutBtn");
  const statusBadge = $("statusBadge");
  const connDot = $("connDot");
  const authError = $("authError");

  let ws = null;
  let wsTicket = null;
  let paused = false;
  let micStream = null;
  let captureCtx = null;
  let captureNode = null;
  let playbackCtx = null;
  let playbackRate = 24000;
  let nextPlayTime = 0;
  let activeSources = [];

  function setStatus(label, mode = "idle") {
    statusBadge.textContent = label;
    connDot.className = "dot" + (mode === "live" ? " live" : mode === "busy" ? " busy" : "");
  }

  function appendTranscript(role, text, meta = "") {
    const log = $("transcriptLog");
    const div = document.createElement("div");
    div.className = "msg " + role;
    div.textContent = (role === "durga" ? "దేవి: " : "మీరు: ") + text;
    if (meta) {
      const span = document.createElement("span");
      span.className = "meta";
      span.textContent = meta;
      div.appendChild(span);
    }
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
  }

  function updateDetails(data) {
    $("dState").textContent = data.state || "idle";
    $("dIntent").textContent = [data.intent, data.source].filter(Boolean).join(" · ") || "--";
    $("dConsent").textContent = String(Boolean(data.consent));
    $("dInterest").textContent = data.interest_status || "--";
    $("dReason").textContent = data.reason || "--";
    const f = data.fields || {};
    $("dName").textContent = f.full_name || "--";
    $("dMobile").textContent = f.mobile_number || "--";
    $("dCity").textContent = f.city || "--";
    $("dQual").textContent = f.educational_qualification || "--";
    $("dOcc").textContent = f.current_occupation || "--";
    $("dPref").textContent = f.career_preference || "--";
    $("dTime").textContent = f.preferred_callback_time || "--";
  }

  function stopPlayback() {
    for (const src of activeSources) {
      try { src.stop(); } catch (_) {}
    }
    activeSources = [];
    if (playbackCtx) {
      nextPlayTime = playbackCtx.currentTime;
    }
  }

  function enqueuePcm16(arrayBuffer) {
    if (!playbackCtx) {
      playbackCtx = new (window.AudioContext || window.webkitAudioContext)();
    }
    if (playbackCtx.state === "suspended") {
      playbackCtx.resume();
    }
    const int16 = new Int16Array(arrayBuffer);
    if (!int16.length) return;
    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      float32[i] = int16[i] / 32768.0;
    }
    const audioBuf = playbackCtx.createBuffer(1, float32.length, playbackRate);
    audioBuf.copyToChannel(float32, 0);
    const source = playbackCtx.createBufferSource();
    source.buffer = audioBuf;
    source.connect(playbackCtx.destination);
    const now = playbackCtx.currentTime;
    if (nextPlayTime < now) nextPlayTime = now + 0.02;
    source.start(nextPlayTime);
    nextPlayTime += audioBuf.duration;
    activeSources.push(source);
    source.onended = () => {
      activeSources = activeSources.filter((s) => s !== source);
    };
  }

  function downsampleTo16k(input, inRate) {
    if (inRate === TARGET_RATE) return input;
    const ratio = inRate / TARGET_RATE;
    const outLen = Math.floor(input.length / ratio);
    const out = new Float32Array(outLen);
    for (let i = 0; i < outLen; i++) {
      const start = Math.floor(i * ratio);
      const end = Math.min(input.length, Math.floor((i + 1) * ratio));
      let sum = 0;
      for (let j = start; j < end; j++) sum += input[j];
      out[i] = sum / Math.max(1, end - start);
    }
    return out;
  }

  async function startMicrophone() {
    micStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    captureCtx = new (window.AudioContext || window.webkitAudioContext)();
    const source = captureCtx.createMediaStreamSource(micStream);
    let pending = new Float32Array(0);

    const handleAudio = (floatChunk) => {
      if (!ws || ws.readyState !== WebSocket.OPEN || paused) return;
      const down = downsampleTo16k(floatChunk, captureCtx.sampleRate);
      const merged = new Float32Array(pending.length + down.length);
      merged.set(pending);
      merged.set(down, pending.length);
      let offset = 0;
      while (offset + FRAME_SAMPLES <= merged.length) {
        const pcm = new Int16Array(FRAME_SAMPLES);
        for (let i = 0; i < FRAME_SAMPLES; i++) {
          const s = Math.max(-1, Math.min(1, merged[offset + i]));
          pcm[i] = s < 0 ? s * 32768 : s * 32767;
        }
        ws.send(pcm.buffer);
        offset += FRAME_SAMPLES;
      }
      pending = merged.slice(offset);
    };

    if (captureCtx.audioWorklet) {
      const workletCode = `
        class MicProcessor extends AudioWorkletProcessor {
          process(inputs) {
            const ch = inputs[0] && inputs[0][0];
            if (ch) this.port.postMessage(ch);
            return true;
          }
        }
        registerProcessor("durga-mic", MicProcessor);
      `;
      const blobUrl = URL.createObjectURL(new Blob([workletCode], { type: "application/javascript" }));
      await captureCtx.audioWorklet.addModule(blobUrl);
      URL.revokeObjectURL(blobUrl);
      captureNode = new AudioWorkletNode(captureCtx, "durga-mic");
      captureNode.port.onmessage = (e) => handleAudio(e.data);
      source.connect(captureNode);
      captureNode.connect(captureCtx.destination);
    } else {
      captureNode = captureCtx.createScriptProcessor(2048, 1, 1);
      captureNode.onaudioprocess = (e) => handleAudio(e.inputBuffer.getChannelData(0));
      source.connect(captureNode);
      captureNode.connect(captureCtx.destination);
    }
    $("micHint").textContent = `Mic active (${captureCtx.sampleRate} Hz -> 16 kHz PCM16)`;
  }

  function stopMicrophone() {
    if (captureNode) {
      try { captureNode.disconnect(); } catch (_) {}
      captureNode = null;
    }
    if (captureCtx) {
      try { captureCtx.close(); } catch (_) {}
      captureCtx = null;
    }
    if (micStream) {
      micStream.getTracks().forEach((t) => t.stop());
      micStream = null;
    }
    $("micHint").textContent = "Microphone idle";
  }

  function setSessionUiActive(active) {
    $("startBtn").disabled = active;
    $("pauseBtn").disabled = !active;
    $("endBtn").disabled = !active;
    $("textInput").disabled = !active;
    $("sendTextBtn").disabled = !active;
    if (!active) {
      paused = false;
      $("pauseBtn").textContent = "Pause";
    }
  }

  async function refreshStatus() {
    const res = await fetch("/api/status");
    if (!res.ok) return false;
    const data = await res.json();
    $("mCpu").textContent = `${data.cpu_percent}%`;
    $("mRss").textContent = `${data.rss_mb} MB`;
    $("mAvail").textContent = `${data.available_gb} GB`;
    $("sttSelect").value = data.stt_model;
    $("speedRange").value = data.speed;
    $("speedVal").textContent = `${Number(data.speed).toFixed(2)}×`;
    const sel = $("sampleSelect");
    sel.innerHTML = "";
    for (const name of data.samples || []) {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      sel.appendChild(opt);
    }
    return true;
  }

  async function startSession() {
    $("transcriptLog").innerHTML = "";
    updateDetails({});
    if (!playbackCtx) {
      playbackCtx = new (window.AudioContext || window.webkitAudioContext)();
    }
    if (playbackCtx.state === "suspended") await playbackCtx.resume();

    try {
      await startMicrophone();
    } catch (err) {
      appendTranscript("durga", `Microphone error: ${err.message}. You can still use text fallback.`);
    }

    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams({
      model: $("sttSelect").value,
      speed: $("speedRange").value,
    });
    if (wsTicket) params.set("token", wsTicket);
    ws = new WebSocket(`${proto}//${location.host}/ws/voice?${params.toString()}`);
    ws.binaryType = "arraybuffer";

    ws.onopen = () => {
      setSessionUiActive(true);
      setStatus("Connected", "live");
    };

    ws.onmessage = (event) => {
      if (typeof event.data !== "string") {
        enqueuePcm16(event.data);
        return;
      }
      const msg = JSON.parse(event.data);
      if (msg.type === "audio_start") {
        playbackRate = msg.rate || 24000;
      } else if (msg.type === "interrupt") {
        stopPlayback();
      } else if (msg.type === "transcript") {
        const meta = msg.role === "candidate" && msg.stt_seconds !== undefined
          ? `STT ${msg.stt_seconds}s · Conf ${Math.round((msg.confidence || 0) * 100)}%`
          : "";
        appendTranscript(msg.role, msg.text, meta);
      } else if (msg.type === "state") {
        updateDetails(msg);
      } else if (msg.type === "status") {
        setStatus(msg.status, msg.status === "Speaking" ? "busy" : "live");
        if (msg.stt_seconds !== undefined) $("mStt").textContent = `${msg.stt_seconds} s`;
        if (msg.tts_seconds !== undefined) $("mTts").textContent = `${msg.tts_seconds} s`;
        if (msg.response_seconds !== undefined) $("mReady").textContent = `${msg.response_seconds} s`;
      } else if (msg.type === "metrics") {
        $("mCpu").textContent = `${msg.cpu_percent}%`;
        $("mRss").textContent = `${msg.rss_mb} MB`;
        $("mAvail").textContent = `${msg.available_gb} GB`;
      } else if (msg.type === "error") {
        appendTranscript("durga", `Error: ${msg.message}`);
      }
    };

    ws.onclose = (ev) => {
      stopMicrophone();
      stopPlayback();
      setSessionUiActive(false);
      setStatus(ev.reason ? `Closed (${ev.reason})` : "Disconnected", "idle");
      ws = null;
    };
  }

  function endSession() {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "stop" }));
      ws.close();
    }
    stopMicrophone();
    stopPlayback();
    setSessionUiActive(false);
  }

  $("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.classList.add("hidden");
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: $("tokenInput").value }),
    });
    if (!res.ok) {
      authError.textContent = res.status === 429 ? "Too many attempts. Wait a minute." : "Invalid access token.";
      authError.classList.remove("hidden");
      return;
    }
    const data = await res.json();
    wsTicket = data.ws_token;
    $("tokenInput").value = "";
    authCard.classList.add("hidden");
    consoleGrid.classList.remove("hidden");
    logoutBtn.classList.remove("hidden");
    setStatus("Ready", "idle");
    await refreshStatus();
  });

  logoutBtn.addEventListener("click", async () => {
    endSession();
    wsTicket = null;
    await fetch("/api/auth/logout", { method: "POST" });
    consoleGrid.classList.add("hidden");
    logoutBtn.classList.add("hidden");
    authCard.classList.remove("hidden");
    setStatus("Disconnected", "idle");
  });

  $("speedRange").addEventListener("input", (e) => {
    $("speedVal").textContent = `${Number(e.target.value).toFixed(2)}×`;
  });

  $("startBtn").addEventListener("click", startSession);
  $("endBtn").addEventListener("click", endSession);
  $("pauseBtn").addEventListener("click", () => {
    paused = !paused;
    $("pauseBtn").textContent = paused ? "Resume" : "Pause";
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "pause", paused }));
    }
  });

  $("textForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const val = $("textInput").value.trim();
    if (!val || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "text", text: val }));
    $("textInput").value = "";
  });

  $("previewBtn").addEventListener("click", async () => {
    const res = await fetch("/api/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: $("previewText").value,
        speed: Number($("speedRange").value),
      }),
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const player = $("previewAudio");
    player.src = URL.createObjectURL(blob);
    player.play();
  });

  $("playSampleBtn").addEventListener("click", () => {
    const name = $("sampleSelect").value;
    if (!name) return;
    const player = $("previewAudio");
    player.src = `/api/samples/${encodeURIComponent(name)}`;
    player.play();
  });

  (async () => {
    const res = await fetch("/api/auth/check");
    if (res.ok) {
      const data = await res.json();
      if (data.authenticated) {
        authCard.classList.add("hidden");
        consoleGrid.classList.remove("hidden");
        logoutBtn.classList.remove("hidden");
        setStatus("Ready", "idle");
        await refreshStatus();
      }
    }
  })();
})();
