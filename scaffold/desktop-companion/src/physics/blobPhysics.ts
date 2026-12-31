import type {
  BehaviorDirective,
  BlobNode,
  CursorSample,
  Droplet,
  SlimeMark,
  SurfaceContact,
  Vec2,
  ViewportBounds,
  WindowLedge,
} from "../types";

const GRAVITY = 1520; // px / s^2
const BASE_CORE_RADIUS = 34;
const SATELLITE_COUNT = 6;
const SCREEN_MARGIN = 6;
const MAX_SPEED = 2400;
const SPLIT_SPEED_THRESHOLD = 940;
const MAX_DROPLETS = 5;

const clamp = (v: number, min: number, max: number) =>
  Math.max(min, Math.min(max, v));

const hypot = (x: number, y: number) => Math.hypot(x, y);

export interface BlobPhysicsSnapshot {
  core: { x: number; y: number; vx: number; vy: number; radius: number };
  satellites: readonly BlobNode[];
  droplets: readonly Droplet[];
  slimeMarks: readonly SlimeMark[];
  contact: SurfaceContact;
  perchedLedgeId: number | null;
  squashX: number;
  squashY: number;
  isDragging: boolean;
  dragPoint: Vec2 | null;
  petMeter: number;
  startleTimer: number;
  typingBounce: number;
  time: number;
  hitRadius: number;
}

/**
 * 60 FPS soft-body spring-mass metaball physics engine.
 *
 * Hard invariant: Trolly's core, satellite lobes, and split droplets are ALWAYS
 * clamped strictly inside the visible screen bounds so Trolly can never be lost
 * off-screen on fling, drag, window motion, or monitor resize.
 */
export class BlobPhysics {
  public core: { x: number; y: number; vx: number; vy: number; radius: number };
  public satellites: BlobNode[] = [];
  public droplets: Droplet[] = [];
  public slimeMarks: SlimeMark[] = [];

  public contact: SurfaceContact = "none";
  public perchedLedgeId: number | null = null;
  public squashX = 1;
  public squashY = 1;
  private squashVel = 0;

  public isDragging = false;
  public dragPoint: Vec2 | null = null;
  private dragOffset: Vec2 = { x: 0, y: 0 };
  private dragHistory: Array<{ x: number; y: number; t: number }> = [];

  public petMeter = 0;
  public startleTimer = 0;
  public typingBounce = 0;
  public time = 0;

  private lastSlimeAt: Vec2 = { x: 0, y: 0 };
  private nextId = 1;
  private lastPetDist = 0;
  private viewport: ViewportBounds;

  constructor(viewport: ViewportBounds) {
    this.viewport = {
      width: Math.max(240, viewport.width),
      height: Math.max(200, viewport.height),
    };
    const cx = this.viewport.width * 0.5;
    const cy = this.viewport.height * 0.52;
    this.core = { x: cx, y: cy, vx: 0, vy: 0, radius: BASE_CORE_RADIUS };
    this.initSatellites();
    this.lastSlimeAt = { x: cx, y: cy };
    this.enforceOnScreenBounds();
  }

  private initSatellites(): void {
    this.satellites = [];
    for (let i = 0; i < SATELLITE_COUNT; i++) {
      const baseAngle = (i / SATELLITE_COUNT) * Math.PI * 2;
      const orbitDist = 20 + (i % 2) * 4;
      const radius = i % 2 === 0 ? 22 : 19;
      this.satellites.push({
        x: this.core.x + Math.cos(baseAngle) * orbitDist,
        y: this.core.y + Math.sin(baseAngle) * orbitDist,
        vx: 0,
        vy: 0,
        radius,
        baseAngle,
        orbitDist,
        phase: i * 1.07,
      });
    }
  }

  public setViewport(bounds: ViewportBounds): void {
    this.viewport = {
      width: Math.max(240, bounds.width),
      height: Math.max(200, bounds.height),
    };
    this.enforceOnScreenBounds();
  }

