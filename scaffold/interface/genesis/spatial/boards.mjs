// Character bindings are explicit. The display name and profession live in RoleRegistry.
// UV bounds are measured on Ian's 1280 x 720 contact sheets, in document pixels.
// These are cosmetic presets. An illustrated tool never grants its real capability.
import {LAUNCH_ROLES} from '../role-registry.mjs'

export {EMOTION_POSES as EMOTIONS} from './beat.mjs'
export const STYLES = Object.freeze(['3D', '2.5D', '2D', 'Extreme ASCII'])
export const PALETTES = Object.freeze(['Engraved','ASCII','Braille','Mosaic'])
const specs = [
  ['poseidon','image','#81d3e4','#b480ed',4, 1,
    [21,268,514,760,1006,1257], [57,331,364,663], [46,186,323,454,575,707],
    ['Trident','Sea crown','Conch shell','Underwater palace hall','Coral reef','Stormy sea cliffs','Sunken temple','Harbor at dusk','Shipwreck on the seabed','Tidal pools under moonlight']],
  ['daedalus','model3d','#f4a862','#c296fb',3,1,
    [19,267,513,762,1005,1258], [57,330,364,663], [46,186,322,449,574,707],
    ['Feathered wings','Compass and set square',"Inventor’s workshop",'The labyrinth from above','Maze corridors','Wax and feathers','Blueprints and models','Tower workshop on Crete','Mechanical devices','Cretan coast at sunrise']],
  ['hermes','device','#e9ac69','#af9ffa',7,2,
    [22,268,513,760,1006,1258], [57,356,383,670], [46,186,323,454,577,706],
    ['Winged sandals','Caduceus','Winged cap',"Messenger’s road",'Crossroads signpost','Courier satchel and letters','Mountain pass at dawn','Agora market square','Starry night road','Hilltop shrine']],
  ['athena','plan','#acb8ff','#c782e7',10,1,
    [14,253,512,761,1013,1264], [53,334,363,673], [40,175,310,442,570,704],
    ['Corinthian helm','Owl perch','Workflow loom','Strategy room','Marble temple','Linked nodes wall','Weaving room','Olive grove','Armory','Athens at dawn']],
  ['hephaestus','craft','#ff8551','#bd87e5',3,1,
    [16,263,513,761,1015,1260], [53,336,364,674], [41,182,317,446,570,705],
    ['Forge hammer','Volcanic anvil','Blacksmith forge','Cybernetic hand','Software workshop','Sparks and embers','Tool wall','Foundry','Packaged tools bench','Volcano forge at dusk']],
  ['apollo','sound','#efc16e','#ed98c8',10,2,
    [21,268,513,760,1006,1257], [61,327,365,658], [47,186,322,446,571,706],
    ['Golden laurel wreath','Lyre','Recording studio','Concert hall','Mixing console','Voice booth','Sunlit temple','Instrument room','Waveform wall','Sunrise over the mountain']]
]

// The printed label is off to the side of the central implement. Use a
// dedicated medallion crop so long tools retain their tips and their feet.
const implementsUV={
  poseidon:[262,27,122,157],daedalus:[57,69,527,113],hermes:[873,43,137,140],
  athena:[245,35,153,136],hephaestus:[221,42,292,137],apollo:[861,47,147,135]
}

// Some objects reach into the caption band. These pairs mark the top of
// the object panel and the end of its printed label in source pixels.
const highObjects={
  poseidon:{1:[26,151],2:[47,803],3:[189,187],7:[456,197],9:[578,298],10:[578,957]},
  daedalus:{1:[40,219],2:[47,905],6:[324,858],8:[451,923]},
  hermes:{1:[48,225],2:[42,784],3:[189,196],5:[325,263],6:[325,992],7:[456,272],10:[583,839]},
  athena:{1:[35,213],2:[42,791],3:[177,199],5:[312,194],6:[312,860]},
  hephaestus:{1:[43,193],2:[43,834],4:[184,847],5:[319,245],9:[572,266],10:[572,895]},
  apollo:{1:[48,268],2:[47,751],6:[324,809],7:[448,207],8:[448,853],10:[573,945]}
}

export const GUIDES = Object.freeze(specs.map(([id,role,light,shadow,first,prop,cuts,bands,rows,titles])=>{
  const actor=LAUNCH_ROLES.find(r=>r.id===role)
  const frames=titles.map((title,i)=>{
    const col=i%2,j=Math.floor(i/2)
    // The upper part of every panorama contains its printed caption.
    const x=col?644:24, y=rows[j]+28, w=col?612:611, h=rows[j+1]-y-4
    const print=[x,2+j*124,w,highObjects[id][i+1]?116:h]
    return Object.freeze({title,id:id+'_'+String(i+1).padStart(2,'0'),index:i+1,uv:[x,y,w,h],print})
  })
  const poses=Array.from({length:10},(_,i)=>{
    const c=i%5, start=i<5?0:2
    return [cuts[c]+4,bands[start],cuts[c+1]-cuts[c]-8,bands[start+1]-bands[start]]
  })
  return Object.freeze({id,role,name:actor.display_name,title:actor.title,light,shadow,first,prop,
    frames,poses,relic:implementsUV[id]})
}))

