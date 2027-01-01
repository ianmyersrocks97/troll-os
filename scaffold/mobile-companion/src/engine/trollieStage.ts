import {
  blobShape,
  createGenieBody,
  formShape,
  model3DShape,
} from './upstream/body.mjs';
import { createAsciiFaceController } from './upstream/faces.mjs';
import { repertoire } from './upstream/morph3d.mjs';
import { entityStyle } from './upstream/pantheon-styles.mjs';
import {
  createStyleRippleState,
  paintRippleFrontier,
} from './upstream/style-ripple.mjs';
import genieForms from './upstream/genie-forms.json';
import { BlobPhysics } from './goo/blobPhysics';
import { SdfGooWebGLRenderer } from './goo/sdfGooRenderer';
import { FrameGovernor, type GovernorSnapshot } from './shaders/frameGovernor';
import type { ThermalDirective } from '../os/thermalAdapter';
import type { ConversationPhase, TransformationDirector, VisualCue } from './transformationDirector';

const FORM2D_MAP = new Map((genieForms as Array<{ id: string }>).map((f) => [f.id, f]));

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace('#', '');
  if (clean.length !== 6) return [111, 240, 218];
  return [
    parseInt(clean.slice(0, 2), 16),
    parseInt(clean.slice(2, 4), 16),
    parseInt(clean.slice(4, 6), 16),
  ];
}

export interface StageCallbacks {
  onLongPressMenu: () => void;
  onPoke: () => void;
}

/**
 * Unified Full-Screen Edge-to-Edge Trollie Stage.
 * - Layer 0 (WebGL2): Single-pass SDF Metaball Goo + 13 Pantheon shaders + voice nebula (context-loss safe).
 * - Layer 1 (2D Canvas): 251-model 2.5D Morph3D + 40 2D forms + Wisp + crisp Goo eyes (DPR-synced).
 * - Layer 2 (2D Canvas): Dedicated Dual-Wave Style Ripple canvas cleared independently so zero debris remains.
 */
export class TrollieStage {
  private webglCanvas: HTMLCanvasElement;
  private bodyCanvas: HTMLCanvasElement;
  private rippleCanvas: HTMLCanvasElement;
  private haloEl: HTMLElement | null;
  private director: TransformationDirector;
  private callbacks: StageCallbacks;

  private physics: BlobPhysics;
  private sdfRenderer: SdfGooWebGLRenderer;
  private governor: FrameGovernor;
  private body: ReturnType<typeof createGenieBody>;
  private face = createAsciiFaceController();
  private screenRipple = createStyleRippleState({ duration: 1.35 });

  private viewport = { width: window.innerWidth, height: window.innerHeight };
  private calm = false;
  private voiceEnergy = 0;
  private speaking = false;
  private lookTarget = { x: window.innerWidth * 0.5, y: window.innerHeight * 0.45, active: false };
  private lastStyleId = 'default';
  private lastEngineMode: string = 'goo';
  private rippleWasActive = false;
  private rafId = 0;
  private lastFrame = performance.now();
  private thermalMaxFps: 60 | 30 | 15 = 60;
  private thermalCardMode = false;
  private lastRenderAt = 0;
  private blobSeed = 0;
  private blobSeedTimer = 0;
  private blinkTimer = 2.8;
  private blinkProgress = 0;

  // Touch / long-press tracking (distance-based so touching Trollie still allows long-press!)
  private activePointers = new Map<number, { x: number; y: number }>();
  private longPressTimer: number | null = null;
  private pointerDownAt = { x: 0, y: 0, t: 0 };
  private maxPointerDrift = 0;
  private gestureConsumed = false;

