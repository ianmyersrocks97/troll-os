import { describe, expect, it } from "vitest";
import { BlobPhysics } from "./blobPhysics";
import { MOOD_PALETTES, TrollyStateMachine } from "../ai/stateMachine";
import { DualStyleRipple } from "../renderer/dualStyleRipple";
import type { BehaviorDirective, RuntimeConfig, WindowLedge } from "../types";

const IDLE_DIRECTIVE: BehaviorDirective = {
  mode: "WANDER",
  autonomousState: "WANDER",
  moveForce: { x: 0, y: 0 },
  preferCling: false,
  sleepFactor: 0,
  warmShift: 0,
  startleFactor: 0,
  wantsCursorNudge: null,
  leaveSlimeTrail: false,
  expression: "neutral",
  stats: { energy: 0.8, curiosity: 0.5, affection: 0.5 },
};

const DEFAULT_CONFIG: RuntimeConfig = {
  calmMode: false,
  sleeping: false,
  mischiefEnabled: false,
  keystrokeCadenceEnabled: true,
  moodPreset: "ocean",
};

describe("BlobPhysics & Always-On-Screen Invariant", () => {
  it("always keeps core, satellites, and split droplets inside visible screen bounds even after extreme flings and resizes", () => {
    const bounds = { width: 1280, height: 720 };
    const physics = new BlobPhysics(bounds);

    // Extreme velocity fling toward top-right corner
    physics.core.vx = 9999;
    physics.core.vy = -9999;
    physics.spawnFlingDroplets(2200, -1800, 2600);

    for (let i = 0; i < 180; i++) {
      physics.step(1 / 60, IDLE_DIRECTIVE, [], null, false);
      const snap = physics.snapshot();
      expect(snap.core.x).toBeGreaterThanOrEqual(snap.core.radius);
      expect(snap.core.x).toBeLessThanOrEqual(bounds.width - snap.core.radius);
      expect(snap.core.y).toBeGreaterThanOrEqual(snap.core.radius);
      expect(snap.core.y).toBeLessThanOrEqual(bounds.height - snap.core.radius);

      for (const s of snap.satellites) {
        expect(s.x).toBeGreaterThanOrEqual(s.radius);
        expect(s.x).toBeLessThanOrEqual(bounds.width - s.radius);
        expect(s.y).toBeGreaterThanOrEqual(s.radius);
        expect(s.y).toBeLessThanOrEqual(bounds.height - s.radius);
      }
      for (const d of snap.droplets) {
        expect(d.x).toBeGreaterThanOrEqual(d.radius);
        expect(d.x).toBeLessThanOrEqual(bounds.width - d.radius);
        expect(d.y).toBeGreaterThanOrEqual(d.radius);
        expect(d.y).toBeLessThanOrEqual(bounds.height - d.radius);
      }
    }

    // Sudden monitor shrink -> Trolly immediately clamps inside the new visible viewport
    physics.setViewport({ width: 640, height: 480 });
    expect(physics.core.x).toBeLessThanOrEqual(640 - physics.core.radius);
    expect(physics.core.y).toBeLessThanOrEqual(480 - physics.core.radius);
  });

  it("perches on an OS window ledge and falls naturally when the window moves away or minimizes", () => {
    const physics = new BlobPhysics({ width: 1280, height: 720 });
    const ledge: WindowLedge = {
      id: 42,
      x: 400,
      y: 420,
      width: 480,
      height: 220,
      title: "Code",
    };

    physics.core.x = 640;
    physics.core.y = 320;
    physics.core.vx = 0;
    physics.core.vy = 0;

    for (let i = 0; i < 90; i++) {
      physics.step(1 / 60, IDLE_DIRECTIVE, [ledge], null, false);
    }

    expect(physics.contact).toBe("ledge");
    expect(physics.perchedLedgeId).toBe(42);
    expect(Math.abs(physics.core.y + physics.core.radius - ledge.y)).toBeLessThan(1.5);

    // Window is minimized (removed from ledges list) -> Trolly falls cleanly to floor
    for (let i = 0; i < 90; i++) {
      physics.step(1 / 60, IDLE_DIRECTIVE, [], null, false);
    }

    expect(physics.perchedLedgeId).toBeNull();
    expect(physics.contact).toBe("floor");
    expect(physics.core.y).toBeGreaterThan(600);
  });

  it("splits temporary droplets on high-velocity fling and magnetically re-merges them back into Trolly", () => {
    const physics = new BlobPhysics({ width: 1280, height: 720 });
    const cx = physics.core.x;
    const cy = physics.core.y;

    expect(physics.beginDrag(cx, cy)).toBe(true);
    physics.step(1 / 60, IDLE_DIRECTIVE, [], null, false);
    physics.moveDrag(cx + 180, cy - 140);
    physics.step(1 / 60, IDLE_DIRECTIVE, [], null, false);
    const release = physics.endDrag();

    expect(release.flung).toBe(true);
    expect(physics.droplets.length).toBeGreaterThan(0);

    // Step simulation until droplets magnetically fuse back in
    for (let i = 0; i < 240; i++) {
      physics.step(1 / 60, IDLE_DIRECTIVE, [], null, false);
    }
    expect(physics.droplets.length).toBe(0);
  });

  it("reacts to petting rubs, fast startled approaches, and privacy-safe typing cadence pulses", () => {
    const physics = new BlobPhysics({ width: 1280, height: 720 });

    // Petting: gentle rubbing over Trolly builds petMeter
    for (let i = 0; i < 30; i++) {
      const rx = physics.core.x + Math.sin(i * 0.6) * 20;
      physics.step(
        1 / 60,
        IDLE_DIRECTIVE,
        [],
        { x: rx, y: physics.core.y, vx: 320, vy: 0, buttonDown: false },
        false,
      );
    }
    expect(physics.petMeter).toBeGreaterThan(0.4);

    // Startled squish: fast cursor rushing toward Trolly
    physics.step(
      1 / 60,
      IDLE_DIRECTIVE,
      [],
      { x: physics.core.x - 80, y: physics.core.y, vx: 1900, vy: 0, buttonDown: false },
      false,
    );
    expect(physics.startleTimer).toBeGreaterThan(0.5);

    // Keystroke cadence pulse
    physics.triggerTypingBounce(0.9);
    expect(physics.typingBounce).toBeGreaterThan(0.4);
  });
});

