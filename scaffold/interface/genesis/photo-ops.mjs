// Stage 1B, slot M07: photo operations in the browser (canvas), no library.
// The pure half (this file down to the browser section) reads untrusted bytes:
// every read is bounds-checked, nothing is looked up on a plain object by a
// key that came from a file or a person, and no file is ever shown as markup.
import {PHOTO} from './photo-settings.mjs'

const {min,max,round,floor}=Math

// Type by content, never by extension or the browser's MIME guess.
export function sniff(bytes){
  const b=bytes,at=(i,...v)=>v.every((x,k)=>b[i+k]===x)
  if(b.length>=3&&at(0,0xff,0xd8,0xff))return {type:'jpeg',mime:'image/jpeg'}
  if(b.length>=8&&at(0,0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a))return {type:'png',mime:'image/png'}
  if(b.length>=12&&at(0,0x52,0x49,0x46,0x46)&&at(8,0x57,0x45,0x42,0x50))return {type:'webp',mime:'image/webp'}
  // Named refusals, so the person knows why.
  if(b.length>=4&&at(0,0x47,0x49,0x46,0x38))return {refused:'GIF is not opened here. Choose a JPEG, PNG or WebP photo.'}
  if(b.length>=12&&at(4,0x66,0x74,0x79,0x70))return {refused:'HEIC and other camera formats are not opened in this browser build. Export the photo as JPEG first.'}
  let i=0
  if(at(0,0xef,0xbb,0xbf))i=3
  while(i<b.length&&i<512&&(b[i]===0x20||b[i]===0x09||b[i]===0x0a||b[i]===0x0d))i++
  if(b[i]===0x3c)return {refused:'SVG and web pages are never opened as pictures.'}
  return {refused:'This is not a JPEG, PNG or WebP photo.'}
}

const u16be=(b,i)=>b[i]<<8|b[i+1]
const u32be=(b,i)=>(b[i]<<24|b[i+1]<<16|b[i+2]<<8|b[i+3])>>>0
const u24le=(b,i)=>b[i]|b[i+1]<<8|b[i+2]<<16
const has=(b,i,n)=>i>=0&&i+n<=b.length

// EXIF in a TIFF block: Orientation (0x0112) and whether a GPS IFD with any
// entry exists (0x8825). Anything malformed reads as "no EXIF".
export function readExif(b,start,end){
  const out={orientation:1,gps:false,exif:true}
  try{
    if(!has(b,start,8)||end>b.length)throw 0
    const le=b[start]===0x49&&b[start+1]===0x49
    if(!le&&!(b[start]===0x4d&&b[start+1]===0x4d))throw 0
    const r16=i=>{if(i<start||i+2>end)throw 0;return le?b[i]|b[i+1]<<8:u16be(b,i)}
    const r32=i=>{if(i<start||i+4>end)throw 0;return le?(b[i]|b[i+1]<<8|b[i+2]<<16|b[i+3]<<24)>>>0:u32be(b,i)}
    if(r16(start+2)!==42)throw 0
    const ifd=start+r32(start+4),n=r16(ifd)
    if(n>512)throw 0
    for(let k=0;k<n;k++){
      const e=ifd+2+k*12,tag=r16(e)
      if(tag===0x0112){const v=r16(e+8);out.orientation=v>=1&&v<=8?v:1}
      else if(tag===0x8825){const g=start+r32(e+8);out.gps=r16(g)>0}
    }
  }catch{return {orientation:1,gps:false,exif:false}}
  return out
}

// A TIFF block, with or without the "Exif\0\0" prefix some writers keep.
function exifBlock(b,start,end){
  if(has(b,start,6)&&b[start]===0x45&&b[start+1]===0x78&&b[start+2]===0x69&&b[start+3]===0x66&&b[start+4]===0&&b[start+5]===0)start+=6
  return readExif(b,start,end)
}