  constructor(
    webglCanvas: HTMLCanvasElement,
    bodyCanvas: HTMLCanvasElement,
    rippleCanvas: HTMLCanvasElement,
    haloEl: HTMLElement | null,
    director: TransformationDirector,
    callbacks: StageCallbacks,
  ) {
    this.webglCanvas = webglCanvas;
    this.bodyCanvas = bodyCanvas;
    this.rippleCanvas = rippleCanvas;
    this.haloEl = haloEl;
    this.director = director;
    this.callbacks = callbacks;

    this.calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.physics = new BlobPhysics(this.viewport);
    this.sdfRenderer = new SdfGooWebGLRenderer(this.webglCanvas);
    this.governor = new FrameGovernor(
      this.sdfRenderer.supported,
      false,
      () => this.resize(),
    );
    this.body = createGenieBody({
      canvas: this.bodyCanvas,
      lean: matchMedia('(pointer: coarse)').matches,
      calm: () => this.calm,
    });

    this.director.subscribe((cue, phase) => this.applyCue(cue, phase));
    this.bindInputs();
    this.resize();
    this.applyCue(this.director.current, this.director.currentPhase);
  }

  public getGovernorSnapshot(): GovernorSnapshot {
    return this.governor.snapshot();
  }

  public setManualTier(tier: 0 | 1 | 2 | null): void {
    this.governor.setManualTier(tier);
    this.resize();
  }

  /**
   * Applies an ADPF Thermal Headroom directive from Android (`AdpfController`) to Trollie's live canvas:
   * - >0.85 (Light):    Cap UI at 30 FPS.
   * - >0.95 (Moderate): Pause 2.5D/3D animations and drop UI to a lightweight 2D card view.
   * - >1.00 (Severe):   Keep lightweight 2D card view at 15 FPS so LLM / PC offload has headroom.
   */
  public applyThermalDirective(directive: ThermalDirective): void {
    this.thermalMaxFps = directive.maxFps;
    this.thermalCardMode = directive.pause3DAndDropTo2DCard;
    if (directive.pause3DAndDropTo2DCard) {
      this.webglCanvas.style.opacity = '0';
    }
  }

  public setVoiceTelemetry(energy: number, speaking: boolean): void {
    this.voiceEnergy = Math.max(0, Math.min(1, energy));
    this.speaking = speaking;
    this.physics.setVoiceEnergy(this.voiceEnergy);
    this.face.talk(speaking && this.voiceEnergy > 0.04);
    if (speaking && this.voiceEnergy > 0.35) {
      this.body.stir(this.voiceEnergy * 0.6);
    }
  }

