import { EMOTIONS, GUIDES } from './boards.mjs';

export const RELIEF_LAYOUT = Object.freeze({ width: 224, height: 256, columns: 4, rows: 3, poses: EMOTIONS.length });
export const RELIEF_LIMIT = 2_500_000;
// Drawn by guide.mjs and baked by bake-relief.mjs. The other guides' poses are baked from their 3D packs by bake-pack-art.mjs.
export const CARVED = Object.freeze(['poseidon', 'daedalus', 'hermes', 'athena', 'hephaestus', 'apollo']);
const guideIds = new Set(GUIDES.map(guide => guide.id));

export function reliefTemplate(guide) {
  const id = typeof guide === 'string' ? guide : guide?.id;
  if (!guideIds.has(id)) throw new RangeError('Unknown relief guide');
  return 'pose-relief-' + id;
}

export function reliefRect(guide, emotion) {
  reliefTemplate(guide);
  const { width, height, columns, poses } = RELIEF_LAYOUT;
  if (!Number.isInteger(emotion) || emotion < 0 || emotion >= poses) throw new RangeError('Invalid relief pose');
  return [(emotion % columns) * width, Math.floor(emotion / columns) * height, width, height];
}

export async function loadRelief(guide) {
  const source = document.getElementById(reliefTemplate(guide))?.content.textContent.trim();
  if (!source || source.length > Math.ceil(RELIEF_LIMIT / 3) * 4) throw new Error('Relief atlas unavailable');
  const image = new Image();
  image.src = 'data:image/webp;base64,' + source;
  await image.decode();
  const { width, height, columns, rows } = RELIEF_LAYOUT;
  if (image.naturalWidth !== width * columns || image.naturalHeight !== height * rows) throw new Error('Invalid relief atlas size');
  return image;
}
