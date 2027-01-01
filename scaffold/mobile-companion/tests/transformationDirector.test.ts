import { describe, expect, it } from 'vitest';
import { TransformationDirector } from '../src/engine/transformationDirector';

describe('TransformationDirector', () => {
  it('loads all 251 baked 3D models, 40 2D forms, and 13 Pantheon styles', () => {
    const dir = new TransformationDirector();
    expect(dir.modelCount).toBe(251);
    expect(dir.form2dCount).toBe(40);
    expect(dir.styleCount).toBe(13);
  });

  it('dynamically transforms into PC-linked/research forms by conversation phase', () => {
    const dir = new TransformationDirector();
    const res = dir.setPhase('researching');
    expect(res.engine).toBe('morph3d');
    expect(res.model3dId).toBe('hermes');
    expect(res.pantheonStyleId).toBe('encrypted_ascii_swarm');
    expect(res.postShader).toBe('bayer_halftone');

    const stopped = dir.setPhase('stopped');
    expect(stopped.model3dId).toBe('item_athena_shield');
    expect(stopped.mood).toBe('angry');
  });

  it('supports natural voice commands for shapes, styles, and engines', () => {
    const dir = new TransformationDirector();
    const kraken = dir.reactToUtterance('Hey Trollie, morph into a kraken!');
    expect(kraken?.engine).toBe('morph3d');
    expect(kraken?.model3dId).toBe('kraken');

    const style = dir.reactToUtterance('Switch to origami style');
    expect(style?.pantheonStyleId).toBe('origami_folder');
    expect(style?.postShader).toBe('torn_paper');

    const goo = dir.reactToUtterance('Turn back into goo mode');
    expect(goo?.engine).toBe('goo');
  });
});