  public start(): void {
    this.lastFrame = performance.now();
    this.lastRenderAt = this.lastFrame;
    const tick = (now: number) => {
      const minStepMs = this.thermalMaxFps < 60 ? 1000 / this.thermalMaxFps : 0;
      if (minStepMs > 0 && now - this.lastRenderAt < minStepMs) {
        this.rafId = requestAnimationFrame(tick);
        return;
      }
      const frameMs = now - this.lastFrame;
      this.lastFrame = now;
      this.lastRenderAt = now;
      const dt = Math.min(0.04, Math.max(0.001, frameMs / 1000));
      // R4-7: Do NOT feed intentional thermal 30/15 FPS pacing (~33ms/66ms) into FrameGovernor,
      // otherwise warm spells trick the governor into permanently locking Tier 0!
      if (this.thermalMaxFps >= 60 && !this.thermalCardMode) {
        this.governor.recordFrame(frameMs);
      }
      if (this.thermalCardMode) {
        this.renderThermal2DCard();
      } else {
        this.stepAndRender(dt);
      }
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  private renderThermal2DCard(): void {
    const ctx = this.bodyCanvas.getContext('2d');
    if (!ctx) return;
    const w = this.viewport.width;
    const h = this.viewport.height;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.bodyCanvas.width, this.bodyCanvas.height);
    const scale = this.bodyCanvas.width / Math.max(1, w);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.fillStyle = 'rgba(15, 23, 42, 0.86)';
    const cw = Math.min(320, w * 0.82);
    const ch = 128;
    const cx = (w - cw) * 0.5;
    const cy = (h - ch) * 0.5;
    ctx.fillRect(cx, cy, cw, ch);
    ctx.strokeStyle = 'rgba(111, 240, 218, 0.55)';
    ctx.lineWidth = 2;
    ctx.strokeRect(cx, cy, cw, ch);
    ctx.fillStyle = '#e2f8f5';
    ctx.font = '600 16px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('Trollie · Thermal Saver (2D Card)', w * 0.5, cy + 48);
    ctx.fillStyle = '#94a3b8';
    ctx.font = '400 13px system-ui, sans-serif';
    ctx.fillText('2.5D/3D paused to preserve local inference clocks', w * 0.5, cy + 78);
  }

  public dispose(): void {
    cancelAnimationFrame(this.rafId);
    if (this.longPressTimer !== null) clearTimeout(this.longPressTimer);
    this.sdfRenderer.dispose();
  }

  private heroTall(): number {
    return Math.min(this.viewport.width, this.viewport.height) * 0.68;
  }

  private applyCue(cue: VisualCue, phase: ConversationPhase): void {
    if (this.haloEl) {
      this.haloEl.dataset.state = phase;
    }

    this.face.rest(cue.mood);
    this.face.flash(cue.mood, 1.8);

    // Pantheon entity style + dedicated-layer dual-wave transition ripple
    const entStyle = cue.pantheonStyleId === 'default' ? null : entityStyle(cue.pantheonStyleId);
    if (cue.pantheonStyleId !== this.lastStyleId) {
      this.screenRipple.trigger(this.lastStyleId, cue.pantheonStyleId, {
        width: this.viewport.width,
        height: this.viewport.height,
        calm: this.calm,
      });
      this.lastStyleId = cue.pantheonStyleId;
    }

    // Switching from Goo back to 2.5D/3D must restore body.mjs's exact DPR & canvas dimensions
    if (this.lastEngineMode === 'goo' && cue.engine !== 'goo') {
      this.body.size();
    }
    this.lastEngineMode = cue.engine;

    this.body.setStyle(entStyle);
    this.body.setSymbolsEnabled(cue.engine !== 'wisp');

    const tall = this.heroTall();
    const budget = this.governor.snapshot().symbolBudget;

    if (cue.engine === 'morph3d' && cue.model3dId) {
      const entry = repertoire.get(cue.model3dId);
      if (entry) {
        this.body.become(model3DShape(entry, tall, budget));
        this.body.stir(0.85);
      }
    } else if (cue.engine === 'form2d' && cue.form2dId) {
      const f = FORM2D_MAP.get(cue.form2dId);
      if (f) {
        this.body.become(formShape(f, tall * 0.92));
        this.body.stir(0.7);
      }
    } else if (cue.engine === 'blob' || cue.engine === 'wisp') {
      this.body.become(blobShape(tall * 0.85, this.blobSeed));
      this.body.stir(0.5);
    } else {
      this.physics.triggerSquash(0.24);
    }
  }

  private resize(): void {
    this.viewport = { width: window.innerWidth, height: window.innerHeight };
    const gov = this.governor.snapshot();
    const dpr = Math.min(devicePixelRatio || 1, gov.dprScale);

    this.physics.setViewport(this.viewport);
    this.sdfRenderer.resize(this.viewport.width, this.viewport.height, dpr);
    this.body.size();

    const rw = Math.round(this.viewport.width * dpr);
    const rh = Math.round(this.viewport.height * dpr);
    if (this.rippleCanvas.width !== rw || this.rippleCanvas.height !== rh) {
      this.rippleCanvas.width = rw;
      this.rippleCanvas.height = rh;
    }
    this.applyCue(this.director.current, this.director.currentPhase);
  }

  private bindInputs(): void {
    window.addEventListener('resize', () => this.resize());

    const clearLongPress = () => {
      if (this.longPressTimer !== null) {
        clearTimeout(this.longPressTimer);
        this.longPressTimer = null;
      }
    };

    const openMenuCleanly = () => {
      clearLongPress();
      this.gestureConsumed = true;
      if (this.physics.isDragging) {
        this.physics.endDrag();
      }
      this.callbacks.onLongPressMenu();
    };

    this.webglCanvas.addEventListener('pointerdown', (e) => {
      this.activePointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      this.lookTarget = { x: e.clientX, y: e.clientY, active: true };

      // Two-finger tap opens hidden radial menu immediately without triggering poke/mic
      if (this.activePointers.size >= 2) {
        openMenuCleanly();
        return;
      }

      this.pointerDownAt = { x: e.clientX, y: e.clientY, t: performance.now() };
      this.maxPointerDrift = 0;
      this.gestureConsumed = false;
      clearLongPress();

      // Distance-based long-press works even directly on Trollie's body
      this.longPressTimer = window.setTimeout(() => {
        if (this.maxPointerDrift < 12 && this.activePointers.size === 1) {
          openMenuCleanly();
        }
      }, 580);

      if (this.physics.beginDrag(e.clientX, e.clientY)) {
        try {
          this.webglCanvas.setPointerCapture(e.pointerId);
        } catch {
          /* ignore */
        }
      }
    });

    this.webglCanvas.addEventListener('pointermove', (e) => {
      if (this.activePointers.has(e.pointerId)) {
        this.activePointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      }
      this.lookTarget = { x: e.clientX, y: e.clientY, active: true };

      const drift = Math.hypot(e.clientX - this.pointerDownAt.x, e.clientY - this.pointerDownAt.y);
      if (drift > this.maxPointerDrift) this.maxPointerDrift = drift;
      if (drift > 12) {
        clearLongPress();
      }

      if (this.physics.isDragging && !this.gestureConsumed) {
        this.physics.moveDrag(e.clientX, e.clientY);
      } else if (!this.gestureConsumed) {
        this.physics.petAt(e.clientX, e.clientY, 0.016);
      }
    });

    const release = (e: PointerEvent, cancelled: boolean) => {
      this.activePointers.delete(e.pointerId);
      clearLongPress();
      const elapsed = performance.now() - this.pointerDownAt.t;

      if (this.physics.isDragging) {
        this.physics.endDrag();
        if (this.webglCanvas.hasPointerCapture(e.pointerId)) {
          this.webglCanvas.releasePointerCapture(e.pointerId);
        }
      }
      // Only fire single-tap poke on clean pointerup (never on pointercancel, 2-finger tap, or long-press)
      if (!cancelled && !this.gestureConsumed && elapsed < 280 && this.maxPointerDrift < 12) {
        this.physics.triggerSquash(0.3);
        this.body.stir(0.9);
        this.face.flash('yay', 1.2);
        this.callbacks.onPoke();
      }
      if (this.activePointers.size === 0) {
        this.gestureConsumed = false;
      }
    };

    this.webglCanvas.addEventListener('pointerup', (e) => release(e, false));
    this.webglCanvas.addEventListener('pointercancel', (e) => release(e, true));
    this.webglCanvas.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      openMenuCleanly();
    });
  }

  private paletteForCue(cue: VisualCue): {
    light: [number, number, number];
    mid: [number, number, number];
    dark: [number, number, number];
  } {
    const ent = cue.pantheonStyleId === 'default' ? null : entityStyle(cue.pantheonStyleId);
    if (ent && ent.shades.length >= 6) {
      return {
        dark: hexToRgb(ent.shades[1]),
        mid: hexToRgb(ent.shades[3]),
        light: hexToRgb(ent.shades[5]),
      };
    }
    return {
      light: [156, 247, 255],
      mid: [111, 240, 218],
      dark: [36, 72, 138],
    };
  }

  private stepAndRender(dt: number): void {
    const cue = this.director.current;
    const phase = this.director.currentPhase;
    const gov = this.governor.snapshot();
    const sleepFactor = cue.form2dId === 'genie-snooze' ? 1 : 0;

    this.face.update(dt);
    this.physics.step(dt, this.calm, sleepFactor);
    const snap = this.physics.snapshot();

    if (cue.engine === 'blob' && !this.calm) {
      this.blobSeedTimer += dt;
      if (this.blobSeedTimer > 2.8) {
        this.blobSeedTimer = 0;
        this.blobSeed = (this.blobSeed + 1) % 7;
        this.body.become(blobShape(this.heroTall() * 0.85, this.blobSeed));
      }
    }

    const colors = this.paletteForCue(cue);
    const isGoo = cue.engine === 'goo';
    const useWebglGoo = this.sdfRenderer.supported && gov.enableWebglGoo;

    // Layer 0: WebGL2 SDF Goo + Pantheon Post Shader / Ambient Voice Nebula
    if (useWebglGoo) {
      this.webglCanvas.style.opacity = '1';
      this.sdfRenderer.render({
        physics: snap,
        mode: gov.enablePostShader ? cue.postShader : 'standard',
        gooOpacity: isGoo ? 1.0 : 0.0,
        voiceEnergy: this.voiceEnergy,
        colors,
      });
    } else {
      // Hide stale WebGL canvas when stepped down to Tier 0 or context lost
      this.webglCanvas.style.opacity = '0';
    }

    // Layer 1: 2D Canvas (crisp Goo face + fallback Goo body, OR 2.5D Morph3D / 2D Form / Wisp)
    const ctx = this.bodyCanvas.getContext('2d');
    if (isGoo) {
      if (ctx) {
        const dpr = Math.min(devicePixelRatio || 1, gov.dprScale);
        const w = this.viewport.width;
        const h = this.viewport.height;
        const bw = Math.round(w * dpr);
        const bh = Math.round(h * dpr);
        if (this.bodyCanvas.width !== bw || this.bodyCanvas.height !== bh) {
          this.bodyCanvas.width = bw;
          this.bodyCanvas.height = bh;
        }
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, w, h);

        if (!useWebglGoo) {
          this.drawFallback2DGoo(ctx, snap, colors);
        }
        this.drawGooFace(ctx, snap, cue.mood, dt);
      }
    } else {
      const dx = this.lookTarget.x - snap.core.x;
      const dy = this.lookTarget.y - snap.core.y;
      const dist = Math.hypot(dx, dy) || 1;
      const look: [number, number] = this.lookTarget.active
        ? [Math.max(-1, Math.min(1, dx / Math.max(120, dist))), Math.max(-1, Math.min(1, dy / Math.max(120, dist)))]
        : [0, 0];

      this.body.draw(dt, {
        x: snap.core.x,
        y: snap.core.y,
        vx: snap.core.vx,
        vy: snap.core.vy,
        scale: 1 + this.voiceEnergy * 0.08,
        sx: snap.squashX,
        sy: snap.squashY,
        squash: snap.squashX - 1,
        look,
        text: this.face.text,
        expression: this.face.expression,
        loud: this.speaking || phase === 'speaking',
        act: cue.form2dId,
        stare: phase === 'listening',
        mouse: this.lookTarget.active ? [this.lookTarget.x, this.lookTarget.y] : null,
      });
    }

    // Layer 2: Dedicated Dual-Wave Style Ripple Canvas (always cleared cleanly, zero debris)
    const rctx = this.rippleCanvas.getContext('2d');
    if (rctx) {
      if (this.screenRipple.active) {
        this.rippleWasActive = true;
        this.screenRipple.step(dt, { calm: this.calm });
        const dpr = Math.min(devicePixelRatio || 1, gov.dprScale);
        rctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        rctx.clearRect(0, 0, this.viewport.width, this.viewport.height);
        if (this.screenRipple.active) {
          paintRippleFrontier(rctx, this.screenRipple, this.viewport.width, this.viewport.height, {
            cx: snap.core.x,
            cy: snap.core.y,
            scale: Math.min(this.viewport.width, this.viewport.height),
          });
        }
      } else if (this.rippleWasActive) {
        this.rippleWasActive = false;
        rctx.setTransform(1, 0, 0, 1, 0, 0);
        rctx.clearRect(0, 0, this.rippleCanvas.width, this.rippleCanvas.height);
      }
    }
  }

  private drawFallback2DGoo(
    ctx: CanvasRenderingContext2D,
    snap: ReturnType<BlobPhysics['snapshot']>,
    colors: { light: [number, number, number]; mid: [number, number, number]; dark: [number, number, number] },
  ): void {
    const grad = ctx.createRadialGradient(
      snap.core.x - snap.core.radius * 0.3,
      snap.core.y - snap.core.radius * 0.35,
      snap.core.radius * 0.1,
      snap.core.x,
      snap.core.y,
      snap.core.radius * 1.45,
    );
    grad.addColorStop(0, `rgb(${colors.light.join(',')})`);
    grad.addColorStop(0.55, `rgb(${colors.mid.join(',')})`);
    grad.addColorStop(1, `rgb(${colors.dark.join(',')})`);
    ctx.fillStyle = grad;
    const drawCircle = (x: number, y: number, r: number) => {
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
    };
    drawCircle(snap.core.x, snap.core.y, snap.core.radius);
    for (const s of snap.satellites) drawCircle(s.x, s.y, s.radius);
    for (const d of snap.droplets) drawCircle(d.x, d.y, d.radius);
  }

  private drawGooFace(
    ctx: CanvasRenderingContext2D,
    snap: ReturnType<BlobPhysics['snapshot']>,
    mood: string,
    dt: number,
  ): void {
    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkProgress = 1;
      this.blinkTimer = 2.4 + Math.abs(Math.sin(snap.time * 1.6)) * 3.0;
    }
    if (this.blinkProgress > 0) {
      this.blinkProgress = Math.max(0, this.blinkProgress - dt * 7.5);
    }

    const r = snap.core.radius;
    const s = r / 52;
    const tilt = Math.max(-0.26, Math.min(0.26, snap.core.vx * 0.00045));
    ctx.save();
    ctx.translate(snap.core.x, snap.core.y);
    ctx.rotate(tilt);
    ctx.scale(s * (0.95 + (snap.squashX - 1) * 0.3), s * (0.95 + (snap.squashY - 1) * 0.3));

    ctx.fillStyle = 'rgba(255,255,255,0.34)';
    ctx.beginPath();
    ctx.ellipse(-18, -22, 13, 6, -0.38, 0, Math.PI * 2);
    ctx.fill();

    const happy = mood === 'yay' || mood === 'love' || snap.petMeter > 0.35;
    const sleepy = mood === 'sleep';
    if (happy || sleepy) {
      ctx.strokeStyle = '#0f172a';
      ctx.lineWidth = 4;
      ctx.lineCap = 'round';
      for (const side of [-1, 1]) {
        ctx.beginPath();
        ctx.moveTo(side * 16 - 8, -2);
        ctx.quadraticCurveTo(side * 16, happy ? -14 : 6, side * 16 + 8, -2);
        ctx.stroke();
      }
    } else {
      const blinkScale = 1 - Math.sin(this.blinkProgress * Math.PI) * 0.88;
      const ry = Math.max(1.8, 12 * blinkScale);
      const dx = this.lookTarget.x - snap.core.x;
      const dy = this.lookTarget.y - snap.core.y;
      const dist = Math.hypot(dx, dy) || 1;
      const lx = Math.min(4.2, dist / 65) * (dx / dist);
      const ly = Math.min(4.2, dist / 65) * (dy / dist);

      for (const side of [-1, 1]) {
        const ex = side * 16;
        ctx.fillStyle = '#ffffff';
        ctx.beginPath();
        ctx.ellipse(ex, -4, 10, ry, 0, 0, Math.PI * 2);
        ctx.fill();

        if (blinkScale > 0.35) {
          ctx.fillStyle = '#0f172a';
          ctx.beginPath();
          ctx.arc(ex + lx, -4 + ly, 5.4, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = '#ffffff';
          ctx.beginPath();
          ctx.arc(ex + lx - 1.8, -6.5 + ly, 2.0, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    const openAmt = this.speaking ? Math.max(2, this.voiceEnergy * 16) : 0;
    if (openAmt > 2.5) {
      ctx.fillStyle = '#0f172a';
      ctx.beginPath();
      ctx.ellipse(0, 14, 9 + this.voiceEnergy * 4, openAmt * 0.68, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#f472b6';
      ctx.beginPath();
      ctx.ellipse(0, 14 + openAmt * 0.25, 5, Math.max(1.5, openAmt * 0.24), 0, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.strokeStyle = '#0f172a';
      ctx.lineWidth = 3.2;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(-7, 13);
      ctx.quadraticCurveTo(0, mood === 'angry' ? 9 : 19, 7, 13);
      ctx.stroke();
    }

    ctx.restore();
  }
}
