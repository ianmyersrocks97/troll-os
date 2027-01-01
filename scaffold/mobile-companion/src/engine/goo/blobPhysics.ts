export interface Vec2 {
  x: number;
  y: number;
}

export interface ViewportBounds {
  width: number;
  height: number;
}

export interface BlobNode {
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  baseAngle: number;
  orbitDist: number;
  phase: number;
}

export interface Droplet {
  id: number;
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  age: number;
  remergeDelay: number;
}

export interface BlobPhysicsSnapshot {
  core: { x: number; y: number; vx: number; vy: number; radius: number };
  satellites: readonly BlobNode[];
  droplets: readonly Droplet[];
  squashX: number;
  squashY: number;
  isDragging: boolean;
  dragPoint: Vec2 | null;
  petMeter: number;
  voiceEnergy: number;
  time: number;
}

const SATELLITE_COUNT = 6;
const MAX_SPEED = 2400;
const SPLIT_SPEED_THRESHOLD = 880;
const MAX_DROPLETS = 5;

const clamp = (v: number, min: number, max: number) => Math.max(min, Math.min(max, v));

/**
 * Mobile-tuned 60 FPS soft-body spring-mass metaball physics engine.
 * Ported from D:/Repos/trolly and adapted for edge-to-edge mobile touch + voice presence:
 * Trollie floats centered in the full viewport with elastic return springs instead of
 * falling to a desktop taskbar, while keeping putty drag, fling droplets, and petting purr.
 */
export class BlobPhysics {
  public core: { x: number; y: number; vx: number; vy: number; radius: number };
  public satellites: BlobNode[] = [];
  public droplets: Droplet[] = [];

  public squashX = 1;
  public squashY = 1;
  private squashVel = 0;

  public isDragging = false;
  public dragPoint: Vec2 | null = null;
  private dragOffset: Vec2 = { x: 0, y: 0 };
  private dragHistory: Array<{ x: number; y: number; t: number }> = [];

  public petMeter = 0;
  public voiceEnergy = 0;
  public time = 0;

  private nextId = 1;
  private lastTouchDist = 0;
  private viewport: ViewportBounds;

  constructor(viewport: ViewportBounds) {
    this.viewport = {
      width: Math.max(240, viewport.width),
      height: Math.max(320, viewport.height),
    };
    const baseR = this.computeBaseRadius();
    this.core = {
      x: this.viewport.width * 0.5,
      y: this.viewport.height * 0.48,
      vx: 0,
      vy: 0,
      radius: baseR,
    };
    this.initSatellites();
    this.enforceBounds();
  }

  private computeBaseRadius(): number {
    return clamp(Math.min(this.viewport.width, this.viewport.height) * 0.2, 54, 128);
  }

  private initSatellites(): void {
    this.satellites = [];
    const r = this.core.radius;
    for (let i = 0; i < SATELLITE_COUNT; i++) {
      const baseAngle = (i / SATELLITE_COUNT) * Math.PI * 2;
      const orbitDist = r * (0.58 + (i % 2) * 0.12);
      const radius = r * (i % 2 === 0 ? 0.64 : 0.56);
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
      height: Math.max(320, bounds.height),
    };
    const nextR = this.computeBaseRadius();
    const ratio = nextR / Math.max(1, this.core.radius);
    this.core.radius = nextR;
    for (let i = 0; i < this.satellites.length; i++) {
      this.satellites[i].orbitDist *= ratio;
      this.satellites[i].radius *= ratio;
    }
    this.enforceBounds();
  }

  public getViewport(): ViewportBounds {
    return this.viewport;
  }

  public triggerSquash(impulse: number): void {
    this.squashVel += impulse * 18;
  }

  public setVoiceEnergy(level: number): void {
    this.voiceEnergy = clamp(level, 0, 1);
  }

  public containsPoint(x: number, y: number, pad = 28): boolean {
    if (this.isDragging) return true;
    const hitR = this.core.radius * 1.45 + pad;
    return Math.hypot(x - this.core.x, y - this.core.y) <= hitR;
  }

  public beginDrag(x: number, y: number): boolean {
    if (!this.containsPoint(x, y)) return false;
    this.isDragging = true;
    this.dragPoint = { x, y };
    this.dragOffset = { x: this.core.x - x, y: this.core.y - y };
    this.dragHistory = [{ x, y, t: this.time }];
    this.triggerSquash(-0.18);
    return true;
  }

  public moveDrag(x: number, y: number): void {
    if (!this.isDragging) return;
    const cx = clamp(x, 12, this.viewport.width - 12);
    const cy = clamp(y, 12, this.viewport.height - 12);
    this.dragPoint = { x: cx, y: cy };
    this.dragHistory.push({ x: cx, y: cy, t: this.time });
    while (this.dragHistory.length > 8) this.dragHistory.shift();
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
      vx = clamp(((last.x - first.x) / dt) * 1.05, -MAX_SPEED, MAX_SPEED);
      vy = clamp(((last.y - first.y) / dt) * 1.05, -MAX_SPEED, MAX_SPEED);
    }
    this.core.vx = vx;
    this.core.vy = vy;
    this.dragPoint = null;
    this.dragHistory = [];