// Pixel size from the header, before anything is decoded, so a small file
// that claims a huge image is refused without allocating it.
export function inspect(bytes){
  const s=sniff(bytes)
  if(s.refused)return {ok:false,reason:s.refused}
  const b=bytes
  let width=0,height=0,orientation=1,gps=false,metadata=[]
  if(s.type==='png'){
    if(!has(b,16,8)||String.fromCharCode(b[12],b[13],b[14],b[15])!=='IHDR')return {ok:false,reason:'The PNG header is damaged.'}
    width=u32be(b,16);height=u32be(b,20)
    // Text chunks can hold anything (a note, a place): report, never keep.
    for(let i=8;has(b,i,12);){
      const len=u32be(b,i),type=String.fromCharCode(b[i+4],b[i+5],b[i+6],b[i+7])
      if(['tEXt','zTXt','iTXt','eXIf','tIME'].includes(type)&&!metadata.includes(type))metadata.push(type)
      // eXIf carries a TIFF block: Chrome turns the picture by its orientation.
      if(type==='eXIf'&&has(b,i+8,len)){const e=exifBlock(b,i+8,i+8+len);orientation=e.orientation;gps=gps||e.gps}
      if(type==='IEND'||len>b.length)break
      i+=12+len
    }
  }else if(s.type==='webp'){
    const chunk=has(b,12,4)&&String.fromCharCode(b[12],b[13],b[14],b[15])
    if(chunk==='VP8 '&&has(b,26,4)){width=(b[26]|b[27]<<8)&0x3fff;height=(b[28]|b[29]<<8)&0x3fff}
    else if(chunk==='VP8L'&&has(b,21,4)&&b[20]===0x2f){
      width=1+(b[21]|(b[22]&0x3f)<<8);height=1+(b[22]>>6|b[23]<<2|(b[24]&0x0f)<<10)
    }else if(chunk==='VP8X'&&has(b,24,6)){
      width=1+u24le(b,24);height=1+u24le(b,27)
      if(b[20]&0x08)metadata.push('EXIF')
      if(b[20]&0x04)metadata.push('XMP')
      // The chunks after VP8X: an EXIF chunk holds a TIFF block. Chrome does not
      // turn a WebP by its EXIF orientation (checked on fixtures/photos/orient6.webp),
      // so only the location is read: the size stays the one that is decoded.
      for(let i=12;has(b,i,8);){
        const type=String.fromCharCode(b[i],b[i+1],b[i+2],b[i+3]),len=(b[i+4]|b[i+5]<<8|b[i+6]<<16|b[i+7]<<24)>>>0
        if(type==='EXIF'&&has(b,i+8,len)){gps=gps||exifBlock(b,i+8,i+8+len).gps;break}
        if(len>b.length)break
        i+=8+len+(len&1)
      }
    }else return {ok:false,reason:'The WebP header is damaged.'}
  }else{
    // JPEG: walk the markers up to the first frame header.
    let i=2
    for(;;){
      if(!has(b,i,4))return {ok:false,reason:'The JPEG has no readable frame header.'}
      if(b[i]!==0xff)return {ok:false,reason:'The JPEG is damaged.'}
      const m=b[i+1]
      if(m===0xff){i++;continue}
      if(m===0xd8||m===0x01||(m>=0xd0&&m<=0xd7)){i+=2;continue}
      const len=u16be(b,i+2)
      if(len<2)return {ok:false,reason:'The JPEG is damaged.'}
      const body=i+4
      if(m===0xe1&&has(b,body,6)&&String.fromCharCode(...b.subarray(body,body+4))==='Exif'&&b[body+4]===0&&b[body+5]===0){
        const e=readExif(b,body+6,min(b.length,i+2+len))
        orientation=e.orientation;gps=gps||e.gps
        if(e.exif&&!metadata.includes('EXIF'))metadata.push('EXIF')
      }else if(m===0xe1&&!metadata.includes('XMP'))metadata.push('XMP')
      else if(m===0xe2&&!metadata.includes('ICC'))metadata.push('ICC')
      else if(m===0xfe&&!metadata.includes('comment'))metadata.push('comment')
      if(m>=0xc0&&m<=0xcf&&m!==0xc4&&m!==0xc8&&m!==0xcc){
        if(!has(b,i+5,4))return {ok:false,reason:'The JPEG frame header is cut off.'}
        height=u16be(b,i+5);width=u16be(b,i+7)
        break
      }
      if(m===0xda)return {ok:false,reason:'The JPEG has no readable frame header.'}
      i+=2+len
    }
  }
  if(!width||!height)return {ok:false,reason:'The picture has no size.'}
  if(width>PHOTO.input.maxSide||height>PHOTO.input.maxSide||width*height>PHOTO.input.maxPixels)
    return {ok:false,reason:'The picture is '+width+' × '+height+'. The limit here is '+PHOTO.input.maxPixels/1e6+' megapixels and '+PHOTO.input.maxSide+' px a side.'}
  const swap=orientation>=5
  return {ok:true,type:s.type,mime:s.mime,stored:{width,height},width:swap?height:width,height:swap?width:height,orientation,gps,metadata}
}