  public getViewport(): ViewportBounds {
    return this.viewport;
  }

  /** Pulls Trolly back to a playful drop near the center of the visible screen. */
  public rescueToCenter(): void {
    this.isDragging = false;
    this.dragPoint = null;
    this.perchedLedgeId = null;
    this.core.x = this.viewport.width * 0.5;
    this.core.y = this.viewport.height * 0.38;
    this.core.vx = 0;
    this.core.vy = -120;
    this.triggerSquash(0.24);
    for (const sat of this.satellites) {
      sat.x = this.core.x + Math.cos(sat.baseAngle) * sat.orbitDist;
      sat.y = this.core.y + Math.sin(sat.baseAngle) * sat.orbitDist;
      sat.vx = 0;
      sat.vy = 0;
    }
    this.enforceOnScreenBounds();
  }

  public triggerTypingBounce(intensity = 0.65): void {
    const power = clamp(intensity, 0.2, 1.0);
    this.typingBounce = Math.min(1, this.typingBounce + power * 0.65);
    if (!this.isDragging) {
      this.triggerSquash(0.11 * power);
      if (this.contact === "floor" || this.contact === "ledge") {
        this.core.vy = Math.min(this.core.vy, -95 * power);
      }
    }
  }

  public triggerSquash(impulse: number): void {
    this.squashVel += impulse * 18;
  }

  public beginDrag(x: number, y: number): boolean {
    if (!this.containsPoint(x, y, 16)) {
      return false;
    }
    this.isDragging = true;
    this.perchedLedgeId = null;
    this.contact = "none";
    this.dragPoint = { x, y };
    this.dragOffset = { x: this.core.x - x, y: this.core.y - y };
    this.dragHistory = [{ x, y, t: this.time }];
    this.triggerSquash(-0.18);
    return true;
  }

  public moveDrag(x: number, y: number): void {
    if (!this.isDragging) return;
    const clampedX = clamp(x, SCREEN_MARGIN, this.viewport.width - SCREEN_MARGIN);
    const clampedY = clamp(y, SCREEN_MARGIN, this.viewport.height - SCREEN_MARGIN);
    this.dragPoint = { x: clampedX, y: clampedY };
    this.dragHistory.push({ x: clampedX, y: clampedY, t: this.time });
    while (this.dragHistory.length > 8) {
      this.dragHistory.shift();
    }
  }

  public endDrag(): { flung: boolean; speed: number } {
    if (!this.isDragging) return { flung: false, speed: 0 };
    this.isDragging = false;

    let vx = this.core.vx;
    let vy = this.core.vy;
    if (this.dragHistory.length >= 2) {
      const first = this.dragHistory[0];
      const last = this.dragHistory[this.dragHistory.length - 1];
      const dt = Math.max(0.016, last.t - first.t);
      vx = clamp(((last.x - first.x) / dt) * 1.15, -MAX_SPEED, MAX_SPEED);
      vy = clamp(((last.y - first.y) / dt) * 1.15, -MAX_SPEED, MAX_SPEED);
    }

    this.core.vx = vx;
    this.core.vy = vy;
    this.dragPoint = null;
    this.dragHistory = [];

    const speed = hypot(vx, vy);
    const flung = speed > 420;
    if (speed > SPLIT_SPEED_THRESHOLD) {
      this.spawnFlingDroplets(vx, vy, speed);
    }
    return { flung, speed };
  }

  /** Bounding hit radius used by selective click-through and pointer capture. */
  public getHitRadius(): number {
    let maxDist = this.core.radius + 14;
    for (const s of this.satellites) {
      const d = hypot(s.x - this.core.x, s.y - this.core.y) + s.radius;
      if (d > maxDist) maxDist = d;
    }
    return Math.min(maxDist, 108);
  }

