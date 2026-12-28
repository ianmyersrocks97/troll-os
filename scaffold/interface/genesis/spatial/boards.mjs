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
    ['Golden laurel wreath','Lyre','Recording studio','Concert hall','Mixing console','Voice booth','Sunlit temple','Instrument room','Waveform wall','Sunrise over the mountain']],
  ['hera',null,'#d9b65c','#8f6bd8',7,1,
    [18,267,517,767,1009,1256], [84,361,396,700], [45,185,322,451,573,705],
    ['Royal diadem','Peacock garden','Scepter of law','Seal chamber','Palace gate','Scroll room','Royal throne room','Boundary courtyard','Sealed archive','Garden gate with peacocks']],
  ['loki',null,'#b48cff','#d3694a',5,2,
    [0,256,512,768,1024,1280], [2,358,362,718], [45,185,317,443,570,705],
    ['Prism dagger','Prism shards','Hall of mirrors','Film editing room','Illusion theater stage','Color grading studio','Broadcast booth',"Trickster’s hideout",'Before and after gallery','Norse forest at night']],
  ['genie',null,'#b79aff','#e0a64e',3,1,
    [22, 262, 515, 764, 1015, 1258], [80, 355, 394, 696], [48, 186, 322, 452, 578, 705],
    ['Brass lamp','Wish bracers','Misty chamber','Wish interface hall','Lamp sanctum','Palace front door','Companion lounge','Golden treasury','Silk pavilion','Front door at dusk']],
  ['zeus',null,'#f0c35a','#9b7cf0',7,1,
    [23, 266, 515, 763, 1015, 1257], [80, 355, 394, 696], [45, 186, 322, 451, 577, 705],
    ['Sovereign crown','Lightning bolt','Royal spectacles','Robe hall','Storm sky over Olympus','Four workshops','Thunderhead throne room','Hall of the gods','Lightning forge','Mountaintop']],
  ['brigid',null,'#ff9d5c','#a982ee',4,2,
    [17, 263, 514, 763, 1013, 1261], [58, 327, 362, 656], [45, 186, 322, 445, 570, 705],
    ["Brigid’s cross",'Illuminated quill','Scriptorium','Library of manuscripts','Parchment scrolls','Hearth fire','Printing press room','Sacred well','Letter writing desk','Celtic hills at dawn']],
  ['ganesh',null,'#e8b95e','#a06bdc',7,2,
    [14, 266, 515, 764, 1012, 1261], [51, 335, 361, 655], [45, 179, 316, 442, 567, 701],
    ['Illuminated ledger','Abacus','Treasury vault','Counting house','Stacks of gold coins',"Merchant’s desk",'Temple hall','Invoice scrolls','Marketplace stalls','Temple steps at sunset']],
  ['thoth',null,'#b9a4ff','#d8b065',9,2,
    [12, 264, 512, 764, 1014, 1267], [52, 332, 363, 662], [45, 184, 316, 440, 568, 705],
    ['Crescent moon crown','Glowing reed stylus','Crystalline scrolls','Hall of records','Egyptian library','Citation threads',"Scribe’s desk",'Papyrus archive','Temple of knowledge','Nile at moonrise']],
  ['odin',null,'#a78bff','#9fb0d0',7,1,
    [14, 262, 513, 764, 1015, 1265], [57, 332, 360, 667], [48, 182, 313, 442, 570, 701],
    ['Carved rune staff',"Twin ravens’ perch",'Memory vault','Archive of files','Runestone hall','Versioned backup shelves','Great hall','Well of wisdom','Raven roost','Norse mountains at dusk']],
  ['golem',null,'#d29bff','#c99a5b',3,1,
    [15, 269, 516, 764, 1009, 1261], [63, 337, 368, 660], [45, 182, 317, 445, 570, 705],
    ['Brass calipers','Wireframe blueprints','Clay workshop','Drafting room','3D printing lab','Room layout plans','Stone quarry','Map room',"Sculptor’s studio",'Clay cliffs']],
  ['pele',null,'#ff8140','#9c6be0',5,1,
    [10, 261, 512, 764, 1015, 1266], [52, 346, 374, 678], [45, 180, 317, 445, 570, 705],
    ['Obsidian crown','Lava flows','Volcano crater','Game world terrain','Lava tube cave','Island coast','Obsidian shrine','Simulation grid','Volcanic valley','Volcano at night']],
  ['merlin',null,'#b083ff','#cfa85e',3,1,
    [8, 264, 512, 762, 1015, 1271], [63, 330, 361, 660], [45, 186, 317, 442, 563, 701],
    ['Crystal-tipped staff','Brass astrolabe',"Wizard’s study",'Star chart room','Alchemy lab','Geometric curves','Observatory','Ancient library','Crystal cave','Starry night over the tower']],
  ['iris',null,'#c59bff','#7fd0e8',5,1,
    [8, 262, 513, 763, 1012, 1268], [47, 338, 361, 678], [45, 182, 317, 442, 563, 701],
    ['Courier scroll','Letter seals','Mail room','Calendar wall','Messenger hall','Rainbow sky','Meeting room','Schedule desk','Cloud path','Rainbow over the sea']],
  ['sun_wukong',null,'#f2b84b','#e0583f',9,2,
    [14, 264, 515, 762, 1011, 1266], [51, 335, 362, 668], [47, 179, 315, 440, 570, 705],
    ['Golden headband','Ruyi Jingu Bang staff','Code temple archive','Parallel worktree halls','Debugging chamber','Nimbus clouds','Architecture diagram wall','Legacy library','Monkey King palace','Flower Fruit Mountain']],
  ['anubis',null,'#e3b355','#8d6be8',3,1,
    [28, 269, 516, 763, 1009, 1244], [51, 330, 366, 662], [47, 186, 322, 445, 570, 704],
    ['Golden balance scales','Feather of proof','Hall of judgment','Testing lab','Ornate gold collar','Evaluation scrolls','Pyramid chamber','Checklist wall','Tomb corridor','Desert pyramids at dusk']],
  ['cerberus',null,'#b06bff','#c98b4a',7,1,
    [13, 264, 517, 760, 1010, 1266], [48, 327, 364, 662], [45, 180, 318, 446, 571, 706],
    ['Lock-glyph collar','Rune chains','Underworld gate','Sandbox chamber','Signing vault','Perimeter wall','Audit hall','Guard post','Iron locks','Gates of the underworld at night']],
  ['prometheus',null,'#d38bff','#8a78e8',4,1,
    [9, 262, 512, 764, 1015, 1272], [54, 335, 362, 666], [49, 188, 323, 447, 570, 705],
    ['Neural-light flame','Model node constellations','Mind-smith workshop','Model routing hall','Server racks','Prompt scrolls','Overnight dream lab','Evaluation charts','Cave of the titans','Mountain peak at night']],
  ['gaia',null,'#a9c86a','#a57ae0',3,1,
    [18, 261, 511, 764, 1012, 1258], [51, 343, 373, 683], [45, 186, 323, 449, 575, 705],
    ['Stone and root crown','Circuit board traces','Mossy stone hall','Bootable OS drive','Root cavern','System update terminals','Layered earth strata','Rollback snapshot archive','Ancient grove','Earth from above at dawn']],
  ['atlas',null,'#b58cff','#c8875a',7,1,
    [17, 262, 512, 762, 1014, 1261], [67, 330, 362, 657], [42, 188, 321, 444, 570, 703],
    ['Wireframe GPU sphere','Graphics card','Hardware bench','Telemetry dashboard','Cooling fans','Peripherals desk','Titanium pillars','Crash recovery console','Device charging station','Mountain range holding the sky']]
]
// Guides without a launch role: pictures and a link only. They hold no scopes and are not in RoleRegistry.
const visitors={hera:{display_name:'Hera',title:'Access & Permissions'},loki:{display_name:'Loki',title:'Video & Illusion'},
  genie:{display_name:'Trollie',title:'Front Door & Companion'},
  zeus:{display_name:'Zeus',title:'Swarm-Herding'},
  brigid:{display_name:'Brigid',title:'Writing'},
  ganesh:{display_name:'Ganesh',title:'Finance & Ledgers'},
  thoth:{display_name:'Thoth',title:'Knowledge'},
  odin:{display_name:'Odin',title:'Memory & Archives'},
  golem:{display_name:'Golem',title:'Making & Models'},
  pele:{display_name:'Pele',title:'Game Worlds'},
  merlin:{display_name:'Merlin',title:'Research'},
  iris:{display_name:'Iris',title:'Mail & Calendar'},
  sun_wukong:{display_name:'Sun Wukong',title:'Code'},
  anubis:{display_name:'Anubis',title:'Tests & Evaluation'},
  cerberus:{display_name:'Cerberus',title:'Security'},
  prometheus:{display_name:'Prometheus',title:'Model Training'},
  gaia:{display_name:'Gaia',title:'System & Updates'},
  atlas:{display_name:'Atlas',title:'Hardware'}}