// Edit settings: read strictly, since they come back from storage and from
// tool files. Unknown or out-of-range values are refused, never coerced.
export const FITS=['long','width','height','percent']
export const FORMATS=['jpeg','png','webp']
export const MIME={jpeg:'image/jpeg',png:'image/png',webp:'image/webp'}
export const EXT={jpeg:'jpg',png:'png',webp:'webp'}
const own=(o,k)=>o!==null&&typeof o==='object'&&Object.hasOwn(o,k)
export function readParams(v){
  if(v===null||typeof v!=='object'||Array.isArray(v))throw Error('Invalid settings')
  for(const k of Object.keys(v))if(!['fit','size','format','quality','enlarge','crop'].includes(k))throw Error('Unknown setting')
  const fit=own(v,'fit')?v.fit:null,size=own(v,'size')?v.size:null,format=own(v,'format')?v.format:null
  if(!FITS.includes(fit)||!FORMATS.includes(format))throw Error('Invalid settings')
  const [lo,hi]=fit==='percent'?PHOTO.limits.percent:PHOTO.limits.side
  if(!Number.isInteger(size)||size<lo||size>hi)throw Error('Size out of range')
  const quality=own(v,'quality')?v.quality:PHOTO.defaults.quality
  if(typeof quality!=='number'||!(quality>=PHOTO.limits.quality[0]&&quality<=PHOTO.limits.quality[1]))throw Error('Quality out of range')
  const enlarge=own(v,'enlarge')?v.enlarge:false
  if(typeof enlarge!=='boolean')throw Error('Invalid settings')
  let crop=own(v,'crop')?v.crop:null
  if(crop!==null){
    const c={}
    for(const k of ['left','top','width','height']){
      const x=own(crop,k)?crop[k]:NaN
      if(typeof x!=='number'||!(x>=0&&x<=1))throw Error('Invalid crop')
      c[k]=x
    }
    if(Object.keys(crop).length!==4||c.width<=0||c.height<=0||c.left+c.width>1.0000001||c.top+c.height>1.0000001)throw Error('Invalid crop')
    crop=Object.freeze(c)
  }
  return Object.freeze({fit,size,format,quality,enlarge,crop})
}
export const defaultParams=()=>readParams({...PHOTO.defaults,crop:null})

// The exact output size for a picture of this (display) size. Pure; the
// browser half draws exactly this. Never enlarges unless asked.
export function plan(src,params){
  const W=src.width,H=src.height
  const c=params.crop
  let x=0,y=0,w=W,h=H
  if(c){
    x=min(W-1,round(c.left*W));y=min(H-1,round(c.top*H))
    w=max(1,min(W-x,round(c.width*W)));h=max(1,min(H-y,round(c.height*H)))
  }
  const s=params.fit==='long'?params.size/max(w,h):params.fit==='width'?params.size/w:params.fit==='height'?params.size/h:params.size/100
  const kept=s>1&&!params.enlarge
  const k=kept?1:s
  const width=max(1,round(w*k)),height=max(1,round(h*k))
  const tooBig=width>PHOTO.output.maxSide||height>PHOTO.output.maxSide||width*height>PHOTO.output.maxPixels
  return Object.freeze({width,height,scale:k,kept,tooBig,crop:Object.freeze({x,y,w,h})})
}

// A file name that is only text: no path, no control or reserved characters.
export function safeBase(name){
  const base=String(name??'').replace(/\.[^.]{0,8}$/,'')
    .replace(/[\u0000-\u001f\u007f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]/g,'').replace(/^[.\s]+|[.\s]+$/g,'').slice(0,60)
  return /^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(base)||!base?'photo':base
}
export const outName=(name,p,format)=>safeBase(name)+'-'+p.width+'x'+p.height+'.'+EXT[format]