describe("TrollyStateMachine", () => {
  it("disables MISCHIEF in Calm Mode and flattens into SLEEP_PUDDLE when sleeping", () => {
    const physics = new BlobPhysics({ width: 1280, height: 720 });
    const brain = new TrollyStateMachine(() => 0.99);

    brain.forceState("MISCHIEF", 5);
    const calmDir = brain.step(
      1 / 60,
      physics.snapshot(),
      physics.getViewport(),
      [],
      null,
      { ...DEFAULT_CONFIG, calmMode: true, mischiefEnabled: true },
    );
    expect(calmDir.mode).not.toBe("MISCHIEF");
    expect(calmDir.leaveSlimeTrail).toBe(false);

    // Sleep toggle flattens Trolly smoothly into a puddle
    let sleepDir = calmDir;
    for (let i = 0; i < 90; i++) {
      sleepDir = brain.step(
        1 / 60,
        physics.snapshot(),
        physics.getViewport(),
        [],
        null,
        { ...DEFAULT_CONFIG, sleeping: true },
      );
    }
    expect(sleepDir.mode).toBe("SLEEP_PUDDLE");
    expect(sleepDir.sleepFactor).toBeGreaterThan(0.8);
    expect(sleepDir.expression).toBe("sleepy");
  });
});

describe("DualStyleRipple (Outgoing Old Style -> Incoming New Style)", () => {
  it("plays old style motif as Wave 1 and new style motif as Wave 2, symmetrically on reverse swap", () => {
    const ripple = new DualStyleRipple();
    const bounds = { width: 1280, height: 720 };

    // Neo-Brutalism Ink -> Origami Paper Fold
    const started = ripple.trigger(
      "cre_ink",
      "bkp_origami",
      MOOD_PALETTES.cre_ink.motif,
      MOOD_PALETTES.bkp_origami.motif,
      { x: 640, y: 360 },
      bounds,
      false,
    );
    expect(started).toBe(true);
    expect(ripple.state.fromMotif).toBe("cel_ink");
    expect(ripple.state.toMotif).toBe("origami_fold");

    // Mid-transition: Wave 1 leads Wave 2
    ripple.step(0.45, false);
    expect(ripple.state.outRadius).toBeGreaterThan(ripple.state.inRadius);
    expect(ripple.state.inRadius).toBeGreaterThan(0);

    // Reverse swap: Origami Paper Fold -> Neo-Brutalism Ink
    ripple.trigger(
      "bkp_origami",
      "cre_ink",
      MOOD_PALETTES.bkp_origami.motif,
      MOOD_PALETTES.cre_ink.motif,
      { x: 640, y: 360 },
      bounds,
      false,
    );
    expect(ripple.state.fromMotif).toBe("origami_fold");
    expect(ripple.state.toMotif).toBe("cel_ink");

    // Calm Mode snaps instantly
    expect(ripple.step(0.016, true)).toBe(false);
    expect(ripple.state.active).toBe(false);
  });
});
