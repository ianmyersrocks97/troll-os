import type {
  AutonomousState,
  BehaviorDirective,
  CursorSample,
  MoodPalette,
  MoodPresetId,
  RenderPalette,
  RuntimeConfig,
  TrollyMode,
  TrollyStats,
  Vec2,
  ViewportBounds,
  WindowLedge,
} from "../types";
import type { BlobPhysicsSnapshot } from "../physics/blobPhysics";

export const MOOD_PALETTES: Record<MoodPresetId, MoodPalette> = {
  ocean: {
    id: "ocean",
    label: "Ocean Goo",
    motif: "ascii",
    light: [156, 247, 255],
    mid: [34, 211, 238],
    dark: [14, 116, 144],
  },
  berry: {
    id: "berry",
    label: "Berry Pop",
    motif: "watercolor_wash",
    light: [255, 198, 236],
    mid: [244, 114, 182],
    dark: [157, 23, 77],
  },
  lime: {
    id: "lime",
    label: "Slime Lime",
    motif: "bayer_dots",
    light: [217, 249, 157],
    mid: [132, 204, 22],
    dark: [63, 98, 18],
  },
  peach: {
    id: "peach",
    label: "Sunset Peach",
    motif: "gouache_dab",
    light: [254, 215, 170],
    mid: [251, 146, 60],
    dark: [154, 52, 18],
  },
  indigo: {
    id: "indigo",
    label: "Midnight Ink",
    motif: "cel_ink",
    light: [199, 210, 254],
    mid: [129, 140, 248],
    dark: [55, 48, 163],
  },
  cre_ink: {
    id: "cre_ink",
    label: "CRE Neo-Brutalism Ink",
    motif: "cel_ink",
    light: [255, 214, 210],
    mid: [255, 98, 92],
    dark: [24, 24, 34],
  },
  aud_crt: {
    id: "aud_crt",
    label: "AUD CRT Mercury",
    motif: "crt_scan",
    light: [214, 255, 255],
    mid: [33, 230, 191],
    dark: [0, 82, 88],
  },
  sec_bayer: {
    id: "sec_bayer",
    label: "SEC Bayer Cipher",
    motif: "bayer_dots",
    light: [213, 255, 218],
    mid: [34, 221, 99],
    dark: [8, 84, 37],
  },
  bkp_origami: {
    id: "bkp_origami",
    label: "BKP Origami Paper",
    motif: "origami_fold",
    light: [255, 245, 219],
    mid: [218, 168, 104],
    dark: [129, 80, 50],
  },
  arc_ps1: {
    id: "arc_ps1",
    label: "ARC PS1 Glitch",
    motif: "ps1_poly",
    light: [255, 247, 222],
    mid: [148, 123, 239],
    dark: [82, 41, 115],
  },
  ops_blocks: {
    id: "ops_blocks",
    label: "OPS Toy Blocks",
    motif: "toy_blocks",
    light: [255, 241, 214],
    mid: [202, 128, 90],
    dark: [92, 146, 140],
  },
  fab_clay: {
    id: "fab_clay",
    label: "FAB Stepped Clay",
    motif: "clay_sculpt",
    light: [255, 240, 212],
    mid: [217, 134, 96],
    dark: [131, 62, 50],
  },
  vid_pixel: {
    id: "vid_pixel",
    label: "VID Depth Pixel",
    motif: "depth_pixel",
    light: [234, 255, 255],
    mid: [242, 100, 206],
    dark: [68, 53, 117],
  },
  dev_ascii: {
    id: "dev_ascii",
    label: "DEV ASCII Wireframe",
    motif: "ascii",
    light: [255, 255, 255],
    mid: [32, 196, 216],
    dark: [33, 66, 82],
  },
  doc_watercolor: {
    id: "doc_watercolor",
    label: "DOC Watercolor Wash",
    motif: "watercolor_wash",
    light: [255, 249, 239],
    mid: [104, 124, 163],
    dark: [56, 75, 119],
  },
  fin_hatch: {
    id: "fin_hatch",
    label: "FIN Ink Crosshatch",
    motif: "ink_hatch",
    light: [255, 254, 244],
    mid: [138, 137, 134],
    dark: [45, 45, 48],
  },
  lor_gouache: {
    id: "lor_gouache",
    label: "LOR Gouache Dab",
    motif: "gouache_dab",
    light: [255, 242, 207],
    mid: [213, 135, 43],
    dark: [178, 55, 73],
  },
  fld_knit: {
    id: "fld_knit",
    label: "FLD Knitted Yarn",
    motif: "knit_yarn",
    light: [255, 243, 215],
    mid: [214, 145, 92],
    dark: [117, 67, 57],
  },
};

