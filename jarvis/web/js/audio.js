/**
 * AudioEngine — handles subtle synthesized chimes, Web Audio TTS playback with
 * live amplitude analysis (drives the SkyOrb), microphone RMS metering, and
 * continuous hands-free "Jarvis" wake-word recognition via SpeechRecognition.
 */
class AudioEngine {
  constructor({ onAmplitude, onStateHint }) {
    this.onAmplitude = onAmplitude || (() => {});
    this.onStateHint = onStateHint || (() => {});

    this.ctx = null;
    this.currentAudio = null;
    this.currentSource = null;
    this.analyser = null;
    this.ampRaf = null;
    this.isSpeaking = false;

    this.micStream = null;
    this.micAnalyser = null;
    this.micRaf = null;

    this.chimesEnabled = true;
    this.SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  }

  _ensureCtx() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) this.ctx = new AC();
    }
    if (this.ctx && this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  playChime(kind = "wake") {
    if (!this.chimesEnabled) return;
    const ctx = this._ensureCtx();
    if (!ctx) return;

    const now = ctx.currentTime;
    const patterns = {
      wake: [
        { f: 523.25, t: 0, d: 0.14, g: 0.08 },
        { f: 783.99, t: 0.08, d: 0.22, g: 0.09 },
      ],
      done: [{ f: 659.25, t: 0, d: 0.12, g: 0.06 }],
      timer: [
        { f: 587.33, t: 0, d: 0.18, g: 0.1 },
        { f: 783.99, t: 0.16, d: 0.18, g: 0.1 },
        { f: 1046.5, t: 0.32, d: 0.35, g: 0.1 },
      ],
      error: [
        { f: 293.66, t: 0, d: 0.15, g: 0.07 },
        { f: 246.94, t: 0.12, d: 0.2, g: 0.07 },
      ],
    };

    for (const note of patterns[kind] || patterns.wake) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(note.f, now + note.t);
      gain.gain.setValueAtTime(0.0001, now + note.t);
      gain.gain.exponentialRampToValueAtTime(note.g, now + note.t + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + note.t + note.d);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + note.t);
      osc.stop(now + note.t + note.d + 0.02);
    }
  }

  stopSpeaking() {
    if (this.ampRaf) {
      cancelAnimationFrame(this.ampRaf);
      this.ampRaf = null;
    }
    if (this.currentAudio) {
      this.currentAudio.pause();
      this.currentAudio.src = "";
      this.currentAudio = null;
    }
    if (this.currentSource) {
      try { this.currentSource.disconnect(); } catch {}
      this.currentSource = null;
    }
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    this.isSpeaking = false;
    this.onAmplitude(0);
  }

  async playBase64Audio(base64, mimeType = "audio/mpeg", onEnd = () => {}) {
    this.stopSpeaking();
    const byteStr = atob(base64);
    const bytes = new Uint8Array(byteStr.length);
    for (let i = 0; i < byteStr.length; i++) bytes[i] = byteStr.charCodeAt(i);
    const blob = new Blob([bytes], { type: mimeType });
    const url = URL.createObjectURL(blob);

    const audio = new Audio(url);
    audio.crossOrigin = "anonymous";
    this.currentAudio = audio;
    this.isSpeaking = true;

    const ctx = this._ensureCtx();
    if (ctx) {
      try {
        const src = ctx.createMediaElementSource(audio);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        analyser.smoothingTimeConstant = 0.72;
        src.connect(analyser);
        analyser.connect(ctx.destination);
        this.currentSource = src;
        this.analyser = analyser;

        const data = new Uint8Array(analyser.frequencyBinCount);
        const pump = () => {
          if (!this.isSpeaking) return;
          analyser.getByteFrequencyData(data);
          let sum = 0;
          for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
          const rms = Math.sqrt(sum / data.length) / 255;
          this.onAmplitude(Math.min(1, rms * 2.4));
          this.ampRaf = requestAnimationFrame(pump);
        };
        this.ampRaf = requestAnimationFrame(pump);
      } catch {
        // Fallback gentle synthetic pulse if analyser cannot attach
        this._pulseSynthetic();
      }
    } else {
      this._pulseSynthetic();
    }

    return new Promise((resolve) => {
      const cleanup = () => {
        URL.revokeObjectURL(url);
        this.isSpeaking = false;
        if (this.ampRaf) {
          cancelAnimationFrame(this.ampRaf);
          this.ampRaf = null;
        }
        this.onAmplitude(0);
        onEnd();
        resolve();
      };
      audio.addEventListener("ended", cleanup, { once: true });
      audio.addEventListener("error", cleanup, { once: true });
      audio.play().catch(cleanup);
    });
  }

  speakWithBrowser(text, onEnd = () => {}) {
    this.stopSpeaking();
    if (!("speechSynthesis" in window) || !text) {
      onEnd();
      return;
    }
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 1.02;
    utter.pitch = 1.0;

    // Pick a warm natural voice if available
    const voices = window.speechSynthesis.getVoices();
    const preferred =
      voices.find((v) => /Ava|Samantha|Aria|Natural|Google US English/i.test(v.name)) ||
      voices.find((v) => v.lang && v.lang.startsWith("en"));
    if (preferred) utter.voice = preferred;

    this.isSpeaking = true;
    this._pulseSynthetic();
    utter.onend = () => {
      this.isSpeaking = false;
      if (this.ampRaf) cancelAnimationFrame(this.ampRaf);
      this.onAmplitude(0);
      onEnd();
    };
    utter.onerror = utter.onend;
    window.speechSynthesis.speak(utter);
  }

  _pulseSynthetic() {
    const start = performance.now();
    const step = (now) => {
      if (!this.isSpeaking) return;
      const t = (now - start) / 1000;
      const fake = 0.25 + Math.abs(Math.sin(t * 7.5)) * 0.35 + Math.abs(Math.sin(t * 13)) * 0.15;
      this.onAmplitude(Math.min(1, fake));
      this.ampRaf = requestAnimationFrame(step);
    };
    this.ampRaf = requestAnimationFrame(step);
  }

  async startMicMeter() {
    if (this.micStream || !navigator.mediaDevices?.getUserMedia) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ctx = this._ensureCtx();
      if (!ctx) return;
      this.micStream = stream;
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      this.micAnalyser = analyser;
      const data = new Uint8Array(analyser.frequencyBinCount);
      const pump = () => {
        if (!this.micStream) return;
        analyser.getByteFrequencyData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
        const rms = Math.sqrt(sum / data.length) / 255;
        if (!this.isSpeaking) {
          this.onAmplitude(Math.min(1, rms * 3.0));
        }
        this.micRaf = requestAnimationFrame(pump);
      };
      this.micRaf = requestAnimationFrame(pump);
    } catch {
      this.onStateHint("Microphone permission denied");
    }
  }

  stopMicMeter() {
    if (this.micRaf) {
      cancelAnimationFrame(this.micRaf);
      this.micRaf = null;
    }
    if (this.micStream) {
      this.micStream.getTracks().forEach((t) => t.stop());
      this.micStream = null;
    }
    this.micAnalyser = null;
    if (!this.isSpeaking) this.onAmplitude(0);
  }

  stripWakeWord(transcript, wakeWord = "jarvis") {
    const raw = (transcript || "").trim();
    if (!raw) return { triggered: false, command: "" };

    const variants = [wakeWord.toLowerCase(), "jarvis", "jervis", "jarvus", "jarviss"];
    const unique = [...new Set(variants.filter(Boolean))];
    const escaped = unique.map((v) => v.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
    const regex = new RegExp(`(?:^|\\b)(?:hey|hi|ok|okay|yo|hello)?[\\s,]*(?:${escaped})\\b[\\s,.:!?]*(.*)$`, "i");
    const match = raw.match(regex);
    if (!match) return { triggered: false, command: raw };
    return { triggered: true, command: (match[1] || "").trim() };
  }
}

window.AudioEngine = AudioEngine;