  public containsPoint(x: number, y: number, extraPadding = 12): boolean {
    if (this.isDragging) return true;
    const r = this.getHitRadius() + extraPadding;
    if (hypot(x - this.core.x, y - this.core.y) <= r) return true;
    for (const s of this.satellites) {
      if (hypot(x - s.x, y - s.y) <= s.radius + extraPadding) return true;
    }
    for (const d of this.droplets) {
      if (hypot(x - d.x, y - d.y) <= d.radius + extraPadding * 0.75) return true;
    }
    return false;
  }

  public spawnFlingDroplets(vx: number, vy: number, speed: number): void {
    const count = speed > 1500 ? 3 : 2;
    const baseAngle = Math.atan2(vy, vx);
    for (let i = 0; i < count; i++) {
      if (this.droplets.length >= MAX_DROPLETS) break;
      const spread = (i - (count - 1) / 2) * 0.42 + (Math.sin(this.time * 17 + i) * 0.14);
      const angle = baseAngle + spread;
      const dropSpeed = clamp(speed * (0.55 + i * 0.12), 260, MAX_SPEED * 0.85);
      this.droplets.push({
        id: this.nextId++,
        x: this.core.x + Math.cos(angle) * (this.core.radius * 0.6),
        y: this.core.y + Math.sin(angle) * (this.core.radius * 0.6),
        vx: Math.cos(angle) * dropSpeed,
        vy: Math.sin(angle) * dropSpeed - 90,
        radius: 11 + (i % 2) * 4,
        age: 0,
        remergeDelay: 0.38 + i * 0.12,
      });
    }
    this.triggerSquash(-0.28);
  }

  /** Analyze cursor proximity/velocity for petting rub & startled squish reactions. */
  public processCursorSignals(cursor: CursorSample | null, dt: number, calmMode: boolean): void {
    this.petMeter = Math.max(0, this.petMeter - dt * 0.75);
    this.startleTimer = Math.max(0, this.startleTimer - dt);
    this.typingBounce = Math.max(0, this.typingBounce - dt * 3.5);

    if (!cursor || this.isDragging) return;

    const dx = this.core.x - cursor.x;
    const dy = this.core.y - cursor.y;
    const dist = hypot(dx, dy);
    const cursorSpeed = hypot(cursor.vx, cursor.vy);
    const bodyRadius = this.getHitRadius();

    // Fast cursor rushing directly toward Trolly -> startled squish & slight hop back.
    if (!calmMode && dist < bodyRadius + 95 && dist > 8 && cursorSpeed > 1150) {
      const approachDot = (cursor.vx * dx + cursor.vy * dy) / dist;
      if (approachDot > 850 && this.startleTimer <= 0.1) {
        this.startleTimer = 0.72;
        this.triggerSquash(0.32);
        this.core.vx += (dx / dist) * 210;
        this.core.vy = Math.min(this.core.vy, -240);
      }
    }

    // Gentle back-and-forth cursor rubbing over Trolly -> petting purr wobble.
    if (dist <= bodyRadius + 14 && cursorSpeed > 45 && cursorSpeed < 980) {
      const delta = Math.abs(dist - this.lastPetDist) + cursorSpeed * dt * 0.015;
      this.petMeter = clamp(this.petMeter + delta * 0.032 + dt * 1.35, 0, 1);
      if (this.petMeter > 0.35) {
        this.squashVel += Math.sin(this.time * 22) * 2.2;
      }
    }
    this.lastPetDist = dist;
  }

