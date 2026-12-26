// Where he sits: at an edge, some way along it. Kept as a side and a share, so it is right on any screen and after a turn of the phone.
const clamp = (v, a, b) => Math.max(a, Math.min(b, v))
/** A point on the screen becomes a place at the nearest edge. With a kept place: that place if it is one, else null. */
export function spotOf(p, size) {
  if (!size) return ['left', 'right', 'top', 'bottom'].includes(p?.side) && p.k >= 0 && p.k <= 1 ? {side: p.side, k: p.k} : null
  const {w, h} = size, [side] = [['left', p.x], ['right', w - p.x], ['top', p.y], ['bottom', h - p.y]].sort((a, b) => a[1] - b[1])[0]
  return {side, k: clamp(side === 'left' || side === 'right' ? p.y / h : p.x / w, 0, 1)}
}
/** His middle, for a body bw by bh, inside what the notch leaves. */
export function parkAt({side, k}, {w, h, safe: [t, r, b, l], bw, bh}) {
  const x0 = l + bw / 2, x1 = Math.max(x0, w - r - bw / 2), y0 = t + bh / 2, y1 = Math.max(y0, h - b - bh / 2)
  return [side === 'left' ? x0 : side === 'right' ? x1 : clamp(k * w, x0, x1), side === 'top' ? y0 : side === 'bottom' ? y1 : clamp(k * h, y0, y1)]
}