const WARM_PET_TINT: [number, number, number] = [255, 158, 199];
const SLEEP_TINT: [number, number, number] = [99, 102, 241];
const MISCHIEF_TINT: [number, number, number] = [245, 158, 11];

const clamp = (v: number, min: number, max: number) => Math.max(min, Math.min(max, v));
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

function rgbToHex(rgb: [number, number, number]): string {
  return (
    "#" +
    rgb
      .map((c) => Math.round(clamp(c, 0, 255)).toString(16).padStart(2, "0"))
      .join("")
  );
}

function blendRgb(
  a: [number, number, number],
  b: [number, number, number],
  t: number,
): [number, number, number] {
  return [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t)];
}

/**
 * Weighted autonomous behavior state machine.
 * Transitions organically between WANDER, PERCH_WINDOW, CLIMB_EDGE,
 * CHASE_CURSOR, SLEEP_PUDDLE, and MISCHIEF (disabled when Calm Mode is on).
 */
export class TrollyStateMachine {
  public state: AutonomousState = "WANDER";
  public stats: TrollyStats = { energy: 0.82, curiosity: 0.65, affection: 0.5 };

  private stateTimer = 4.5;
  private wanderDir = 1;
  private climbWall: "left" | "right" | "ceiling" = "left";
  private targetLedgeId: number | null = null;
  private cursorIdleSeconds = 0;
  private lastCursorPos: Vec2 | null = null;
  private sleepFactor = 0;
  private warmShift = 0;
  private mischiefCooldown = 0;
  private rng: () => number;

  constructor(rng: () => number = Math.random) {
    this.rng = rng;
  }

  public forceState(next: AutonomousState, duration = 6): void {
    this.state = next;
    this.stateTimer = duration;
  }