// The printed label is off to the side of the central implement. Use a
// dedicated medallion crop so long tools retain their tips and their feet.
const implementsUV={
  poseidon:[262,27,122,157],daedalus:[57,69,527,113],hermes:[873,43,137,140],
  athena:[245,35,153,136],hephaestus:[221,42,292,137],apollo:[861,47,147,135],
  hera:[247,40,162,143],loki:[880,47,136,137],
  genie:[235,45,186,115],
  zeus:[230,45,152,115],
  brigid:[912,46,80,110],
  ganesh:[812,46,262,132],
  thoth:[826,68,216,108],
  odin:[300,46,90,135],
  golem:[222,44,242,138],
  pele:[236,46,146,116],
  merlin:[274,46,120,138],
  iris:[270,48,126,96],
  sun_wukong:[770,72,356,106],
  anubis:[250,64,190,102],
  cerberus:[236,46,190,134],
  prometheus:[260,48,180,110],
  gaia:[228,62,212,104],
  atlas:[270,46,118,108]
}

// Some objects reach into the caption band. These pairs mark the top of
// the object panel and the end of its printed label in source pixels.
const highObjects={
  poseidon:{1:[26,151],2:[47,803],3:[189,187],7:[456,197],9:[578,298],10:[578,957]},
  daedalus:{1:[40,219],2:[47,905],6:[324,858],8:[451,923]},
  hermes:{1:[48,225],2:[42,784],3:[189,196],5:[325,263],6:[325,992],7:[456,272],10:[583,839]},
  athena:{1:[35,213],2:[42,791],3:[177,199],5:[312,194],6:[312,860]},
  hephaestus:{1:[43,193],2:[43,834],4:[184,847],5:[319,245],9:[572,266],10:[572,895]},
  apollo:{1:[48,268],2:[47,751],6:[324,809],7:[448,207],8:[448,853],10:[573,945]},
  hera:{1:[40,193],2:[47,836],3:[188,210],4:[188,818],6:[325,809],7:[453,238],10:[576,936]},
  loki:{1:[47,186],2:[47,822],3:[188,222],4:[190,870],6:[320,898],7:[446,223],8:[446,889]},
  genie:{1:[48,175],2:[48,820],5:[325,194],8:[455,848]},
  zeus:{1:[45,222],2:[45,838],7:[453,288]},
  brigid:{1:[45,222],2:[45,872]},
  ganesh:{1:[45,250],2:[48,765],5:[316,268],8:[444,850]},
  thoth:{1:[45,252],2:[45,876],3:[186,254]},
  odin:{1:[49,235],2:[49,866]},
  golem:{1:[45,212],2:[45,886]},
  pele:{1:[45,212],7:[447,220],10:[572,858]},
  merlin:{1:[46,266],2:[45,852]},
  iris:{1:[46,222],2:[46,829],4:[182,838]},
  sun_wukong:{1:[47,222],2:[47,906],10:[573,906]},
  anubis:{1:[43,272],2:[46,852]},
  cerberus:{1:[45,234],2:[45,828]},
  prometheus:{1:[50,242],2:[50,926]},
  gaia:{1:[45,252],4:[190,854]},
  atlas:{1:[44,259],2:[47,825]}
}

// What stands on the 3D pedestal is the thing the god carries. These carry something their scenes board does not show first.
const CARRIED={daedalus:'Winged calipers',athena:'Owl shield',hephaestus:'Hammer and anvil',zeus:'Sceptre',odin:'Rune hammer',pele:'Obsidian shard',cerberus:'Iron padlock',gaia:'Bootable OS drive'}

export const GUIDES = Object.freeze(specs.map(([id,role,light,shadow,first,prop,cuts,bands,rows,titles])=>{
  const actor=visitors[id]??LAUNCH_ROLES.find(r=>r.id===role)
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
    frames,poses,relic:implementsUV[id],carries:CARRIED[id]??titles[prop-1]})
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
