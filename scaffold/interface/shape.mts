import {publicWord,type PublicLabel} from './letters.mts'

// Top-left first, in row order. Inputs are linear light or linear ink coverage.
// Weight pixels by overlap so even a 22 x 34 glyph has six equal-area regions.
export function six(width:number,height:number,samples:ArrayLike<number>){
  if(!Number.isSafeInteger(width)||!Number.isSafeInteger(height)||width<1||height<1||
    width*height!==samples.length)throw RangeError('Invalid cell')
  const out=new Float64Array(6)
  for(let y=0;y<height;y++)for(let x=0;x<width;x++){
    const value=samples[y*width+x]
    if(!Number.isFinite(value)||value<0||value>1)throw RangeError('Invalid linear sample')
    for(let j=0;j<3;j++){
      const dy=Math.min(3*y+3,(j+1)*height)-Math.max(3*y,j*height)
      if(dy<=0)continue
      for(let i=0;i<2;i++){
        const dx=Math.min(2*x+2,(i+1)*width)-Math.max(2*x,i*width)
        if(dx>0)out[2*j+i]+=value*dx*dy
      }
    }
  }
  return out.map(n=>n/samples.length)
}

// Current atlas only. The existing ramp/edge picker supplies the fallback.
export function matchShape(cell:Float64Array,table:readonly Float64Array[],ids:readonly number[],fallback:number){
  if(ids.length>110||cell.length!==6)throw RangeError('Invalid shape lookup')
  let best=Infinity,answer=fallback
  for(const id of ids){
    if(!Number.isInteger(id)||id<0||id>=110||table[id]?.length!==6)throw RangeError('Invalid glyph')
    let score=0
    for(let i=0;i<6;i++)score+=(cell[i]-table[id][i])**2
    if(score<best||(score===best&&id<answer)){best=score;answer=id}
  }
  return answer
}

export function wordGlyph(label:PublicLabel,offset:number,edge:Float64Array|null,
  table:readonly Float64Array[],fallback:number){
  const word=publicWord(label)
  if(!word||!Number.isSafeInteger(offset)||offset<0)return fallback
  const ids=Array.from(word,c=>c.charCodeAt(0)-17)
  return edge?matchShape(edge,table,ids,fallback):ids[offset%ids.length]
}