  public step(
    dt: number,
    phys: BlobPhysicsSnapshot,
    viewport: ViewportBounds,
    ledges: readonly WindowLedge[],
    cursor: CursorSample | null,
    config: RuntimeConfig,
  ): BehaviorDirective {
    const stepDt = clamp(dt, 0.001, 0.05);
    this.mischiefCooldown = Math.max(0, this.mischiefCooldown - stepDt);

    // Track whether the cursor is stationary so Trolly can curiously ooze over to inspect it.
    if (cursor) {
      if (
        this.lastCursorPos &&
        Math.hypot(cursor.x - this.lastCursorPos.x, cursor.y - this.lastCursorPos.y) < 3.5
      ) {
        this.cursorIdleSeconds = Math.min(12, this.cursorIdleSeconds + stepDt);
      } else {
        this.cursorIdleSeconds = 0;
      }
      this.lastCursorPos = { x: cursor.x, y: cursor.y };
    } else {
      this.cursorIdleSeconds = 0;
    }

    // Update internal organic stats.
    if (this.state === "SLEEP_PUDDLE" || config.sleeping) {
      this.stats.energy = clamp(this.stats.energy + stepDt * 0.045, 0, 1);
    } else {
      this.stats.energy = clamp(this.stats.energy - stepDt * 0.008, 0, 1);
    }
    if (phys.petMeter > 0.25) {
      this.stats.affection = clamp(this.stats.affection + stepDt * 0.14, 0, 1);
      this.stats.energy = clamp(this.stats.energy + stepDt * 0.03, 0, 1);
    }
    if (this.cursorIdleSeconds > 1.2) {
      this.stats.curiosity = clamp(this.stats.curiosity + stepDt * 0.08, 0, 1);
    } else {
      this.stats.curiosity = clamp(this.stats.curiosity - stepDt * 0.015, 0, 1);
    }

    // Explicit tray overrides take precedence.
    if (config.sleeping) {
      this.state = "SLEEP_PUDDLE";
    } else if (this.state === "MISCHIEF" && (config.calmMode || !config.mischiefEnabled)) {
      this.state = "WANDER";
      this.stateTimer = 3.0;
    } else if (!phys.isDragging && phys.startleTimer <= 0) {
      this.stateTimer -= stepDt;
      if (
        !config.calmMode &&
        this.cursorIdleSeconds > 1.4 &&
        this.state !== "CHASE_CURSOR" &&
        this.state !== "SLEEP_PUDDLE" &&
        cursor &&
        Math.hypot(cursor.x - phys.core.x, cursor.y - phys.core.y) < 380
      ) {
        this.state = "CHASE_CURSOR";
        this.stateTimer = 4.5;
      } else if (this.stateTimer <= 0) {
        this.pickNextState(phys, ledges, cursor, config);
      }
    }

    // Smooth visual morph targets.
    const wantSleep = this.state === "SLEEP_PUDDLE" && !phys.isDragging ? 1 : 0;
    this.sleepFactor = lerp(this.sleepFactor, wantSleep, 1 - Math.exp(-stepDt * 3.8));
    const wantWarm = clamp(phys.petMeter * 1.15, 0, 1);
    this.warmShift = lerp(this.warmShift, wantWarm, 1 - Math.exp(-stepDt * 5.2));

    // Compute steering force & reactive mode.
    const speed = Math.hypot(phys.core.vx, phys.core.vy);
    let mode: TrollyMode = this.state;
    if (phys.isDragging) mode = "DRAGGED";
    else if (phys.startleTimer > 0) mode = "STARTLED";
    else if (phys.petMeter > 0.35) mode = "PETTED";
    else if (speed > 460 && phys.contact === "none") mode = "FLUNG";

    const moveForce: Vec2 = { x: 0, y: 0 };
    let preferCling = false;
    let wantsCursorNudge: Vec2 | null = null;
    const leaveSlimeTrail =
      this.state === "MISCHIEF" && config.mischiefEnabled && !config.calmMode;

    if (mode === "WANDER") {
      const margin = 84;
      if (phys.core.x < margin) this.wanderDir = 1;
      if (phys.core.x > viewport.width - margin) this.wanderDir = -1;
      const pace = config.calmMode ? 240 : 410;
      moveForce.x = this.wanderDir * pace;
      if ((phys.contact === "floor" || phys.contact === "ledge") && this.rng() < stepDt * 0.35) {
        moveForce.y = -2800; // playful little hop
      }
    } else if (mode === "PERCH_WINDOW") {
      const target =
        ledges.find((l) => l.id === this.targetLedgeId) ??
        this.findNearestLedge(phys.core, ledges);
      if (target) {
        this.targetLedgeId = target.id;
        const targetX = clamp(
          target.x + target.width * 0.5,
          target.x + 48,
          target.x + target.width - 48,
        );
        const dx = targetX - phys.core.x;
        const dy = target.y - phys.core.radius - phys.core.y;
        if (phys.perchedLedgeId === target.id) {
          // Gentle patrol along the window title bar without stepping off.
          const leftBound = target.x + 46;
          const rightBound = target.x + target.width - 46;
          if (phys.core.x < leftBound) this.wanderDir = 1;
          if (phys.core.x > rightBound) this.wanderDir = -1;
          moveForce.x = this.wanderDir * (config.calmMode ? 140 : 250);
        } else {
          // Steer and hop up toward the window ledge.
          moveForce.x = clamp(dx * 4.2, -520, 520);
          if (dy < -25 && (phys.contact === "floor" || phys.contact === "ledge")) {
            moveForce.y = clamp(dy * 45, -14500, -4800);
          }
        }
      } else {
        this.state = "WANDER";
      }
    } else if (mode === "CLIMB_EDGE") {
      preferCling = true;
      const climbForce = config.calmMode ? 240 : 390;
      if (this.climbWall === "left") {
        moveForce.x = -520;
        moveForce.y = -climbForce;
        if (phys.core.y < 95) this.climbWall = "ceiling";
      } else if (this.climbWall === "right") {
        moveForce.x = 520;
        moveForce.y = -climbForce;
        if (phys.core.y < 95) this.climbWall = "ceiling";
      } else {
        // Hanging & oozing across the top ceiling edge.
        moveForce.y = -680;
        moveForce.x = this.wanderDir * (config.calmMode ? 190 : 310);
        if (phys.core.x < 100) this.wanderDir = 1;
        if (phys.core.x > viewport.width - 100) this.wanderDir = -1;
      }
    } else if (mode === "CHASE_CURSOR" && cursor) {
      const dx = cursor.x - phys.core.x;
      const dy = cursor.y - phys.core.y;
      const dist = Math.hypot(dx, dy);
      if (dist > 56) {
        const pull = config.calmMode ? 280 : 540;
        moveForce.x = (dx / dist) * pull;
        if (dy < -60 && (phys.contact === "floor" || phys.contact === "ledge")) {
          moveForce.y = -7200;
        }
      } else if (dist < 40) {
        // Shy curious stop right beside the pointer.
        moveForce.x = -phys.core.vx * 3;
      }
    } else if (mode === "MISCHIEF" && !config.calmMode && config.mischiefEnabled) {
      if (cursor) {
        const dx = cursor.x - phys.core.x;
        const dy = cursor.y - phys.core.y;
        const dist = Math.hypot(dx, dy);
        if (dist > 46) {
          moveForce.x = (dx / Math.max(1, dist)) * 620;
          if (dy < -40 && (phys.contact === "floor" || phys.contact === "ledge")) {
            moveForce.y = -8200;
          }
        } else if (this.mischiefCooldown <= 0) {
          // Harmless playful tiny bump to the pointer.
          wantsCursorNudge = {
            x: Math.round((this.rng() - 0.5) * 24),
            y: Math.round((this.rng() - 0.5) * 20),
          };
          this.mischiefCooldown = 2.4;
        }
      } else {
        moveForce.x = this.wanderDir * 520;
      }
    }

    const expression =
      mode === "PETTED"
        ? "happy"
        : mode === "STARTLED"
          ? "startled"
          : mode === "SLEEP_PUDDLE"
            ? "sleepy"
            : mode === "MISCHIEF"
              ? "mischief"
              : mode === "FLUNG" || mode === "DRAGGED"
                ? "whee"
                : "neutral";

    return {
      mode,
      autonomousState: this.state,
      moveForce,
      preferCling,
      sleepFactor: this.sleepFactor,
      warmShift: this.warmShift,
      startleFactor: clamp(phys.startleTimer / 0.72, 0, 1),
      wantsCursorNudge,
      leaveSlimeTrail,
      expression,
      stats: { ...this.stats },
    };
  }