// A stored (uncompressed) ZIP, for one download of a batch's results. A file is {name,bytes}, or {name,data,size,crc} for a Blob that stays on disk.
const CRC=(()=>{const t=new Uint32Array(256);for(let n=0;n<256;n++){let c=n;for(let k=0;k<8;k++)c=c&1?0xedb88320^c>>>1:c>>>1;t[n]=c>>>0}return t})()
export function crc32(b){let c=0xffffffff;for(let i=0;i<b.length;i++)c=CRC[(c^b[i])&255]^c>>>8;return (c^0xffffffff)>>>0}
export function zip(files,date=new Date()){
  const enc=new TextEncoder(),parts=[],central=[],used=new Set()
  const time=date.getHours()<<11|date.getMinutes()<<5|floor(date.getSeconds()/2)
  const day=max(0,date.getFullYear()-1980)<<9|(date.getMonth()+1)<<5|date.getDate()
  let offset=0
  for(const f of files){
    // Names unique within the archive: a later duplicate gets -2, -3, …
    let name=f.name,n=1
    while(used.has(name.toLowerCase()))name=f.name.replace(/(\.[^.]*)?$/,m=>'-'+(++n)+m)
    used.add(name.toLowerCase())
    const nb=enc.encode(name),data=f.data??f.bytes,length=f.size??data.length,crc=f.crc??crc32(data)
    const head=new DataView(new ArrayBuffer(30))
    head.setUint32(0,0x04034b50,true);head.setUint16(4,20,true);head.setUint16(6,0x0800,true);head.setUint16(8,0,true)
    head.setUint16(10,time,true);head.setUint16(12,day,true);head.setUint32(14,crc,true)
    head.setUint32(18,length,true);head.setUint32(22,length,true);head.setUint16(26,nb.length,true);head.setUint16(28,0,true)
    const dir=new DataView(new ArrayBuffer(46))
    dir.setUint32(0,0x02014b50,true);dir.setUint16(4,20,true);dir.setUint16(6,20,true);dir.setUint16(8,0x0800,true)
    dir.setUint16(12,time,true);dir.setUint16(14,day,true);dir.setUint32(16,crc,true)
    dir.setUint32(20,length,true);dir.setUint32(24,length,true);dir.setUint16(28,nb.length,true);dir.setUint32(42,offset,true)
    parts.push(new Uint8Array(head.buffer),nb,data);central.push(new Uint8Array(dir.buffer),nb)
    offset+=30+nb.length+length
  }
  const size=central.reduce((s,a)=>s+a.length,0)
  const end=new DataView(new ArrayBuffer(22))
  end.setUint32(0,0x06054b50,true);end.setUint16(8,files.length,true);end.setUint16(10,files.length,true)
  end.setUint32(12,size,true);end.setUint32(16,offset,true)
  return [...parts,...central,new Uint8Array(end.buffer)]
}

export async function sha256(bytes){
  const d=await crypto.subtle.digest('SHA-256',bytes)
  return [...new Uint8Array(d)].map(x=>x.toString(16).padStart(2,'0')).join('')
}

// ---- Browser half: decode and draw. Needs createImageBitmap and a canvas.

// The decoder applies EXIF orientation (Chrome's default, asked for by name),
// so the pixels are upright; the browser test checks it on real bytes.
export const decode=blob=>createImageBitmap(blob,{imageOrientation:'from-image'})
function canvasOf(w,h){
  if(typeof OffscreenCanvas==='function')return new OffscreenCanvas(w,h)
  const c=document.createElement('canvas');c.width=w;c.height=h;return c
}
// Draw the plan and encode. A canvas encode writes pixels only: EXIF (with
// GPS), XMP, ICC, comments and PNG text are not carried over. Orientation is
// already in the pixels. JPEG has no transparency, so it is laid on white.
export async function render(bitmap,p,params){
  if(p.tooBig)throw Error('The result would be larger than this device handles.')
  const c=canvasOf(p.width,p.height),x=c.getContext('2d')
  if(params.format==='jpeg'){x.fillStyle='#fff';x.fillRect(0,0,p.width,p.height)}
  x.imageSmoothingEnabled=true;x.imageSmoothingQuality='high'
  x.drawImage(bitmap,p.crop.x,p.crop.y,p.crop.w,p.crop.h,0,0,p.width,p.height)
  const type=MIME[params.format]
  const opts=params.format==='png'?{type}:{type,quality:params.quality}
  const blob=c.convertToBlob?await c.convertToBlob(opts):await new Promise(r=>c.toBlob(r,opts.type,opts.quality))
  // A browser that cannot write the format falls back to PNG: refuse that.
  if(!blob||blob.type!==type)throw Error('This browser cannot write '+params.format.toUpperCase()+'.')
  return blob
}
