// Participates in the regular scene AND a depth-tested coverage draw. The
// latter preserves thin ribbons, lines and particle sprites that never write Z.
export const UNSHADED_LAYER=27
export function keepOverlay(root) {
  root.traverse(o=>{
    if(o.material) o.layers.enable(UNSHADED_LAYER)
  })
  return root
}