  public step(
    dtRaw: number,
    directive: BehaviorDirective,
    ledges: readonly WindowLedge[],
    cursor: CursorSample | null,
    calmMode: boolean,
  ): void {
    const dt = clamp(dtRaw, 0.001, 0.04);
    this.time += dt;
    this.processCursorSignals(cursor, dt, calmMode);

    const prevX = this.core.x;
    const prevY = this.core.y;

    // 1. Core motion: either elastic putty drag or autonomous + gravity physics.
    if (this.isDragging && this.dragPoint) {
      const targetX = clamp(
        this.dragPoint.x + this.dragOffset.x * 0.25,
        this.core.radius + SCREEN_MARGIN,
        this.viewport.width - this.core.radius - SCREEN_MARGIN,
      );
      const targetY = clamp(
        this.dragPoint.y + this.dragOffset.y * 0.25,
        this.core.radius + SCREEN_MARGIN,
        this.viewport.height - this.core.radius - SCREEN_MARGIN,
      );
      const springK = 195;
      const damp = 18;
      this.core.vx += ((targetX - this.core.x) * springK - this.core.vx * damp) * dt;
      this.core.vy += ((targetY - this.core.y) * springK - this.core.vy * damp) * dt;
      this.core.x += this.core.vx * dt;
      this.core.y += this.core.vy * dt;
      this.contact = "none";
      this.perchedLedgeId = null;
    } else {
      const clinging =
        directive.preferCling &&
        (this.contact === "left" || this.contact === "right" || this.contact === "ceiling");
      const gravityScale = clinging ? 0.08 : directive.sleepFactor > 0.6 ? 1.15 : 1.0;

      this.core.vx += directive.moveForce.x * dt;
      this.core.vy += (GRAVITY * gravityScale + directive.moveForce.y) * dt;

      // Air / surface friction
      const dragX =
        this.contact === "floor" || this.contact === "ledge"
          ? directive.sleepFactor > 0.5
            ? 8.5
            : 4.4
          : clinging
            ? 5.5
            : 0.65;
      const dragY = clinging ? 5.5 : 0.45;
      this.core.vx *= Math.exp(-dragX * dt);
      this.core.vy *= Math.exp(-dragY * dt);

      this.core.vx = clamp(this.core.vx, -MAX_SPEED, MAX_SPEED);
      this.core.vy = clamp(this.core.vy, -MAX_SPEED, MAX_SPEED);

      this.core.x += this.core.vx * dt;
      this.core.y += this.core.vy * dt;

      this.resolveCoreCollisions(prevX, prevY, ledges, directive.preferCling);
    }

    // 2. Squash & stretch spring (volume preserving: squashX * squashY ~= 1).
    const speed = hypot(this.core.vx, this.core.vy);
    const targetSquash =
      directive.sleepFactor * 0.34 +
      directive.startleFactor * 0.22 -
      clamp(Math.abs(this.core.vy) / 2600, 0, 0.24) +
      Math.sin(this.time * (2.4 + this.petMeter * 6)) * (0.025 + this.petMeter * 0.045) +
      this.typingBounce * 0.1;

    const currentSquash = this.squashX - 1;
    this.squashVel += ((targetSquash - currentSquash) * 145 - this.squashVel * 11) * dt;
    this.squashX = clamp(1 + currentSquash + this.squashVel * dt, 0.7, 1.52);
    this.squashY = clamp(1 / this.squashX, 0.64, 1.42);

    // 3. Soft-body satellite nodes connected to core via Hooke's law springs.
    this.stepSatellites(dt, directive);

    // 4. Temporary split droplets: bounce inside screen, then magnetically re-merge.
    this.stepDroplets(dt, ledges);

    // 5. Optional fading slime trail (only in Mischief mode when moving along a surface).
    this.stepSlimeTrails(dt, directive.leaveSlimeTrail && speed > 55 && this.contact !== "none");

    // 6. Final hard invariant: EVERY blob part stays strictly inside the visible screen.
    this.enforceOnScreenBounds();
  }

