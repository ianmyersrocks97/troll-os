// Match the geometry of a structural stroke to the original engraved type.
// Sort the printable alphabet by measured ink, as inkSheet does. In each of
// 32 weight ranges retain four similar characters, so a highlight can turn
// a diagonal into a heavier diagonal without erasing the material's rhythm.
// This lookup is built once, never per frame. It needs 12 KiB on the GPU.
let cached
export function buildTypeCases(atlas) {
  if(cached)return cached
  const alphabet=[]
  for(let code=33;code<=126;code++) {
    const shape=new Float32Array(22)
    let ink=0
    for(let y=0;y<12;y++) for(let x=0;x<8;x++) {
      if(!atlas[(Math.floor(code/16)*12+y)*128+(code%16)*8+x])continue
      ink++
      shape[Math.floor(x/2)+4*Math.floor(y/3)]++
      shape[16+Math.min(2,Math.floor((x+y)/6))]++
      shape[19+Math.min(2,Math.floor((7-x+y)/6))]++
    }
    const scale=Math.hypot(...shape)
    if(scale>0)for(let j=0;j<shape.length;j++) shape[j]/=scale
    alphabet.push({code,ink,shape})
  }
  // Both diagonal projections span 0..18. The last bin includes the corner.
  const ranked=alphabet.slice().sort((a,b)=>a.ink-b.ink || a.code-b.code)
  const out=new Uint8Array(96*32*4)
  for(const {code,shape} of alphabet) {
    const likeness=ranked.map(item=>{
      let dot=0
      for(let i=0;i<shape.length;i++)dot+=item.shape[i]*shape[i]
      return dot
    })
    for(let band=0;band<32;band++) {
      const k=Math.round(band*(ranked.length-1)/31)
      const start=Math.max(0,k-14), end=Math.min(ranked.length,k+15)
      const scores=[]
      for(let i=start;i<end;i++) {
        scores.push({code:ranked[i].code,score:likeness[i]-.00085*(k-i)**2})
      }
      scores.sort((a,b)=>b.score-a.score || a.code-b.code)
      for(let i=0;i<4;i++) out[(band*96+code-32)*4+i]=scores[i].code
    }
  }
  // Column zero is the unconditioned engraving ramp for untagged surfaces.
  for(let band=0;band<32;band++)for(let j=0;j<4;j++)
    out[band*96*4+j]=ranked[Math.round((band*4+j)/127*(ranked.length-1))].code
  cached=out
  return cached
}