  public computePalette(presetId: MoodPresetId, directive: BehaviorDirective): RenderPalette {
    const base = MOOD_PALETTES[presetId] ?? MOOD_PALETTES.ocean;
    let light = base.light;
    let mid = base.mid;
    let dark = base.dark;

    if (directive.warmShift > 0.01) {
      const w = directive.warmShift * 0.55;
      light = blendRgb(light, [255, 228, 240], w);
      mid = blendRgb(mid, WARM_PET_TINT, w);
      dark = blendRgb(dark, [190, 62, 118], w * 0.8);
    }

    if (directive.sleepFactor > 0.01) {
      const s = directive.sleepFactor * 0.45;
      light = blendRgb(light, [199, 210, 254], s);
      mid = blendRgb(mid, SLEEP_TINT, s);
      dark = blendRgb(dark, [49, 46, 129], s);
    }

    if (directive.mode === "MISCHIEF") {
      mid = blendRgb(mid, MISCHIEF_TINT, 0.35);
    }

    return {
      light: rgbToHex(light),
      mid: rgbToHex(mid),
      dark: rgbToHex(dark),
    };
  }

  private pickNextState(
    phys: BlobPhysicsSnapshot,
    ledges: readonly WindowLedge[],
    cursor: CursorSample | null,
    config: RuntimeConfig,
  ): void {
    const weights: Array<{ state: AutonomousState; weight: number }> = [
      { state: "WANDER", weight: 3.0 },
      { state: "PERCH_WINDOW", weight: ledges.length > 0 ? 3.2 : 0 },
      { state: "CLIMB_EDGE", weight: config.calmMode ? 0.6 : 1.7 },
      {
        state: "CHASE_CURSOR",
        weight: cursor ? 1.4 + this.stats.curiosity * 2.2 : 0,
      },
      {
        state: "SLEEP_PUDDLE",
        weight: this.stats.energy < 0.38 ? 4.2 : config.calmMode ? 1.8 : 0.7,
      },
      {
        state: "MISCHIEF",
        weight: !config.calmMode && config.mischiefEnabled ? 2.4 : 0,
      },
    ];

    const total = weights.reduce((sum, item) => sum + item.weight, 0);
    let roll = this.rng() * total;
    let chosen: AutonomousState = "WANDER";
    for (const item of weights) {
      roll -= item.weight;
      if (roll <= 0) {
        chosen = item.state;
        break;
      }
    }

    this.state = chosen;
    this.wanderDir = this.rng() < 0.5 ? -1 : 1;
    if (chosen === "CLIMB_EDGE") {
      this.climbWall = phys.core.x < 400 ? "left" : "right";
      this.stateTimer = 5.5 + this.rng() * 4.5;
    } else if (chosen === "SLEEP_PUDDLE") {
      this.stateTimer = 8.0 + this.rng() * 7.0;
    } else if (chosen === "PERCH_WINDOW") {
      const ledge = this.findNearestLedge(phys.core, ledges);
      this.targetLedgeId = ledge?.id ?? null;
      this.stateTimer = 6.5 + this.rng() * 5.0;
    } else {
      this.stateTimer = 4.0 + this.rng() * 4.5;
    }
  }

  private findNearestLedge(pos: Vec2, ledges: readonly WindowLedge[]): WindowLedge | null {
    let best: WindowLedge | null = null;
    let bestDist = Infinity;
    for (const l of ledges) {
      const cx = l.x + l.width * 0.5;
      const dist = Math.hypot(cx - pos.x, l.y - pos.y);
      if (dist < bestDist) {
        bestDist = dist;
        best = l;
      }
    }
    return best;
  }
}