  private resolveCoreCollisions(
    _prevX: number,
    prevY: number,
    ledges: readonly WindowLedge[],
    preferCling: boolean,
  ): void {
    const r = this.core.radius;
    const minX = r + SCREEN_MARGIN;
    const maxX = this.viewport.width - r - SCREEN_MARGIN;
    const minY = r + SCREEN_MARGIN;
    const maxY = this.viewport.height - r - SCREEN_MARGIN;

    let contact: SurfaceContact = "none";
    let nextLedgeId: number | null = null;

    // Check perched ledge first: if the window moved away or vanished, Trolly naturally falls!
    if (this.perchedLedgeId !== null) {
      const currentLedge = ledges.find((l) => l.id === this.perchedLedgeId);
      const stillOverLedge =
        currentLedge &&
        this.core.x >= currentLedge.x + r * 0.35 &&
        this.core.x <= currentLedge.x + currentLedge.width - r * 0.35;

      if (currentLedge && stillOverLedge && Math.abs(this.core.y + r - currentLedge.y) < 28 && this.core.vy >= -40) {
        this.core.y = currentLedge.y - r;
        this.core.vy = 0;
        contact = "ledge";
        nextLedgeId = currentLedge.id;
      } else {
        // Window moved/minimized or Trolly slid past the edge -> slip & fall naturally.
        this.perchedLedgeId = null;
      }
    }

    // Check landing on any visible OS window title-bar ledge while falling.
    if (contact === "none" && this.core.vy >= 0) {
      const prevBottom = prevY + r;
      const currBottom = this.core.y + r;
      for (const ledge of ledges) {
        if (this.core.x < ledge.x + r * 0.4 || this.core.x > ledge.x + ledge.width - r * 0.4) {
          continue;
        }
        if (prevBottom <= ledge.y + 16 && currBottom >= ledge.y) {
          const impact = this.core.vy;
          this.core.y = ledge.y - r;
          if (impact > 480) {
            this.core.vy = -impact * 0.34;
            this.triggerSquash(clamp(impact / 1400, 0.12, 0.42));
            if (impact > SPLIT_SPEED_THRESHOLD) {
              this.spawnFlingDroplets(this.core.vx, -impact * 0.5, impact);
            }
          } else {
            this.core.vy = 0;
            if (impact > 120) this.triggerSquash(clamp(impact / 1800, 0.05, 0.22));
            contact = "ledge";
            nextLedgeId = ledge.id;
          }
          break;
        }
      }
    }

    // Left / right screen walls
    if (this.core.x <= minX) {
      const impact = Math.abs(this.core.vx);
      this.core.x = minX;
      if (preferCling && impact < 550) {
        this.core.vx = 0;
        contact = "left";
      } else {
        this.core.vx = impact * 0.46;
        if (impact > 180) this.triggerSquash(-clamp(impact / 1500, 0.08, 0.34));
        if (impact > SPLIT_SPEED_THRESHOLD) {
          this.spawnFlingDroplets(this.core.vx, this.core.vy, impact);
        }
        if (impact < 90) contact = "left";
      }
    } else if (this.core.x >= maxX) {
      const impact = Math.abs(this.core.vx);
      this.core.x = maxX;
      if (preferCling && impact < 550) {
        this.core.vx = 0;
        contact = "right";
      } else {
        this.core.vx = -impact * 0.46;
        if (impact > 180) this.triggerSquash(-clamp(impact / 1500, 0.08, 0.34));
        if (impact > SPLIT_SPEED_THRESHOLD) {
          this.spawnFlingDroplets(this.core.vx, this.core.vy, impact);
        }
        if (impact < 90) contact = "right";
      }
    }

    // Top screen ceiling
    if (this.core.y <= minY) {
      const impact = Math.abs(this.core.vy);
      this.core.y = minY;
      if (preferCling && impact < 620) {
        this.core.vy = 0;
        contact = "ceiling";
      } else {
        this.core.vy = impact * 0.42;
        if (impact > 180) this.triggerSquash(clamp(impact / 1500, 0.08, 0.32));
        if (impact < 120 && preferCling) contact = "ceiling";
      }
    }

    // Bottom screen floor (always visible above taskbar)
    if (this.core.y >= maxY) {
      const impact = this.core.vy;
      this.core.y = maxY;
      if (impact > 460) {
        this.core.vy = -impact * 0.36;
        this.triggerSquash(clamp(impact / 1350, 0.14, 0.44));
        if (impact > SPLIT_SPEED_THRESHOLD) {
          this.spawnFlingDroplets(this.core.vx, -impact * 0.55, impact);
        }
      } else {
        this.core.vy = 0;
        if (impact > 110) this.triggerSquash(clamp(impact / 1700, 0.05, 0.22));
        contact = "floor";
      }
    }

    this.contact = contact;
    this.perchedLedgeId = nextLedgeId;
  }

