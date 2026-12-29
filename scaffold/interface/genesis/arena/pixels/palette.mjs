export const pixelPalette32 = Object.freeze([
  '#0e1018','#181923','#252535','#3a384a','#545164','#737085','#9c99a7','#cec9c9',
  '#2b1a26','#49232b','#713136','#a84a49','#d57258','#efaa79','#f6cc9c','#fff0cd',
  '#251f26','#453230','#6b4c36','#946b3d','#bc8e4f','#dfb963','#e8d489','#f2e5b0',
  '#122731','#173a49','#256072','#3e8590','#68aeab','#24483d','#477052','#879b62'
])

export const pixelPalette64 = Object.freeze([...pixelPalette32,
  '#1e1531','#33204a','#4b3262','#684c81','#8965a5','#af8bbb','#d8aed2','#f4d5db',
  '#211b32','#282652','#333577','#455399','#6282c5','#86a6dd','#aacbec','#d5e6fa',
  '#172928','#243b29','#36562f','#507b38','#78a751','#9acb74','#bde696','#d7e8b5',
  '#481c34','#652142','#8a2d4f','#b03e62','#ce6277','#e48798','#f1b0ae','#f9d7c0'
])

export function paletteTexture(T, colors) {
  const rgb = colors.map(hex => [1,3,5].map(i => parseInt(hex.slice(i,i+2),16)))
  const data = new Uint8Array(32*32*32*4)
  // Build once per palette rather than searching 32/64 candidates per fragment.
  // Red-mean distance weights perceptual chroma without requiring float textures.
  for (let b=0; b<32; b++) for (let g=0; g<32; g++) for (let r=0; r<32; r++) {
    const r8 = (r+.5)*8, g8 = (g+.5)*8, b8 = (b+.5)*8
    let best = Infinity, nearest = rgb[0]
    for (const option of rgb) {
      const [rr,gg,bb] = option
      const dr = rr-r8, dg = gg-g8, db = bb-b8, red = (rr+r8)/512
      const d = (2+red)*dr*dr + 4*dg*dg + (3-red)*db*db
      if (d < best) { best = d; nearest = option }
    }
    const i = 4*(r+32*b+1024*g)
    data.set(nearest,i)
    data[i+3] = 255
  }
  const texture = new T.DataTexture(data,1024,32)
  texture.name = 'Pixel art perceptual color lookup'
  texture.needsUpdate = true
  return texture
}
