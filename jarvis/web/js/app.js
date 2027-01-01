/**
 * Jarvis Web Orb UI controller:
 * Connects to FastAPI WebSocket, runs hands-free "Jarvis" wake-word mode &
 * continuous Sky-style voice conversation, drives SkyOrb states, and manages drawers.
 */
(() => {
  const el = {
    providerLabel: document.getElementById("provider-label"),
    orbCanvas: document.getElementById("sky-orb"),
    orbTrigger: document.getElementById("orb-trigger"),
    statusCaption: document.getElementById("status-caption"),
    liveSubtitle: document.getElementById("live-subtitle"),
    confirmBar: document.getElementById("confirm-bar"),
    confirmPrompt: document.getElementById("confirm-prompt"),
    btnConfirmYes: document.getElementById("btn-confirm-yes"),
    btnConfirmNo: document.getElementById("btn-confirm-no"),
    actionToast: document.getElementById("action-toast"),
    activeTimerStrip: document.getElementById("active-timer-strip"),
    timerBadge: document.getElementById("timer-badge"),

    btnWakeToggle: document.getElementById("btn-wake-toggle"),
    btnMic: document.getElementById("btn-mic"),
    micIconIdle: document.getElementById("mic-icon-idle"),
    micIconStop: document.getElementById("mic-icon-stop"),
    commandForm: document.getElementById("command-form"),
    commandInput: document.getElementById("command-input"),
    btnReset: document.getElementById("btn-reset"),
    dockHint: document.getElementById("dock-hint"),

    btnOpenActivity: document.getElementById("btn-open-activity"),
    btnOpenWorkspace: document.getElementById("btn-open-workspace"),
    btnOpenSettings: document.getElementById("btn-open-settings"),
    btnToggleTheme: document.getElementById("btn-toggle-theme"),
    themeSun: document.getElementById("theme-icon-sun"),
    themeMoon: document.getElementById("theme-icon-moon"),
    scrim: document.getElementById("drawer-scrim"),

    transcriptList: document.getElementById("transcript-list"),
    workspaceTimers: document.getElementById("workspace-timers"),
    workspaceReminders: document.getElementById("workspace-reminders"),
    workspaceNotes: document.getElementById("workspace-notes"),
    reminderForm: document.getElementById("reminder-form"),
    reminderInput: document.getElementById("reminder-input"),
    noteForm: document.getElementById("note-form"),
    noteTitleInput: document.getElementById("note-title-input"),
    noteContentInput: document.getElementById("note-content-input"),

    settingsForm: document.getElementById("settings-form"),
    settingProvider: document.getElementById("setting-provider"),
    settingTtsProvider: document.getElementById("setting-tts-provider"),
    settingEdgeVoice: document.getElementById("setting-edge-voice"),
    settingOpenaiVoice: document.getElementById("setting-openai-voice"),
    settingWakeWord: document.getElementById("setting-wake-word"),
    settingUserName: document.getElementById("setting-user-name"),
    settingDefaultCity: document.getElementById("setting-default-city"),
    settingContinuous: document.getElementById("setting-continuous"),
    settingChimes: document.getElementById("setting-chimes"),
    settingsStatus: document.getElementById("settings-status"),
    providerStatusList: document.getElementById("provider-status-list"),
    toolsCount: document.getElementById("tools-count"),
    toolsCatalog: document.getElementById("tools-catalog"),
  };

  const orb = new window.SkyOrb(el.orbCanvas);
  const audio = new window.AudioEngine({
    onAmplitude: (level) => orb.setAmplitude(level),
    onStateHint: (msg) => setStatus("error", msg),
  });

  const state = {
    mode: "idle", // idle | wake-standby | listening | thinking | speaking | confirm | error
    wakeEnabled: false,
    recognition: null,
    recognitionActive: false,
    awaitingCommand: false,
    commandTimeout: null,
    continuous: true,
    wakeWord: "jarvis",
    pendingConfirmationId: null,
    timers: [],
    toastTimer: null,
    ws: null,
    reconnectTimer: null,
  };

  /* -------------------- Theme -------------------- */
  const savedTheme = localStorage.getItem("jarvis-theme") || "light";
  applyTheme(savedTheme);

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("jarvis-theme", theme);
    el.themeSun.classList.toggle("hidden", theme === "dark");
    el.themeMoon.classList.toggle("hidden", theme !== "dark");
  }

  el.btnToggleTheme.addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    applyTheme(next);
  });

  /* -------------------- UI State Helpers -------------------- */
  function setStatus(mode, caption, subtitle = null, isInterim = false) {
    state.mode = mode;
    const orbState = mode === "wake-standby" ? "idle" : mode;
    orb.setState(orbState);

    el.statusCaption.textContent = caption;
    el.statusCaption.className = "status-caption";
    if (mode === "listening" || mode === "thinking" || mode === "speaking") {
      el.statusCaption.classList.add("active");
    } else if (mode === "confirm") {
      el.statusCaption.classList.add("confirm");
    } else if (mode === "error") {
      el.statusCaption.classList.add("error");
    }

    if (subtitle !== null) {
      el.liveSubtitle.textContent = subtitle;
      el.liveSubtitle.classList.toggle("interim", Boolean(isInterim));
    }

    const activeMic = mode === "listening" || mode === "speaking";
    el.btnMic.classList.toggle("is-active", activeMic);
    el.micIconIdle.classList.toggle("hidden", mode === "speaking");
    el.micIconStop.classList.toggle("hidden", mode !== "speaking");
  }

  function showToast(text) {
    el.actionToast.textContent = text;
    el.actionToast.classList.remove("hidden");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.actionToast.classList.add("hidden"), 4200);
  }

  function appendTranscript(role, text, meta = "") {
    const row = document.createElement("div");
    row.className = `msg-row ${role}`;
    const label = document.createElement("span");
    label.className = "msg-meta";
    label.textContent = meta || (role === "user" ? "You" : "Jarvis");
    const body = document.createElement("div");
    body.className = "msg-text";
    body.textContent = text;
    row.append(label, body);
    el.transcriptList.appendChild(row);
    el.transcriptList.scrollTop = el.transcriptList.scrollHeight;
  }

  function appendActionLog(action) {
    const row = document.createElement("div");
    row.className = "action-row";
    const left = document.createElement("div");
    left.style.display = "flex";
    left.style.alignItems = "center";
    left.style.gap = "8px";
    const dot = document.createElement("span");
    dot.className = `action-dot ${action.ok ? "" : "err"}`;
    const name = document.createElement("span");
    name.className = "action-name";
    name.textContent = action.name;
    left.append(dot, name);
    const ms = document.createElement("span");
    ms.textContent = `${Math.round(action.duration_ms || 0)} ms`;
    row.append(left, ms);
    el.transcriptList.appendChild(row);
    el.transcriptList.scrollTop = el.transcriptList.scrollHeight;
  }

  function returnToIdle() {
    if (state.pendingConfirmationId) {
      setStatus("confirm", "Waiting for your confirmation");
      return;
    }
    if (state.wakeEnabled) {
      setStatus("wake-standby", `Say “${capitalize(state.wakeWord)}” to wake`);
      ensureRecognitionRunning();
    } else {
      setStatus("idle", "Tap the orb or enable wake word");
      audio.stopMicMeter();
    }
  }

  function capitalize(str) {
    return str ? str.charAt(0).toUpperCase() + str.slice(1) : "Jarvis";
  }

  /* -------------------- WebSocket -------------------- */
  function connectWebSocket() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws`);
    state.ws = ws;

    ws.addEventListener("open", () => {
      clearTimeout(state.reconnectTimer);
    });

    ws.addEventListener("message", (event) => {
      try {
        handleServerEvent(JSON.parse(event.data));
      } catch {
        // ignore malformed frames
      }
    });

    ws.addEventListener("close", () => {
      el.providerLabel.textContent = "reconnecting…";
      state.reconnectTimer = setTimeout(connectWebSocket, 1800);
    });
  }

  function sendWs(payload) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  async function sendCommand(rawText) {
    const text = (rawText || "").trim();
    if (!text) return;

    audio.stopSpeaking();
    clearTimeout(state.commandTimeout);
    state.awaitingCommand = false;
    el.confirmBar.classList.add("hidden");

    appendTranscript("user", text);
    setStatus("thinking", "Thinking…", text, true);

    if (!sendWs({ type: "command", text, with_audio: true })) {
      // Fallback to REST if socket is momentarily reconnecting
      try {
        const res = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, with_audio: true }),
        });
        const data = await res.json();
        handleServerEvent({ type: "response", ...data });
      } catch {
        setStatus("error", "Couldn't reach Jarvis backend");
        audio.playChime("error");
      }
    }
  }

  async function handleServerEvent(msg) {
    if (msg.type === "ready" || msg.type === "settings") {
      el.providerLabel.textContent =
        msg.active_provider === "fallback" ? "offline router" : msg.active_provider;
      if (msg.settings?.wake_word) {
        state.wakeWord = msg.settings.wake_word;
        el.dockHint.textContent = `Press Space or say “${capitalize(state.wakeWord)}” when wake word is on`;
      }
      if (Array.isArray(msg.timers)) {
        state.timers = msg.timers;
        renderTimers();
      }
      return;
    }

    if (msg.type === "state" && msg.state === "thinking") {
      setStatus("thinking", "Thinking…");
      return;
    }

    if (msg.type === "action" && msg.action) {
      appendActionLog(msg.action);
      showToast(`${msg.action.name.replace(/_/g, " ")} • ${msg.action.ok ? "done" : "needs attention"}`);
      if (["set_timer", "cancel_timer", "take_note", "add_reminder", "complete_reminder"].includes(msg.action.name)) {
        refreshWorkspace();
      }
      return;
    }

    if (msg.type === "wake") {
      triggerWakeActivation();
      return;
    }

    if (msg.type === "timer_complete") {
      audio.playChime("timer");
      showToast(`⏰ ${msg.message}`);
      appendTranscript("assistant", msg.message, "Timer");
      refreshWorkspace();
      await speakReply(msg.message, msg.audio_b64, msg.audio_mime, msg.tts_provider, false);
      return;
    }

    if (msg.type === "reset_done") {
      el.transcriptList.innerHTML = "";
      el.liveSubtitle.textContent = "";
      showToast("Conversation cleared");
      returnToIdle();
      return;
    }

    if (msg.type === "response") {
      const reply = msg.reply || "";
      if (msg.provider) {
        el.providerLabel.textContent = msg.provider === "fallback" ? "offline router" : msg.provider;
      }
      if (reply) {
        appendTranscript("assistant", reply, `Jarvis · ${msg.provider || "auto"}`);
      }

      if (msg.pending_confirmation) {
        state.pendingConfirmationId = msg.pending_confirmation.id;
        el.confirmPrompt.textContent = msg.pending_confirmation.prompt;
        el.confirmBar.classList.remove("hidden");
        setStatus("confirm", "Please confirm", reply);
        await speakReply(reply, msg.audio_b64, msg.audio_mime, msg.tts_provider, false, true);
        return;
      }

      state.pendingConfirmationId = null;
      el.confirmBar.classList.add("hidden");
      await speakReply(reply, msg.audio_b64, msg.audio_mime, msg.tts_provider, state.continuous && state.wakeEnabled);
    }
  }

  async function speakReply(text, audioB64, mimeType, ttsProvider, followUp = false, keepConfirm = false) {
    if (!text) {
      returnToIdle();
      return;
    }
    if (!keepConfirm) {
      setStatus("speaking", "Speaking…", text);
    }

    // Pause SpeechRecognition briefly so Jarvis doesn't hear itself on speakers
    const shouldResumeWake = state.wakeEnabled;
    if (state.recognition && state.recognitionActive && !audioB64) {
      try { state.recognition.stop(); } catch {}
    } else if (state.recognition && state.recognitionActive) {
      try { state.recognition.stop(); } catch {}
    }

    const afterSpeech = () => {
      if (keepConfirm && state.pendingConfirmationId) {
        setStatus("confirm", "Say Yes or No, or click below", text);
        if (shouldResumeWake) startCommandCapture();
        return;
      }
      if (followUp && shouldResumeWake) {
        startCommandCapture();
      } else {
        returnToIdle();
      }
    };

    if (audioB64 && ttsProvider !== "browser") {
      await audio.playBase64Audio(audioB64, mimeType, afterSpeech);
    } else {
      audio.speakWithBrowser(text, afterSpeech);
    }
  }

  /* -------------------- SpeechRecognition & Wake Word -------------------- */
  function setupRecognition() {
    if (!audio.SpeechRecognition || state.recognition) return state.recognition;
    const rec = new audio.SpeechRecognition();
    rec.lang = navigator.language || "en-US";
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;

    rec.onstart = () => {
      state.recognitionActive = true;
    };

    rec.onresult = (event) => {
      let interim = "";
      let finalChunk = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const res = event.results[i];
        if (res.isFinal) finalChunk += res[0].transcript;
        else interim += res[0].transcript;
      }

      if (state.awaitingCommand) {
        if (interim) {
          setStatus("listening", "Listening…", interim.trim(), true);
        }
        if (finalChunk.trim()) {
          const cleaned = finalChunk.trim();
          const stripped = audio.stripWakeWord(cleaned, state.wakeWord);
          const cmd = stripped.triggered && stripped.command ? stripped.command : cleaned;
          sendCommand(cmd);
        }
        return;
      }

      // Passive wake-word standby mode
      const heard = (finalChunk || interim).trim();
      if (!heard) return;
      const wake = audio.stripWakeWord(heard, state.wakeWord);
      if (wake.triggered) {
        if (finalChunk && wake.command) {
          audio.playChime("wake");
          sendCommand(wake.command);
        } else {
          triggerWakeActivation();
        }
      }
    };

    rec.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        state.wakeEnabled = false;
        el.btnWakeToggle.classList.remove("is-on");
        el.btnWakeToggle.setAttribute("aria-pressed", "false");
        setStatus("error", "Microphone access was blocked by the browser");
      }
    };

    rec.onend = () => {
      state.recognitionActive = false;
      if (!audio.isSpeaking && (state.wakeEnabled || state.awaitingCommand)) {
        setTimeout(() => {
          if (!audio.isSpeaking && (state.wakeEnabled || state.awaitingCommand)) {
            ensureRecognitionRunning();
          }
        }, 250);
      }
    };

    state.recognition = rec;
    return rec;
  }

  function ensureRecognitionRunning() {
    if (!audio.SpeechRecognition) return false;
    const rec = setupRecognition();
    if (!rec || state.recognitionActive) return true;
    try {
      rec.start();
      return true;
    } catch {
      return false;
    }
  }

  function triggerWakeActivation() {
    audio.stopSpeaking();
    audio.playChime("wake");
    startCommandCapture();
  }

  function startCommandCapture() {
    if (!audio.SpeechRecognition) {
      showToast("Voice input needs Chrome or Edge — you can type commands below!");
      el.commandInput.focus();
      return;
    }
    state.awaitingCommand = true;
    setStatus("listening", "Listening…", "", true);
    audio.startMicMeter();
    ensureRecognitionRunning();

    clearTimeout(state.commandTimeout);
    state.commandTimeout = setTimeout(() => {
      if (state.awaitingCommand) {
        state.awaitingCommand = false;
        returnToIdle();
      }
    }, 10000);
  }

  function toggleWakeWord() {
    if (!audio.SpeechRecognition) {
      showToast("Wake-word listening works best in Chrome or Edge.");
      return;
    }
    state.wakeEnabled = !state.wakeEnabled;
    el.btnWakeToggle.classList.toggle("is-on", state.wakeEnabled);
    el.btnWakeToggle.setAttribute("aria-pressed", String(state.wakeEnabled));

    if (state.wakeEnabled) {
      audio.playChime("wake");
      audio.startMicMeter();
      ensureRecognitionRunning();
      setStatus("wake-standby", `Say “${capitalize(state.wakeWord)}” to wake`);
      showToast(`Wake word active — say “${capitalize(state.wakeWord)}”`);
    } else {
      state.awaitingCommand = false;
      clearTimeout(state.commandTimeout);
      if (state.recognition && state.recognitionActive) {
        try { state.recognition.stop(); } catch {}
      }
      audio.stopMicMeter();
      returnToIdle();
      showToast("Wake word paused");
    }
  }

  function handlePrimaryTalkAction() {
    if (audio.isSpeaking || state.mode === "speaking") {
      // Barge-in interrupt!
      audio.stopSpeaking();
      startCommandCapture();
      return;
    }
    if (state.awaitingCommand) {
      state.awaitingCommand = false;
      clearTimeout(state.commandTimeout);
      returnToIdle();
      return;
    }
    triggerWakeActivation();
  }

  /* -------------------- Wire Core Controls -------------------- */
  el.orbTrigger.addEventListener("click", handlePrimaryTalkAction);
  el.btnMic.addEventListener("click", handlePrimaryTalkAction);
  el.btnWakeToggle.addEventListener("click", toggleWakeWord);

  el.commandForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = el.commandInput.value.trim();
    if (!text) return;
    el.commandInput.value = "";
    sendCommand(text);
  });

  el.btnReset.addEventListener("click", () => {
    audio.stopSpeaking();
    state.pendingConfirmationId = null;
    el.confirmBar.classList.add("hidden");
    if (!sendWs({ type: "reset" })) {
      fetch("/api/reset", { method: "POST" }).then(() => {
        el.transcriptList.innerHTML = "";
        el.liveSubtitle.textContent = "";
        returnToIdle();
      });
    }
  });

  el.btnConfirmYes.addEventListener("click", () => {
    if (!state.pendingConfirmationId) return;
    const cid = state.pendingConfirmationId;
    state.pendingConfirmationId = null;
    el.confirmBar.classList.add("hidden");
    sendWs({ type: "confirm", id: cid, approved: true });
  });

  el.btnConfirmNo.addEventListener("click", () => {
    if (!state.pendingConfirmationId) return;
    const cid = state.pendingConfirmationId;
    state.pendingConfirmationId = null;
    el.confirmBar.classList.add("hidden");
    sendWs({ type: "confirm", id: cid, approved: false });
  });

  document.addEventListener("keydown", (e) => {
    const tag = (document.activeElement?.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    if (e.code === "Space") {
      e.preventDefault();
      handlePrimaryTalkAction();
    } else if (e.code === "Escape") {
      closeAllDrawers();
      if (audio.isSpeaking) {
        audio.stopSpeaking();
        returnToIdle();
      }
    }
  });

  /* -------------------- Drawers -------------------- */
  function openDrawer(id) {
    closeAllDrawers();
    el.scrim.classList.remove("hidden");
    document.getElementById(id)?.classList.remove("hidden");
    if (id === "drawer-workspace") refreshWorkspace();
    if (id === "drawer-settings") loadStatusAndSettings();
  }

  function closeAllDrawers() {
    el.scrim.classList.add("hidden");
    document.querySelectorAll(".drawer").forEach((d) => d.classList.add("hidden"));
  }

  el.btnOpenActivity.addEventListener("click", () => openDrawer("drawer-activity"));
  el.btnOpenWorkspace.addEventListener("click", () => openDrawer("drawer-workspace"));
  el.btnOpenSettings.addEventListener("click", () => openDrawer("drawer-settings"));
  el.scrim.addEventListener("click", closeAllDrawers);
  document.querySelectorAll(".drawer-close").forEach((btn) =>
    btn.addEventListener("click", closeAllDrawers)
  );

  document.querySelectorAll(".chip[data-prompt]").forEach((chip) => {
    chip.addEventListener("click", () => {
      closeAllDrawers();
      sendCommand(chip.getAttribute("data-prompt"));
    });
  });

  /* -------------------- Workspace (Timers, Reminders, Notes) -------------------- */
  function formatSecs(total) {
    const s = Math.max(0, Math.round(total));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${h}:${pad(m)}:${pad(rem)}` : `${pad(m)}:${pad(rem)}`;
  }

  function renderTimers() {
    const now = Date.now() / 1000;
    state.timers = state.timers.filter((t) => t.ends_at > now);

    const count = state.timers.length;
    el.timerBadge.textContent = String(count);
    el.timerBadge.classList.toggle("hidden", count === 0);
    el.activeTimerStrip.classList.toggle("hidden", count === 0);
    el.activeTimerStrip.innerHTML = "";
    el.workspaceTimers.innerHTML = "";

    if (!count) {
      el.workspaceTimers.innerHTML = `<p class="empty-state">No active timers.</p>`;
      return;
    }

    for (const timer of state.timers) {
      const rem = formatSecs(timer.ends_at - now);
      const chip = document.createElement("div");
      chip.className = "timer-chip";
      chip.textContent = `${timer.label} · ${rem}`;
      el.activeTimerStrip.appendChild(chip);

      const row = document.createElement("div");
      row.className = "item-row";
      row.innerHTML = `<div class="item-row-main"><div class="item-title"></div><div class="item-sub"></div></div>`;
      row.querySelector(".item-title").textContent = timer.label;
      row.querySelector(".item-sub").textContent = `${rem} remaining`;
      const cancelBtn = document.createElement("button");
      cancelBtn.className = "mini-btn";
      cancelBtn.textContent = "Cancel";
      cancelBtn.addEventListener("click", async () => {
        await fetch(`/api/timers/${timer.id}`, { method: "DELETE" });
        refreshWorkspace();
      });
      row.appendChild(cancelBtn);
      el.workspaceTimers.appendChild(row);
    }
  }

  setInterval(renderTimers, 1000);

  async function refreshWorkspace() {
    try {
      const res = await fetch("/api/workspace");
      const data = await res.json();
      state.timers = data.timers || [];
      renderTimers();

      // Reminders
      el.workspaceReminders.innerHTML = "";
      const reminders = data.reminders || [];
      if (!reminders.length) {
        el.workspaceReminders.innerHTML = `<p class="empty-state">No open reminders.</p>`;
      } else {
        for (const r of reminders) {
          const row = document.createElement("div");
          row.className = "item-row";
          const main = document.createElement("div");
          main.className = "item-row-main";
          const title = document.createElement("div");
          title.className = "item-title";
          title.textContent = r.text;
          main.appendChild(title);
          const done = document.createElement("button");
          done.className = "mini-btn";
          done.textContent = "Done";
          done.addEventListener("click", async () => {
            await fetch(`/api/reminders/${r.id}/complete`, { method: "POST" });
            refreshWorkspace();
          });
          row.append(main, done);
          el.workspaceReminders.appendChild(row);
        }
      }

      // Notes
      el.workspaceNotes.innerHTML = "";
      const notes = data.notes || [];
      if (!notes.length) {
        el.workspaceNotes.innerHTML = `<p class="empty-state">No notes yet.</p>`;
      } else {
        for (const n of notes) {
          const row = document.createElement("div");
          row.className = "item-row";
          const main = document.createElement("div");
          main.className = "item-row-main";
          const title = document.createElement("div");
          title.className = "item-title";
          title.textContent = n.title;
          const sub = document.createElement("div");
          sub.className = "item-sub";
          sub.textContent = n.content;
          main.append(title, sub);
          const del = document.createElement("button");
          del.className = "mini-btn";
          del.textContent = "Delete";
          del.addEventListener("click", async () => {
            await fetch(`/api/notes/${n.id}`, { method: "DELETE" });
            refreshWorkspace();
          });
          row.append(main, del);
          el.workspaceNotes.appendChild(row);
        }
      }
    } catch {
      // ignore transient error
    }
  }

  el.reminderForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = el.reminderInput.value.trim();
    if (!text) return;
    await fetch("/api/reminders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    el.reminderInput.value = "";
    refreshWorkspace();
  });

  el.noteForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const content = el.noteContentInput.value.trim();
    if (!content) return;
    const title = el.noteTitleInput.value.trim() || "Quick Note";
    await fetch("/api/notes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, content }),
    });
    el.noteTitleInput.value = "";
    el.noteContentInput.value = "";
    refreshWorkspace();
  });

  /* -------------------- Settings -------------------- */
  async function loadStatusAndSettings() {
    try {
      const [statusRes, toolsRes] = await Promise.all([
        fetch("/api/status"),
        fetch("/api/tools"),
      ]);
      if (!statusRes.ok || !toolsRes.ok) {
        throw new Error(`HTTP ${statusRes.status}/${toolsRes.status}`);
      }
      const status = await statusRes.json();
      const toolsData = await toolsRes.json();
      el.settingsStatus.textContent = "";
      const s = status.settings || {};

      el.providerLabel.textContent =
        status.active_provider === "fallback" ? "offline router" : status.active_provider;

      el.settingProvider.value = s.provider || "auto";
      el.settingTtsProvider.value = s.tts_provider || "edge";
      el.settingWakeWord.value = s.wake_word || "jarvis";
      el.settingUserName.value = s.user_name || "";
      el.settingDefaultCity.value = s.default_city || "";
      el.settingContinuous.checked = state.continuous;
      el.settingChimes.checked = audio.chimesEnabled;

      el.settingEdgeVoice.innerHTML = "";
      for (const v of status.edge_voices || []) {
        const opt = document.createElement("option");
        opt.value = v.id;
        opt.textContent = v.label;
        el.settingEdgeVoice.appendChild(opt);
      }
      el.settingEdgeVoice.value = s.edge_voice || "en-US-AvaNeural";

      el.settingOpenaiVoice.innerHTML = "";
      for (const v of status.openai_voices || []) {
        const opt = document.createElement("option");
        opt.value = v.id;
        opt.textContent = v.label;
        el.settingOpenaiVoice.appendChild(opt);
      }
      el.settingOpenaiVoice.value = s.openai_tts_voice || "nova";

      el.providerStatusList.innerHTML = "";
      const rows = [
        ["Active AI", status.active_provider],
        ["OpenAI key", s.openai_configured ? "Configured" : "Not set"],
        ["Gemini key", s.gemini_configured ? "Configured" : "Not set"],
        ["Local mic engine", status.local_wake_engine],
      ];
      for (const [label, value] of rows) {
        const div = document.createElement("div");
        div.className = "status-row";
        div.innerHTML = `<span>${label}</span><strong>${value}</strong>`;
        el.providerStatusList.appendChild(div);
      }

      const tools = toolsData.tools || [];
      el.toolsCount.textContent = String(tools.length);
      el.toolsCatalog.innerHTML = "";
      for (const tool of tools) {
        const tag = document.createElement("span");
        tag.className = "tool-tag";
        tag.textContent = tool.name.replace(/_/g, " ");
        el.toolsCatalog.appendChild(tag);
      }
    } catch {
      el.settingsStatus.textContent = "Could not load settings.";
    }
  }

  el.settingsForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    state.continuous = el.settingContinuous.checked;
    audio.chimesEnabled = el.settingChimes.checked;
    const updates = {
      provider: el.settingProvider.value,
      tts_provider: el.settingTtsProvider.value,
      edge_voice: el.settingEdgeVoice.value,
      openai_tts_voice: el.settingOpenaiVoice.value,
      wake_word: el.settingWakeWord.value.trim() || "jarvis",
      user_name: el.settingUserName.value.trim(),
      default_city: el.settingDefaultCity.value.trim(),
    };
    try {
      const res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ updates }),
      });
      const data = await res.json();
      state.wakeWord = data.settings?.wake_word || "jarvis";
      el.settingsStatus.textContent = "Preferences saved.";
      setTimeout(() => (el.settingsStatus.textContent = ""), 2500);
      loadStatusAndSettings();
      returnToIdle();
    } catch {
      el.settingsStatus.textContent = "Failed to save preferences.";
    }
  });

  /* -------------------- Boot -------------------- */
  connectWebSocket();
  loadStatusAndSettings();
  refreshWorkspace();
  if (!audio.SpeechRecognition) {
    el.dockHint.textContent = "Type a command below (voice wake word works in Chrome/Edge)";
  }
})();