  private stepSatellites(dt: number, directive: BehaviorDirective): void {
    const sleep = directive.sleepFactor;
    const wobbleAmp = 3.2 + this.petMeter * 5.0 + this.typingBounce * 3.5;

    for (let i = 0; i < this.satellites.length; i++) {
      const s = this.satellites[i];
      const breathe = Math.sin(this.time * 2.6 + s.phase) * wobbleAmp;
      const angle = s.baseAngle + Math.sin(this.time * 1.4 + s.phase) * 0.18;
      let ox = Math.cos(angle) * (s.orbitDist + breathe) * this.squashX;
      let oy = Math.sin(angle) * (s.orbitDist + breathe) * this.squashY;

      // Flatten into a cozy puddle when sleeping.
      if (sleep > 0.01) {
        ox *= 1 + sleep * 0.52;
        oy = oy * (1 - sleep * 0.58) + sleep * 10;
      }

      // Stretchy putty pull toward drag point for the nearest lobes.
      if (this.isDragging && this.dragPoint) {
        const pullX = this.dragPoint.x - this.core.x;
        const pullY = this.dragPoint.y - this.core.y;
        const pullFactor = i < 2 ? 0.52 : 0.12;
        ox += clamp(pullX * pullFactor, -48, 48);
        oy += clamp(pullY * pullFactor, -48, 48);
      }

      const targetX = this.core.x + ox;
      const targetY = this.core.y + oy;

      const k = this.isDragging ? 130 : 155;
      const damping = 14;
      s.vx += ((targetX - s.x) * k - s.vx * damping) * dt;
      s.vy += ((targetY - s.y) * k - s.vy * damping) * dt;
      s.x += s.vx * dt;
      s.y += s.vy * dt;

      // Neighbor spring spacing so lobes stay evenly plush and never collapse onto one pixel.
      const next = this.satellites[(i + 1) % this.satellites.length];
      const ndx = next.x - s.x;
      const ndy = next.y - s.y;
      const nd = hypot(ndx, ndy);
      const minGap = 15;
      if (nd > 0.001 && nd < minGap) {
        const push = (minGap - nd) * 14 * dt;
        const nx = ndx / nd;
        const ny = ndy / nd;
        s.x -= nx * push;
        s.y -= ny * push;
        next.x += nx * push;
        next.y += ny * push;
      }
    }
  }

  private stepDroplets(dt: number, ledges: readonly WindowLedge[]): void {
    const remaining: Droplet[] = [];
    for (const d of this.droplets) {
      d.age += dt;
      const dx = this.core.x - d.x;
      const dy = this.core.y - d.y;
      const dist = hypot(dx, dy);

      if (d.age > d.remergeDelay) {
        // Magnetic attraction back into Trolly's main goo mass.
        const pull = 1200 + Math.min(2200, (d.age - d.remergeDelay) * 1800);
        if (dist > 1) {
          d.vx += (dx / dist) * pull * dt;
          d.vy += (dy / dist) * pull * dt;
        }
        d.vx *= Math.exp(-2.8 * dt);
        d.vy *= Math.exp(-2.8 * dt);

        if (dist < this.core.radius * 0.85 || d.age > 3.6) {
          this.triggerSquash(0.08);
          continue; // Merged seamlessly back into Trolly!
        }
      } else {
        d.vy += GRAVITY * 0.85 * dt;
      }

      d.x += d.vx * dt;
      d.y += d.vy * dt;

      // Bounce off screen edges & ledges so droplets stay visible.
      const minX = d.radius + SCREEN_MARGIN;
      const maxX = this.viewport.width - d.radius - SCREEN_MARGIN;
      const minY = d.radius + SCREEN_MARGIN;
      const maxY = this.viewport.height - d.radius - SCREEN_MARGIN;

      if (d.x < minX) {
        d.x = minX;
        d.vx = Math.abs(d.vx) * 0.55;
      } else if (d.x > maxX) {
        d.x = maxX;
        d.vx = -Math.abs(d.vx) * 0.55;
      }
      if (d.y < minY) {
        d.y = minY;
        d.vy = Math.abs(d.vy) * 0.55;
      } else if (d.y > maxY) {
        d.y = maxY;
        d.vy = -Math.abs(d.vy) * 0.45;
      }

      for (const ledge of ledges) {
        if (
          d.vy > 0 &&
          d.x >= ledge.x &&
          d.x <= ledge.x + ledge.width &&
          d.y + d.radius >= ledge.y &&
          d.y - d.radius <= ledge.y + 12
        ) {
          d.y = ledge.y - d.radius;
          d.vy = -Math.abs(d.vy) * 0.4;
        }
      }

      remaining.push(d);
    }
    this.droplets = remaining;
  }

