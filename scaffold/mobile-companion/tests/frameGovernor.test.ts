import { describe, expect, it } from 'vitest';
import { FrameGovernor } from '../src/engine/shaders/frameGovernor';

describe('FrameGovernor', () => {
  it('starts at Tier 0 when WebGL2 is unavailable', () => {
    const gov = new FrameGovernor(false);
    const snap = gov.snapshot();
    expect(snap.tier).toBe(0);
    expect(snap.enableWebglGoo).toBe(false);
    expect(snap.enablePostShader).toBe(false);
  });

  it('steps down under slow frames and steps back up on 60Hz on-budget (16.67ms) frames', () => {
    const transitions: number[] = [];
    const gov = new FrameGovernor(true, true, (tier) => transitions.push(tier));
    expect(gov.snapshot().tier).toBe(1);

    // 60Hz phones run at ~16.67ms -> must step up to Tier 2 so 13 post-shaders work!
    for (let i = 0; i < 60; i++) gov.recordFrame(16.67);
    expect(gov.snapshot().tier).toBe(2);
    expect(transitions).toContain(2);

    // Sustained slow frames -> steps down cleanly
    for (let i = 0; i < 60; i++) gov.recordFrame(32);
    expect(gov.snapshot().tier).toBeLessThan(2);
  });

  it('prevents Tier 2 <-> Tier 1 oscillation with escalating cooldown', () => {
    let flips = 0;
    const gov = new FrameGovernor(true, false, () => flips++);
    // Simulate 60 seconds (3600 frames) where Tier 2 is too heavy (28ms) and Tier 1 is smooth (16.6ms)
    for (let i = 0; i < 3600; i++) {
      gov.recordFrame(gov.snapshot().tier === 2 ? 28 : 16.6);
    }
    expect(flips).toBeLessThanOrEqual(8);
  });

  it('honors manual tier lock without exceeding hardware max tier', () => {
    const gov = new FrameGovernor(false);
    gov.setManualTier(2);
    expect(gov.snapshot().tier).toBe(0);
  });
});