export const LOCAL_PACK = GUIDES.flatMap(g=>g.frames.map(frame=>({
  god_id:g.id,room_id:frame.id,props:[g.frames[g.prop-1].id]
})))

export function poseRect(guide,emotion){
  if(!Number.isInteger(emotion)||emotion<0||emotion>10)throw Error('Invalid pose')
  // Neutral is a distinct skeletal pose. The ten drawings start at Joy.
  return guide.poses[(emotion||8)-1]
}

export function drawPose(c,img,guide,emotion,x,y,w,h){
  const [sx,sy,sw,sh]=poseRect(guide,emotion)
  const crest=guide.id==='poseidon'&&emotion===7
  if(!crest){c.drawImage(img,sx,sy,sw,sh,x,y,w,h);return}
  // Pose 07 raises the trident above the divider on the original board.
  // Include its three points without importing the previous row's caption.
  const pitch=h/(sh+27)
  c.drawImage(img,sx,sy,sw,sh,x,y+27*pitch,w,sh*pitch)
  c.drawImage(img,465,337,45,23,x+(465-sx)*w/sw,y,45*w/sw,23*pitch)
  c.drawImage(img,465,363,45,1,x+(465-sx)*w/sw,y+23*pitch,45*w/sw,4*pitch)
}

export function loadBoard(guide,kind){
  const id='relief-'+guide.id+'-'+kind
  const bytes=document.getElementById(id)?.content.textContent
  if(!bytes||bytes.length>1000000)throw Error('Sheet unavailable')
  const img=new Image()
  img.src='data:image/jpeg;base64,'+bytes
  return img.decode().then(()=>{
    if(img.naturalWidth!==1280||img.naturalHeight!==720)throw Error('Unrecognized sheet')
    return img
  })
}

// One contact sheet shared by the gallery, the preview and the rotating
// 3D drum. Fit tall subjects inside the frame without changing their aspect.
export function printSheet(guide,image){
  const sheet=document.createElement('canvas')
  sheet.width=1280;sheet.height=620
  const c=sheet.getContext('2d',{alpha:false})
  c.fillStyle='#080510';c.fillRect(0,0,sheet.width,sheet.height)
  for(const {uv,print,index} of guide.frames){
    const bounds=highObjects[guide.id][index]
    if(!bounds){c.drawImage(image,...uv,...print);continue}
    const [top,labelEnd]=bounds
    const [x,y,w,h]=uv,[px,py,pw,ph]=print
    const bottom=y+h,scale=ph/(bottom-top)
    const inset=(pw-w*scale)/2
    c.save()
    c.translate(px+inset,py)
    c.scale(scale,scale)
    c.translate(-x,-top)
    // Omit the caption only in its own corner. The trident's three
    // points project above the first row into the sheet heading.
    const crest=guide.id==='poseidon'&&index===1
    const start=crest?46:top
    c.save()
    c.beginPath()
    c.rect(x,y,w,h)
    c.rect(labelEnd,start,x+w-labelEnd,y-start)
    if(crest)c.rect(282,top,86,start-top)
    c.clip()
    c.drawImage(image,0,0)
    c.restore()
    // The small scale on the brass corner marks this print's slot.
    const mid=(start+y)/2, pitch=Math.min(13,(labelEnd-x-14)/10)
    c.strokeStyle='#684535';c.lineWidth=1.5
    c.beginPath();c.moveTo(x,y-1);c.lineTo(labelEnd-1,y-1);c.lineTo(labelEnd-1,start);c.stroke()
    for(let i=1;i<=10;i++){
      const len=i===index?10:3
      c.fillStyle=i===index?'#ffcf8b':'#89573e'
      c.fillRect(x+8+(i-.5)*pitch,mid-len/2,3,len)
    }
    c.restore()
    if(inset>19){
      c.fillStyle='#674736'
      for(const dx of [inset/2,pw-inset/2]){
        c.fillRect(px+dx,py+18,1,ph-36)
        c.fillRect(px+dx-2,py+ph/2-2,5,5)
      }
    }
  }
  return sheet
}

export async function loadPair(guide){
  const [portrait,panorama]=await Promise.all(['emotions','scenes'].map(k=>loadBoard(guide,k)))
  return {portrait,panorama,prints:printSheet(guide,panorama)}
}