  private stepSlimeTrails(dt: number, shouldSpawn: boolean): void {
    if (shouldSpawn && hypot(this.core.x - this.lastSlimeAt.x, this.core.y - this.lastSlimeAt.y) > 26) {
      this.slimeMarks.push({
        id: this.nextId++,
        x: this.core.x,
        y: this.core.y + (this.contact === "floor" || this.contact === "ledge" ? this.core.radius * 0.65 : 0),
        radius: 9 + (this.nextId % 4) * 2,
        alpha: 0.48,
      });
      this.lastSlimeAt = { x: this.core.x, y: this.core.y };
      if (this.slimeMarks.length > 18) {
        this.slimeMarks.shift();
      }
    }

    const nextMarks: SlimeMark[] = [];
    for (const mark of this.slimeMarks) {
      mark.alpha -= dt * 0.14;
      if (mark.alpha > 0.02) nextMarks.push(mark);
    }
    this.slimeMarks = nextMarks;
  }

  /**
   * Hard always-on-screen clamp. Guarantees Trolly and every visible lobe/droplet
   * remains inside the monitor's visible bounds at all times.
   */
  public enforceOnScreenBounds(): void {
    const r = this.core.radius;
    const minX = r + SCREEN_MARGIN;
    const maxX = Math.max(minX, this.viewport.width - r - SCREEN_MARGIN);
    const minY = r + SCREEN_MARGIN;
    const maxY = Math.max(minY, this.viewport.height - r - SCREEN_MARGIN);

    if (!Number.isFinite(this.core.x) || !Number.isFinite(this.core.y)) {
      this.core.x = this.viewport.width * 0.5;
      this.core.y = this.viewport.height * 0.5;
      this.core.vx = 0;
      this.core.vy = 0;
    }

    this.core.x = clamp(this.core.x, minX, maxX);
    this.core.y = clamp(this.core.y, minY, maxY);

    for (const s of this.satellites) {
      const pad = s.radius + 2;
      s.x = clamp(s.x, pad, Math.max(pad, this.viewport.width - pad));
      s.y = clamp(s.y, pad, Math.max(pad, this.viewport.height - pad));
    }

    for (const d of this.droplets) {
      const pad = d.radius + 2;
      d.x = clamp(d.x, pad, Math.max(pad, this.viewport.width - pad));
      d.y = clamp(d.y, pad, Math.max(pad, this.viewport.height - pad));
    }
  }

  public snapshot(): BlobPhysicsSnapshot {
    return {
      core: this.core,
      satellites: this.satellites,
      droplets: this.droplets,
      slimeMarks: this.slimeMarks,
      contact: this.contact,
      perchedLedgeId: this.perchedLedgeId,
      squashX: this.squashX,
      squashY: this.squashY,
      isDragging: this.isDragging,
      dragPoint: this.dragPoint,
      petMeter: this.petMeter,
      startleTimer: this.startleTimer,
      typingBounce: this.typingBounce,
      time: this.time,
      hitRadius: this.getHitRadius(),
    };
  }
}
