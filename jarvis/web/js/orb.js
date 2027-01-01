/**
 * SkyOrb — organic fluid Canvas 2D voice orb inspired by OpenAI's Sky Voice Mode.
 * Reacts smoothly to assistant state (idle, listening, thinking, speaking, confirm, error)
 * and live audio amplitude from microphone input or Web Audio TTS playback.
 */
class SkyOrb {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.state = "idle";
    this.targetAmp = 0;
    this.smoothAmp = 0;
    this.phase = 0;
    this.rafId = null;
    this.lastTime = performance.now();

    // Smoothly interpolated RGB palettes per state (Sky cerulean core palette)
    this.palettes = {
      idle: {
        core: [130, 206, 255],
        mid: [42, 148, 232],
        deep: [15, 92, 168],
        glow: [82, 178, 248],
      },
      listening: {
        core: [165, 226, 255],
        mid: [36, 162, 248],
        deep: [10, 108, 190],
        glow: [64, 190, 255],
      },
      thinking: {
        core: [186, 230, 255],
        mid: [58, 168, 226],
        deep: [18, 104, 152],
        glow: [96, 198, 238],
      },
      speaking: {
        core: [215, 242, 255],
        mid: [28, 148, 238],
        deep: [12, 86, 166],
        glow: [78, 188, 255],
      },
      confirm: {
        core: [255, 228, 172],
        mid: [232, 152, 42],
        deep: [176, 98, 16],
        glow: [245, 172, 66],
      },
      error: {
        core: [255, 196, 196],
        mid: [226, 92, 92],
        deep: [162, 48, 52],
        glow: [232, 104, 104],
      },
    };

