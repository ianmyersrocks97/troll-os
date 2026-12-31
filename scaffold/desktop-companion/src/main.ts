import "./styles.css";
import { BlobPhysics } from "./physics/blobPhysics";
import { MOOD_PALETTES, TrollyStateMachine } from "./ai/stateMachine";
import { GooRenderer } from "./renderer/gooRenderer";
import { DualRippleSvgRenderer, DualStyleRipple } from "./renderer/dualStyleRipple";
import { isTauriRuntime, TrollyBridge } from "./bridge/tauriBridge";
import type { CoordinatorStatus, CursorSample, MoodPresetId, RuntimeConfig, WindowLedge } from "./types";

const MOOD_ORDER: MoodPresetId[] = [
  "ocean",
  "cre_ink",
  "aud_crt",
  "sec_bayer",
  "bkp_origami",
  "arc_ps1",
  "ops_blocks",
  "fab_clay",
  "vid_pixel",
  "dev_ascii",
  "doc_watercolor",
  "fin_hatch",
  "lor_gouache",
  "fld_knit",
  "berry",
  "lime",
  "peach",
  "indigo",
];

async function bootstrap(): Promise<void> {
  const svg = document.querySelector<SVGSVGElement>("#trolly-stage");
  if (!svg) return;
  const viewport = { width: window.innerWidth, height: window.innerHeight };

  const physics = new BlobPhysics(viewport);
  const brain = new TrollyStateMachine();
  const renderer = new GooRenderer(svg, physics.satellites.length);
  const rippleLayer = svg.querySelector<SVGGElement>("#layer-ripple");
  const styleRipple = new DualStyleRipple();
  const rippleRenderer = rippleLayer ? new DualRippleSvgRenderer(rippleLayer) : null;
  const bridge = new TrollyBridge();

  renderer.resize(viewport);

  let ledges: WindowLedge[] = [];
  let cursor: CursorSample | null = null;
  let coordinatorStatus: CoordinatorStatus = {
    connected: false,
    stopped: false,
    activeJobs: 0,
    baseUrl: null,
    launchUrl: null,
    summary: "Troll OS: Offline",
  };
  let config: RuntimeConfig = {
    calmMode: false,
    sleeping: false,
    mischiefEnabled: false,
    keystrokeCadenceEnabled: true,
    moodPreset: "ocean",
  };
  let activeMood: MoodPresetId = config.moodPreset;

  const triggerMoodSwap = (nextMood: MoodPresetId) => {
    if (nextMood === activeMood) return;
    const prev = MOOD_PALETTES[activeMood] ?? MOOD_PALETTES.ocean;
    const next = MOOD_PALETTES[nextMood] ?? MOOD_PALETTES.ocean;
    styleRipple.trigger(
      prev.id,
      next.id,
      prev.motif,
      next.motif,
      { x: physics.core.x, y: physics.core.y },
      physics.getViewport(),
      config.calmMode,
    );
    activeMood = next.id;
  };

  config = await bridge.connect({
    onCursor: (sample) => {
      cursor = sample;
      // Selective click-through: capture OS pointer events ONLY when hovering or dragging Trolly.
      const overTrolly = physics.containsPoint(sample.x, sample.y, 18);
      bridge.setClickThrough(!overTrolly);
    },
    onLedges: (nextLedges) => {
      ledges = nextLedges;
    },
    onKeystrokePulse: (intensity) => {
      physics.triggerTypingBounce(intensity);
    },
    onConfig: (nextConfig) => {
      config = nextConfig;
      triggerMoodSwap(nextConfig.moodPreset);
    },
    onCenterRequested: () => {
      physics.rescueToCenter();
    },
    onScreenResize: (width, height) => {
      const next = { width: Math.max(240, width), height: Math.max(200, height) };
      physics.setViewport(next);
      renderer.resize(next);
    },
    onCoordinatorStatus: (status) => {
      coordinatorStatus = status;
      if (status.stopped) {
        config = { ...config, calmMode: true, mischiefEnabled: false };
      }
    },
  });

  // Always re-clamp Trolly on viewport resize so he never leaves the visible screen.
  window.addEventListener("resize", () => {
    const next = { width: window.innerWidth, height: window.innerHeight };
    physics.setViewport(next);
    renderer.resize(next);
  });

  // Direct pointer capture for stretchy putty drag & fling.
  let lastPointer = { x: 0, y: 0, t: performance.now() };
  svg.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    if (physics.beginDrag(e.clientX, e.clientY)) {
      svg.classList.add("dragging");
      svg.setPointerCapture(e.pointerId);
      bridge.setClickThrough(false);
    }
  });

  svg.addEventListener("pointermove", (e) => {
    const now = performance.now();
    const dt = Math.max(0.008, (now - lastPointer.t) / 1000);
    const vx = (e.clientX - lastPointer.x) / dt;
    const vy = (e.clientY - lastPointer.y) / dt;
    lastPointer = { x: e.clientX, y: e.clientY, t: now };

    if (!isTauriRuntime()) {
      cursor = {
        x: e.clientX,
        y: e.clientY,
        vx,
        vy,
        buttonDown: (e.buttons & 1) !== 0,
      };
    }

    if (physics.isDragging) {
      physics.moveDrag(e.clientX, e.clientY);
    }
  });

  const finishDrag = (e: PointerEvent) => {
    if (!physics.isDragging) return;
    physics.endDrag();
    svg.classList.remove("dragging");
    if (svg.hasPointerCapture(e.pointerId)) {
      svg.releasePointerCapture(e.pointerId);
    }
  };
  svg.addEventListener("pointerup", finishDrag);
  svg.addEventListener("pointercancel", finishDrag);

  // Double-clicking Trolly opens Ask Trollie in Troll OS.
  svg.addEventListener("dblclick", (e) => {
    if (physics.containsPoint(e.clientX, e.clientY, 22)) {
      bridge.openAskTrollie();
    }
  });

  // Browser-only standalone dev controls (never shown in the live Tauri desktop overlay).
  let demoLedgeOn = false;
  const devStateLabel = document.getElementById("dev-state");
  if (!isTauriRuntime()) {
    const hud = document.getElementById("dev-hud");
    if (hud) hud.hidden = false;

    window.addEventListener("keydown", () => {
      if (config.keystrokeCadenceEnabled && !config.sleeping) {
        physics.triggerTypingBounce(0.7);
      }
    });

    const btnCalm = document.getElementById("dev-calm");
    const btnSleep = document.getElementById("dev-sleep");
    const btnMischief = document.getElementById("dev-mischief");
    const btnMood = document.getElementById("dev-mood");
    const btnLedge = document.getElementById("dev-ledge");

    btnCalm?.addEventListener("click", () => {
      config = { ...config, calmMode: !config.calmMode, mischiefEnabled: false };
      btnCalm.textContent = `Calm: ${config.calmMode ? "On" : "Off"}`;
      if (btnMischief) btnMischief.textContent = "Mischief: Off";
    });
    btnSleep?.addEventListener("click", () => {
      config = { ...config, sleeping: !config.sleeping };
      btnSleep.textContent = config.sleeping ? "Wake" : "Sleep";
    });
    btnMischief?.addEventListener("click", () => {
      const next = !config.mischiefEnabled;
      config = { ...config, mischiefEnabled: next, calmMode: next ? false : config.calmMode };
      btnMischief.textContent = `Mischief: ${next ? "On" : "Off"}`;
      if (btnCalm) btnCalm.textContent = `Calm: ${config.calmMode ? "On" : "Off"}`;
    });
    btnMood?.addEventListener("click", () => {
      const idx = (MOOD_ORDER.indexOf(config.moodPreset) + 1) % MOOD_ORDER.length;
      const nextMood = MOOD_ORDER[idx];
      config = { ...config, moodPreset: nextMood };
      triggerMoodSwap(nextMood);
      btnMood.textContent = `Mood: ${MOOD_PALETTES[config.moodPreset].label}`;
    });
    btnLedge?.addEventListener("click", () => {
      demoLedgeOn = !demoLedgeOn;
      ledges = demoLedgeOn
        ? [
            {
              id: 999,
              x: Math.round(window.innerWidth * 0.25),
              y: Math.round(window.innerHeight * 0.58),
              width: Math.round(window.innerWidth * 0.5),
              height: 220,
              title: "Demo Window Ledge",
            },
          ]
        : [];
    });
  }

  // 60 FPS main simulation & SVG render loop.
  let lastFrame = performance.now();
  const tick = (now: number) => {
    const dt = Math.min(0.04, Math.max(0.001, (now - lastFrame) / 1000));
    lastFrame = now;

    const preSnap = physics.snapshot();
    const directive = brain.step(dt, preSnap, physics.getViewport(), ledges, cursor, config);
    physics.step(dt, directive, ledges, cursor, config.calmMode);

    if (directive.wantsCursorNudge) {
      bridge.nudgeCursor(directive.wantsCursorNudge.x, directive.wantsCursorNudge.y);
    }

    const postSnap = physics.snapshot();
    styleRipple.step(dt, config.calmMode);
    rippleRenderer?.render(styleRipple.state);
    const palette = brain.computePalette(config.moodPreset, directive);
    renderer.render(postSnap, directive, palette, cursor, dt);

    if (devStateLabel) {
      devStateLabel.textContent = `${directive.mode} | ${MOOD_PALETTES[config.moodPreset].label} | ${coordinatorStatus.summary}`;
    }

    requestAnimationFrame(tick);
  };

  requestAnimationFrame(tick);
}

void bootstrap();