    const speed = Math.hypot(vx, vy);
    const flung = speed > 380;
    if (speed > SPLIT_SPEED_THRESHOLD) {
      this.spawnDroplets(vx, vy, speed);
    }
    return { flung, speed };
  }

  public petAt(x: number, y: number, dt: number): void {
    const dist = Math.hypot(x - this.core.x, y - this.core.y);
    if (dist <= this.core.radius * 1.55) {
      const delta = Math.abs(dist - this.lastTouchDist);
      this.petMeter = clamp(this.petMeter + delta * 0.025 + dt * 1.2, 0, 1);
      if (this.petMeter > 0.3) {
        this.squashVel += Math.sin(this.time * 20) * 1.8;
      }
    }
    this.lastTouchDist = dist;
  }

  public spawnDroplets(vx: number, vy: number, speed: number): void {
    const count = speed > 1400 ? 3 : 2;
    const baseAngle = Math.atan2(vy, vx);
    for (let i = 0; i < count; i++) {
      if (this.droplets.length >= MAX_DROPLETS) break;
      const spread = (i - (count - 1) / 2) * 0.48;
      const angle = baseAngle + spread;
      const dropSpeed = clamp(speed * (0.5 + i * 0.12), 240, MAX_SPEED * 0.8);
      this.droplets.push({
        id: this.nextId++,
        x: this.core.x + Math.cos(angle) * this.core.radius * 0.55,
        y: this.core.y + Math.sin(angle) * this.core.radius * 0.55,
        vx: Math.cos(angle) * dropSpeed,
        vy: Math.sin(angle) * dropSpeed,
        radius: this.core.radius * (0.24 + (i % 2) * 0.07),
        age: 0,
        remergeDelay: 0.35 + i * 0.12,
      });
    }
    this.triggerSquash(-0.26);
  }

  public step(dtRaw: number, calmMode = false, sleepFactor = 0): void {
    const dt = clamp(dtRaw, 0.001, 0.04);
    this.time += dt;
    this.petMeter = Math.max(0, this.petMeter - dt * 0.65);

    const anchorX = this.viewport.width * 0.5;
    const anchorY = this.viewport.height * (0.47 + sleepFactor * 0.14);

    if (this.isDragging && this.dragPoint) {
      const tx = clamp(
        this.dragPoint.x + this.dragOffset.x * 0.25,
        this.core.radius + 10,
        this.viewport.width - this.core.radius - 10,
      );
      const ty = clamp(
        this.dragPoint.y + this.dragOffset.y * 0.25,
        this.core.radius + 10,
        this.viewport.height - this.core.radius - 10,
      );
      this.core.vx += ((tx - this.core.x) * 185 - this.core.vx * 18) * dt;
      this.core.vy += ((ty - this.core.y) * 185 - this.core.vy * 18) * dt;
    } else {
      const bobX = calmMode ? 0 : Math.sin(this.time * 0.9) * 10;
      const bobY = calmMode ? 0 : Math.sin(this.time * 1.65) * 14 * (1 - sleepFactor * 0.7);
      const k = 28;
      const damp = 7.4;
      this.core.vx += ((anchorX + bobX - this.core.x) * k - this.core.vx * damp) * dt;
      this.core.vy += ((anchorY + bobY - this.core.y) * k - this.core.vy * damp) * dt;
    }

    this.core.vx = clamp(this.core.vx, -MAX_SPEED, MAX_SPEED);
    this.core.vy = clamp(this.core.vy, -MAX_SPEED, MAX_SPEED);
    this.core.x += this.core.vx * dt;
    this.core.y += this.core.vy * dt;

    // Bounce cleanly against screen edges
    const minX = this.core.radius + 8;
    const maxX = this.viewport.width - this.core.radius - 8;
    const minY = this.core.radius + 8;
    const maxY = this.viewport.height - this.core.radius - 8;
    if (this.core.x < minX) {
      this.core.x = minX;
      this.core.vx = Math.abs(this.core.vx) * 0.52;
      this.triggerSquash(-0.18);
    } else if (this.core.x > maxX) {
      this.core.x = maxX;
      this.core.vx = -Math.abs(this.core.vx) * 0.52;
      this.triggerSquash(-0.18);
    }
    if (this.core.y < minY) {
      this.core.y = minY;
      this.core.vy = Math.abs(this.core.vy) * 0.52;
      this.triggerSquash(0.18);
    } else if (this.core.y > maxY) {
      this.core.y = maxY;
      this.core.vy = -Math.abs(this.core.vy) * 0.52;
      this.triggerSquash(0.2);
    }

    // Volume-preserving squash & stretch driven by sleep, petting, and live speech energy
    const voicePulse = this.voiceEnergy * Math.sin(this.time * 18) * 0.14;
    const targetSquash =
      sleepFactor * 0.32 +
      voicePulse +
      (calmMode ? 0 : Math.sin(this.time * (2.3 + this.petMeter * 5.5)) * (0.03 + this.petMeter * 0.05));
    const cur = this.squashX - 1;
    this.squashVel += ((targetSquash - cur) * 145 - this.squashVel * 11) * dt;
    this.squashX = clamp(1 + cur + this.squashVel * dt, 0.72, 1.48);
    this.squashY = clamp(1 / this.squashX, 0.66, 1.38);

    // Satellites
    const wobbleAmp = calmMode ? 0 : (this.core.radius * 0.08) + this.petMeter * 10 + this.voiceEnergy * 16;
    for (let i = 0; i < this.satellites.length; i++) {
      const s = this.satellites[i];
      const breathe = Math.sin(this.time * 2.5 + s.phase) * wobbleAmp;
      const angle = s.baseAngle + (calmMode ? 0 : Math.sin(this.time * 1.3 + s.phase) * 0.22);
      let ox = Math.cos(angle) * (s.orbitDist + breathe) * this.squashX;
      let oy = Math.sin(angle) * (s.orbitDist + breathe) * this.squashY;
      if (sleepFactor > 0.01) {
        ox *= 1 + sleepFactor * 0.48;
        oy = oy * (1 - sleepFactor * 0.55) + sleepFactor * 16;
      }
      if (this.isDragging && this.dragPoint) {
        const pull = i < 2 ? 0.5 : 0.12;
        ox += clamp((this.dragPoint.x - this.core.x) * pull, -64, 64);
        oy += clamp((this.dragPoint.y - this.core.y) * pull, -64, 64);
      }
      const k = this.isDragging ? 130 : 150;
      s.vx += ((this.core.x + ox - s.x) * k - s.vx * 13.5) * dt;
      s.vy += ((this.core.y + oy - s.y) * k - s.vy * 13.5) * dt;
      s.x += s.vx * dt;
      s.y += s.vy * dt;
    }

    // Droplets magnetically re-merge
    const nextDrops: Droplet[] = [];
    for (const d of this.droplets) {
      d.age += dt;
      const dx = this.core.x - d.x;
      const dy = this.core.y - d.y;
      const dist = Math.hypot(dx, dy);
      if (d.age > d.remergeDelay) {
        const pull = 1350 + Math.min(2400, (d.age - d.remergeDelay) * 1900);
        if (dist > 1) {
          d.vx += (dx / dist) * pull * dt;
          d.vy += (dy / dist) * pull * dt;
        }
        d.vx *= Math.exp(-2.8 * dt);
        d.vy *= Math.exp(-2.8 * dt);
        if (dist < this.core.radius * 0.85 || d.age > 3.2) {
          this.triggerSquash(0.09);
          continue;
        }
      }
      d.x += d.vx * dt;
      d.y += d.vy * dt;
      if (d.x < d.radius + 6) { d.x = d.radius + 6; d.vx = Math.abs(d.vx) * 0.6; }
      if (d.x > this.viewport.width - d.radius - 6) { d.x = this.viewport.width - d.radius - 6; d.vx = -Math.abs(d.vx) * 0.6; }
      if (d.y < d.radius + 6) { d.y = d.radius + 6; d.vy = Math.abs(d.vy) * 0.6; }
      if (d.y > this.viewport.height - d.radius - 6) { d.y = this.viewport.height - d.radius - 6; d.vy = -Math.abs(d.vy) * 0.6; }
      nextDrops.push(d);
    }
    this.droplets = nextDrops;
    this.enforceBounds();
  }

  public enforceBounds(): void {
    const r = this.core.radius;
    const minX = r + 6;
    const maxX = Math.max(minX, this.viewport.width - r - 6);
    const minY = r + 6;
    const maxY = Math.max(minY, this.viewport.height - r - 6);
    this.core.x = clamp(Number.isFinite(this.core.x) ? this.core.x : this.viewport.width * 0.5, minX, maxX);
    this.core.y = clamp(Number.isFinite(this.core.y) ? this.core.y : this.viewport.height * 0.5, minY, maxY);
    for (const s of this.satellites) {
      s.x = clamp(s.x, s.radius + 2, Math.max(s.radius + 2, this.viewport.width - s.radius - 2));
      s.y = clamp(s.y, s.radius + 2, Math.max(s.radius + 2, this.viewport.height - s.radius - 2));
    }
  }

  public snapshot(): BlobPhysicsSnapshot {
    return {
      core: this.core,
      satellites: this.satellites,
      droplets: this.droplets,
      squashX: this.squashX,
      squashY: this.squashY,
      isDragging: this.isDragging,
      dragPoint: this.dragPoint,
      petMeter: this.petMeter,
      voiceEnergy: this.voiceEnergy,
      time: this.time,
    };
  }
}
