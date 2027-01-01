export type RenderTier = 0 | 1 | 2;

export interface GovernorSnapshot {
  tier: RenderTier;
  avgFrameMs: number;
  dprScale: number;
  enablePostShader: boolean;
  enableWebglGoo: boolean;
  symbolBudget: number;
}

/**
 * Adaptive mobile GPU/CPU frame governor with anti-oscillation cooldown & backoff.
 * - Starts at Tier 2 when WebGL2 is available, stepping down if sustained frames exceed 23.5ms.
 * - After a step-down, enforces an escalating cooldown (180 -> 360 -> 900 frames, ~3s..15s)
 *   before retrying a higher tier so phones where Tier 2 is too heavy never thrash Tier 2 <-> Tier 1.
 */
export class FrameGovernor {
  private tier: RenderTier;
  private readonly maxTier: RenderTier;
  private sessionMaxTier: RenderTier;
  private avgMs = 16.6;
  private highStreak = 0;
  private lowStreak = 0;
  private stepUpCooldownFrames = 0;
  private demotionCount = 0;
  private lockedTier: RenderTier | null = null;
  private onTierChange?: (tier: RenderTier) => void;

  constructor(hasWebGL2: boolean, preferLean = false, onTierChange?: (tier: RenderTier) => void) {
    this.maxTier = hasWebGL2 ? 2 : 0;
    this.sessionMaxTier = this.maxTier;
    this.tier = hasWebGL2 ? (preferLean ? 1 : 2) : 0;
    this.onTierChange = onTierChange;
  }

  public setManualTier(tier: RenderTier | null): void {
    const prev = this.tier;
    this.lockedTier = tier === null ? null : (Math.min(tier, this.maxTier) as RenderTier);
    if (this.lockedTier !== null) {
      this.tier = this.lockedTier;
    } else {
      this.demotionCount = 0;
      this.stepUpCooldownFrames = 0;
      this.sessionMaxTier = this.maxTier;
    }
    if (this.tier !== prev) {
      this.onTierChange?.(this.tier);
    }
  }

  public recordFrame(frameMs: number): RenderTier {
    if (!Number.isFinite(frameMs) || frameMs <= 0) return this.tier;
    const clamped = Math.min(120, frameMs);
    this.avgMs = this.avgMs * 0.88 + clamped * 0.12;

    if (this.lockedTier !== null) return this.tier;

    if (this.stepUpCooldownFrames > 0) {
      this.stepUpCooldownFrames--;
    }

    const prev = this.tier;
    if (this.avgMs > 23.5) {
      this.highStreak++;
      this.lowStreak = 0;
      if (this.highStreak >= 24 && this.tier > 0) {
        this.tier = (this.tier - 1) as RenderTier;
        this.highStreak = 0;
        this.demotionCount = Math.min(4, this.demotionCount + 1);
        // After 3 failed attempts to hold a higher tier, lock session ceiling to this proven-stable tier
        if (this.demotionCount >= 3 && this.tier < this.sessionMaxTier) {
          this.sessionMaxTier = this.tier;
        }
        // Escalating cooldown: 5s -> 10s -> 20s -> 40s at 60fps
        this.stepUpCooldownFrames = 300 * Math.pow(2, this.demotionCount - 1);
      }
    } else if (this.avgMs <= 18.2 && this.stepUpCooldownFrames === 0) {
      this.lowStreak++;
      this.highStreak = 0;
      if (this.lowStreak >= 45 && this.tier < this.sessionMaxTier) {
        this.tier = (this.tier + 1) as RenderTier;
        this.lowStreak = 0;
      }
    } else {
      this.highStreak = Math.max(0, this.highStreak - 1);
      if (this.stepUpCooldownFrames > 0) this.lowStreak = 0;
      else this.lowStreak = Math.max(0, this.lowStreak - 1);
    }

    if (this.tier !== prev) {
      this.onTierChange?.(this.tier);
    }
    return this.tier;
  }

  public snapshot(): GovernorSnapshot {
    const t = this.tier;
    return {
      tier: t,
      avgFrameMs: Math.round(this.avgMs * 10) / 10,
      dprScale: t === 2 ? 1.5 : t === 1 ? 1.25 : 1.0,
      enablePostShader: t === 2,
      enableWebglGoo: t >= 1,
      symbolBudget: t === 2 ? 1280 : t === 1 ? 960 : 768,
    };
  }
}
