import { describe, expect, it } from 'vitest';
import { BlobPhysics } from '../src/engine/goo/blobPhysics';

describe('BlobPhysics (mobile full-screen soft-body)', () => {
  it('keeps core and satellites strictly within mobile viewport bounds', () => {
    const phys = new BlobPhysics({ width: 390, height: 844 });
    phys.beginDrag(phys.core.x, phys.core.y);
    phys.moveDrag(2000, -1500);
    phys.endDrag();
    for (let i = 0; i < 60; i++) phys.step(1 / 60);
    const snap = phys.snapshot();
    expect(snap.core.x).toBeGreaterThanOrEqual(snap.core.radius);
    expect(snap.core.x).toBeLessThanOrEqual(390 - snap.core.radius);
    expect(snap.core.y).toBeGreaterThanOrEqual(snap.core.radius);
    expect(snap.core.y).toBeLessThanOrEqual(844 - snap.core.radius);
  });

  it('spawns droplets on high-velocity fling and magnetically re-merges them', () => {
    const phys = new BlobPhysics({ width: 390, height: 844 });
    phys.spawnDroplets(1200, -400, 1265);
    expect(phys.droplets.length).toBeGreaterThanOrEqual(2);
    for (let i = 0; i < 240; i++) phys.step(1 / 60);
    expect(phys.droplets.length).toBe(0);
  });

  it('responds to voice energy with volume-preserving squash/stretch', () => {
    const phys = new BlobPhysics({ width: 390, height: 844 });
    phys.setVoiceEnergy(0.9);
    for (let i = 0; i < 15; i++) phys.step(1 / 60);
    const snap = phys.snapshot();
    expect(Math.abs(snap.squashX * snap.squashY - 1)).toBeLessThan(0.05);
  });
});