    this.current = structuredClone(this.palettes.idle);
    this._resize();
    window.addEventListener("resize", () => this._resize());
    this.start();
  }

  _resize() {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const size = Math.max(200, Math.round((rect.width || 320) * dpr));
    if (this.canvas.width !== size || this.canvas.height !== size) {
      this.canvas.width = size;
      this.canvas.height = size;
    }
  }

  setState(nextState) {
    if (this.palettes[nextState]) {
      this.state = nextState;
    }
  }

  setAmplitude(level) {
    this.targetAmp = Math.max(0, Math.min(1, Number(level) || 0));
  }

  start() {
    if (this.rafId !== null) return;
    this.lastTime = performance.now();
    const tick = (now) => {
      const dt = Math.min(0.05, (now - this.lastTime) / 1000);
      this.lastTime = now;
      this._update(dt);
      this._draw();
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  _lerp(a, b, t) {
    return a + (b - a) * t;
  }

  _rgba(rgb, alpha) {
    return `rgba(${Math.round(rgb[0])}, ${Math.round(rgb[1])}, ${Math.round(rgb[2])}, ${alpha})`;
  }

  _update(dt) {
    const speedMap = {
      idle: 0.72,
      listening: 1.55,
      thinking: 2.35,
      speaking: 1.95,
      confirm: 1.05,
      error: 2.1,
    };
    this.phase += dt * (speedMap[this.state] || 1);

    const ampBlend = this.targetAmp > this.smoothAmp ? 0.28 : 0.11;
    this.smoothAmp = this._lerp(this.smoothAmp, this.targetAmp, ampBlend);

    const targetPal = this.palettes[this.state] || this.palettes.idle;
    const cBlend = Math.min(1, dt * 4.5);
    for (const key of ["core", "mid", "deep", "glow"]) {
      for (let i = 0; i < 3; i++) {
        this.current[key][i] = this._lerp(this.current[key][i], targetPal[key][i], cBlend);
      }
    }
  }

  _traceBlob(ctx, cx, cy, baseRadius, ampScale, freqShift, phaseOffset, points = 96) {
    ctx.beginPath();
    for (let i = 0; i <= points; i++) {
      const theta = (i / points) * Math.PI * 2;
      const w1 = Math.sin(theta * 2 + this.phase * 1.1 + phaseOffset);
      const w2 = Math.cos(theta * 3 - this.phase * 0.85 + freqShift);
      const w3 = Math.sin(theta * 5 + this.phase * 1.7 + phaseOffset * 0.7);
      const ripple = (w1 * 0.45 + w2 * 0.35 + w3 * 0.2) * ampScale;
      const r = baseRadius + ripple;
      const x = cx + Math.cos(theta) * r;
      const y = cy + Math.sin(theta) * r;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
  }

  _draw() {
    const ctx = this.ctx;
    const w = this.canvas.width;
    const h = this.canvas.height;
    const cx = w / 2;
    const cy = h / 2;
    const minDim = Math.min(w, h);

    ctx.clearRect(0, 0, w, h);

    const breath = Math.sin(this.phase * 0.9) * 0.025;
    const ampBoost =
      this.state === "speaking"
        ? this.smoothAmp * 0.14 + Math.sin(this.phase * 2.4) * 0.02
        : this.state === "listening"
          ? this.smoothAmp * 0.12 + 0.025
          : this.state === "thinking"
            ? 0.03
            : 0;

    const baseR = minDim * (0.315 + breath + ampBoost);
    const deform =
      this.state === "idle"
        ? minDim * 0.008
        : this.state === "thinking"
          ? minDim * 0.022
          : minDim * (0.012 + this.smoothAmp * 0.04);

    // 1. Soft ambient outer aura
    const aura = ctx.createRadialGradient(cx, cy, baseR * 0.45, cx, cy, baseR * 1.48);
    aura.addColorStop(0, this._rgba(this.current.glow, this.state === "idle" ? 0.22 : 0.36));
    aura.addColorStop(0.55, this._rgba(this.current.glow, 0.1));
    aura.addColorStop(1, this._rgba(this.current.glow, 0));
    ctx.fillStyle = aura;
    ctx.beginPath();
    ctx.arc(cx, cy, baseR * 1.5, 0, Math.PI * 2);
    ctx.fill();

    // 2. Subtle outer listening ripple ring
    if (this.state === "listening" || this.state === "speaking") {
      const rippleProgress = (this.phase * 0.32) % 1;
      const ringR = baseR * (1.04 + rippleProgress * 0.34 + this.smoothAmp * 0.12);
      const ringAlpha = (1 - rippleProgress) * (0.28 + this.smoothAmp * 0.25);
      ctx.strokeStyle = this._rgba(this.current.glow, ringAlpha);
      ctx.lineWidth = Math.max(1.5, minDim * 0.004);
      this._traceBlob(ctx, cx, cy, ringR, deform * 0.55, 0.8, 0.4, 72);
      ctx.stroke();
    }

    // 3. Main organic Sky sphere body
    ctx.save();
    this._traceBlob(ctx, cx, cy, baseR, deform, 0.0, 0.0, 96);
    ctx.clip();

    const bodyGrad = ctx.createRadialGradient(
      cx - baseR * 0.24,
      cy - baseR * 0.28,
      baseR * 0.08,
      cx,
      cy + baseR * 0.12,
      baseR * 1.2
    );
    bodyGrad.addColorStop(0, this._rgba(this.current.core, 0.98));
    bodyGrad.addColorStop(0.46, this._rgba(this.current.mid, 0.96));
    bodyGrad.addColorStop(1, this._rgba(this.current.deep, 1));
    ctx.fillStyle = bodyGrad;
    ctx.fillRect(0, 0, w, h);

    // 4. Layered drifting cloud/sky internal wisps (gives the living OpenAI Sky texture)
    ctx.globalCompositeOperation = "screen";
    for (let i = 0; i < 3; i++) {
      const orbitAngle = this.phase * (0.55 + i * 0.22) + i * 2.1;
      const wx = cx + Math.cos(orbitAngle) * baseR * (0.28 + i * 0.06);
      const wy = cy + Math.sin(orbitAngle * 1.15) * baseR * (0.24 + (i % 2) * 0.08);
      const wr = baseR * (0.68 - i * 0.08 + this.smoothAmp * 0.1);
      const wisp = ctx.createRadialGradient(wx, wy, 0, wx, wy, wr);
      const intensity = this.state === "thinking" ? 0.46 : 0.34 + this.smoothAmp * 0.22;
      wisp.addColorStop(0, `rgba(255, 255, 255, ${intensity})`);
      wisp.addColorStop(0.5, this._rgba(this.current.core, intensity * 0.45));
      wisp.addColorStop(1, "rgba(255, 255, 255, 0)");
      ctx.fillStyle = wisp;
      ctx.beginPath();
      ctx.arc(wx, wy, wr, 0, Math.PI * 2);
      ctx.fill();
    }

    // 5. Soft internal horizon swell (rotates gently when thinking)
    ctx.globalCompositeOperation = "source-over";
    const swellOffsetY = this.state === "speaking" ? Math.sin(this.phase * 3.1) * baseR * 0.14 : Math.cos(this.phase * 0.7) * baseR * 0.08;
    const swell = ctx.createRadialGradient(
      cx + baseR * 0.18,
      cy + baseR * 0.52 + swellOffsetY,
      baseR * 0.05,
      cx,
      cy + baseR * 0.2,
      baseR * 0.95
    );
    swell.addColorStop(0, "rgba(255, 255, 255, 0.32)");
    swell.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = swell;
    ctx.fillRect(0, 0, w, h);

    // 6. Specular ceramic highlight on upper curve
    const spec = ctx.createRadialGradient(
      cx - baseR * 0.3,
      cy - baseR * 0.36,
      0,
      cx - baseR * 0.26,
      cy - baseR * 0.3,
      baseR * 0.52
    );
    spec.addColorStop(0, "rgba(255, 255, 255, 0.62)");
    spec.addColorStop(0.4, "rgba(255, 255, 255, 0.16)");
    spec.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = spec;
    ctx.beginPath();
    ctx.arc(cx - baseR * 0.26, cy - baseR * 0.3, baseR * 0.52, 0, Math.PI * 2);
    ctx.fill();

    ctx.restore();

    // 7. Delicate translucent rim sheen
    ctx.strokeStyle = "rgba(255, 255, 255, 0.18)";
    ctx.lineWidth = Math.max(1, minDim * 0.0025);
    this._traceBlob(ctx, cx, cy, baseR, deform, 0.0, 0.0, 96);
    ctx.stroke();
  }
}

window.SkyOrb = SkyOrb;
