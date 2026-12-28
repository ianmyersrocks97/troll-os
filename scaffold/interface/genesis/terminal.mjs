// REN-13. No server, provider, subprocess, files or persistent session.
import {emitKeypressEvents} from 'node:readline'
import {field,buds,lobes} from './fields.mjs'
import {sentence,flight,cellsWide} from './words.mjs'
import {themes,placeRole,moods,ramps,makeLook} from './world.mjs'
import {simpleClock} from './controls.mjs'
import shapes from './shapes.json' with {type:'json'}

const kinds=new Map(shapes.map(s=>[s.on,s.field]))
const pages=['home','menu','settings','messages','phone','clock','tiers','map','guide','word']
const paged=['settings','messages','phone','clock','tiers','map','guide','word']
const tiers=['butler','genie','pantheon']
const worlds=Object.keys(themes)
const ink={mixed:' .:-+iX%MW#@',letters:' ilrtuoxMWQ',symbols:' .:-=+*#%@'}
const colors={violet:95,city:91,neighborhood:93,space:96,greek:33}
const segmenter=new Intl.Segmenter('en',{granularity:'grapheme'})
const clusterEmoji=/^(?:\p{Extended_Pictographic}[\ufe0e\ufe0f]?\p{Emoji_Modifier}?)(?:\u200d\p{Extended_Pictographic}[\ufe0e\ufe0f]?\p{Emoji_Modifier}?)*$|^[0-9#*]\ufe0f?\u20e3$/u
const unsafe=/[\p{C}\p{Zl}\p{Zp}\p{Default_Ignorable_Code_Point}]|^\p{M}/u
const hhmm=/^(?:[01]\d|2[0-3]):[0-5]\d$/
const dial=/^[0-9*#]{1,24}$/
const title=s=>s==='genie'?'Trollie':s.charAt(0).toUpperCase()+s.slice(1)
const fail=()=>{throw Error('Invalid terminal option. Run with --help.')}
const check=(list,value)=>list.includes(value)?value:fail()
const segments=text=>Array.from(segmenter.segment(text),part=>part.segment)
const width=g=>/[\ufe0f\u20e3\p{Emoji_Presentation}]/u.test(g)?2:cellsWide(g)
const measure=chars=>chars.reduce((n,g)=>n+width(g),0)

// Keep complete emoji sequences. Remove C0/C1, DEL, bidi/format controls,
// Unicode line breaks, lone surrogates and unattached combining marks before echo.
export function safeText(value){
  if(typeof value!=='string'||value.length>480)fail()
  return segments(value).map(g=>unsafe.test(g)&&!clusterEmoji.test(g)?'?':g).join('')
}

export function initial(){
  return {page:'home',tier:'butler',mood:'violet',ramp:'mixed',world:'greek',
    note:'',word:'',digits:'',message:'',motion:true,sheet:0}
}

// Closed command language. All changes are in memory. Free text becomes a word
// flight only when the user submits it, never from a file or message history.
export function submit(state,raw){
  const text=safeText(raw)
  const key=text.trim().toLowerCase()
  const next={...state,message:'',sheet:0}
  const show=page=>({...next,page})
  if(key==='quit'||key==='exit')return null
  if(key==='?'||key==='help')return show('guide')
  if(!key||key==='close')return show('home')
  if(pages.includes(key))return show(key)
  if(paged.includes(state.page)&&(key==='next'||key==='prev'))
    return {...next,sheet:(state.sheet??0)+(key==='next'?1:-1)}
  if(state.page==='menu'){
    const match=lobes.find(([place],i)=>place.startsWith(key)||key===String(i+1))
    return match?show(match[0]):{...next,message:'Try a place name or 1 to 4.'}
  }
  if(state.page==='phone'){
    if(dial.test(key))return {...next,digits:(state.digits+key).slice(0,24)}
    if(key==='back')return {...next,digits:state.digits.slice(0,-1)}
    if(key==='clear')return {...next,digits:''}
  }
  if(key==='clear'&&state.page==='messages')return {...next,note:''}
  if(/^note /i.test(text))return {...show('messages'),note:text.slice(5)}
  if(/^word /i.test(text))return {...show('word'),word:text.slice(5)}
  if(key.startsWith('phone ')&&dial.test(key.slice(6)))return {...show('phone'),digits:key.slice(6)}
  for(const [cmd,choices,attribute,page] of [
    ['tier',tiers,'tier','tiers'],['map',worlds,'world','map'],['mood',moods,'mood','settings'],
    ['ramp',ramps,'ramp','settings'],['motion',['on','off'],'motion','settings']
  ]){
    if(!key.startsWith(cmd+' '))continue
    const choice=key.slice(cmd.length+1)
    return choices.includes(choice)?{...show(page),[attribute]:cmd==='motion'?choice==='on':choice}:
      {...show(page),message:'Try '+cmd+' '+choices[0]+'.'}
  }
  return {...show('word'),word:text}
}

export function size(cols,rows){
  if(!Number.isSafeInteger(cols)||!Number.isSafeInteger(rows)||cols<1||rows<1)fail()
  cols=Math.min(cols,360)
  return {cols,rows:Math.min(rows,Math.floor(36000/cols))}
}

function grid(cols,rows){
  const lines=Array.from({length:rows},()=>Array(cols).fill(' '))
  // A double-width grapheme owns both cells. Overwriting either clears the pair.
  function put(x,y,g){
    const row=lines[y],w=width(g)
    if(!row||x<0||x+w>cols)return
    if(row[x]==='')row[x-1]=' '
    if(row[x+w]==='')row[x+w]=' '
    row[x]=g
    if(w===2)row[x+1]=''
  }
  function label(y,text,x=null){
    const chars=segments(safeText(text))
    let i=x??Math.max(0,Math.floor((cols-measure(chars))/2))
    for(const g of chars){
      if(i+width(g)>cols)break
      put(i,y,g)
      i+=width(g)
    }
  }
  return {lines,put,label}
}

const instructions=[
  'menu   settings   messages   phone   clock',
  'tier butler / genie / pantheon',
  'map greek / roman / egyptian / chinese / hindu',
  'mood violet / city / space / neighborhood / greek',
  'ramp letters / symbols / mixed   motion off / on',
  'note your text   messages   clear',
  'phone 123   back   clear   (no calls)',
  'word your text   (or just type a sentence)',
  'F2 menu   arrows choose   Esc home   quit',
  'next / prev or Page Down / Up on small screens',
  'Only this session.',
  'No sending, files or AI.'
]

function details(state,time,sample){
  switch(state.page){
    case 'guide':return instructions
    case 'settings':return [
      'Mood > '+state.mood,'mood '+moods.join(' / '),
      'Ramp > '+state.ramp,'ramp '+ramps.join(' / '),
      'Motion > '+(state.motion?'on':'off'),'motion on / off',
      'Type tiers or map for more views.'
    ]
    case 'tiers':return [...tiers.map((name,i)=>
      (state.tier===name?'> ':'  ')+title(name)+'  '+['One guide','Guided tools','Named roles'][i]),
      'Try tier genie or tier pantheon.','Views only. No model or worker is connected.']
    case 'map':{
      const look=makeLook(state.world)
      return [title(state.world)+' / world map',...Object.entries(placeRole).map(([key,role])=>
        title(key)+' > '+look.places[key]+' / '+look.names[role]),
        'Try map '+worlds[(worlds.indexOf(state.world)+1)%worlds.length]+'. Names only.']
    }
    case 'messages':return ['Local draft / never sent',state.note||'(empty)','Use note followed by text. Type clear to erase.']
    case 'clock':return [(sample?'Sample':'Local')+' time  '+time]
    case 'phone':return [state.digits||'Enter digits','1   2   3','4   5   6','7   8   9','*   0   #','back / clear / no calls']
    default:return []
  }
}

function wrap(text,cols,prose=false){
  const lines=[]
  let line='',n=0
  for(const g of segments(safeText(text))){
    const w=width(g)
    if(n+w>cols&&line){
      const split=prose?line.lastIndexOf(' '):-1
      if(split>0){
        lines.push(line.slice(0,split).trimEnd())
        line=line.slice(split+1)
        n=measure(segments(line))
      }else{lines.push(line);line='';n=0}
    }
    if(!line&&prose&&g===' ')continue
    line+=g;n+=w
  }
  return [...lines,line]
}

export function frame({state=initial(),cols=80,rows=24,seed=1,phase=1,time='00:00',
                       sample=true,plain=false,input=''}={}){
  const dim=size(cols,rows)
  cols=dim.cols;rows=dim.rows
  if(typeof time!=='string'||!hhmm.test(time)||!Number.isFinite(phase)||phase<0||phase>1||
     !Number.isInteger(seed)||seed<0||seed>0xffffffff)fail()
  const page=check(pages,state.page),tier=check(tiers,state.tier)
  const mood=check(moods,state.mood),ramp=ink[check(ramps,state.ramp)]
  check(worlds,state.world)
  if(state.digits!==''&&!(typeof state.digits==='string'&&dial.test(state.digits)))fail()
  const g=grid(cols,rows)
  const heading='TROLL OS   /   '+title(tier)+'   /   '+page.toUpperCase()+'   /   OFFLINE'
  const top=rows>=9?2:1,h=Math.max(0,rows-top-(rows>=9?3:1))
  let pagination=''
  function body(lines,clear=false){
    if(!h)return
    const total=Math.max(1,Math.ceil(lines.length/h)),sheet=state.sheet??0
    if(!Number.isSafeInteger(sheet))fail()
    const current=((sheet%total)+total)%total
    if(total>1)pagination=(current+1)+'/'+total+' prev next ? quit'
    const visible=lines.slice(current*h,(current+1)*h)
    const first=top+Math.floor((h-visible.length)/2)
    visible.forEach((s,i)=>{
      if(clear)g.lines[first+i].fill(' ')
      g.label(first+i,s)
    })
  }
  const phaseTime=state.motion?phase:1
  const start=page==='menu'?'menu':page==='word'?'materialize':page==='clock'?'watch':
    tier==='pantheon'?'explain':tier==='genie'?'listen':'rest'
  const mode=kinds.get(start)
  const safeFilter=page==='menu'?safeText(input).toLowerCase():''
  const paint=page==='home'||page==='word'||page==='menu'&&cols>=36&&h>=7||page==='clock'&&h>=9&&cols>=44
  const t=phaseTime===1?0:phaseTime*Math.PI*2,unit=Math.min(cols/2.5,h*.84)
  if(paint&&unit>0)for(let y=0;y<h;y++)for(let x=0;x<cols;x++){
    const u=(x+.5)/cols,v=(y+.5)/h
    const n=((Math.imul(x+31,2654435761)^Math.imul(y+5,2246822519)^Math.imul(seed,3266489917))>>>0)/4294967296
    const q=mode==='buds'?buds(u,v,t,cols/h/2,safeFilter,1):
      field(mode,(x+.5-cols/2)/unit,2*(y+.5-h/2)/unit,t,n,.4,1,.54)
    const tone=Math.min(ramp.length-1,Math.max(0,Math.floor(q*ramp.length+n*.42)))
    g.lines[top+y][x]=ramp[tone]
  }
  if(page==='menu'){
    lobes.forEach(([id,cx,cy],i)=>{
      const line=String(i+1)+' '+title(id)
      if(!paint){if(i<h)g.label(top+i,line)}
      else g.label(top+Math.floor(cy*h),' '+line+' ',Math.round(cx*cols-line.length/2-1))
    })
  }else if(page==='word'&&cols>=2&&h){
    const text=safeText(state.word)||'Type a sentence'
    if(phaseTime===0||phaseTime===1){
      body(wrap(text,Math.min(cols,54)),true)
    }else for(const m of flight(sentence(text,cols,h),phaseTime)){
      const y=Math.round(m.y)
      if(y>=0&&y<h)g.put(Math.round(m.x),top+y,m.g)
    }
  }else if(page==='clock'&&h>=9&&cols>=44){
    const art=simpleClock({toTimeString:()=>time}).split('\n')
    art.forEach((line,i)=>g.label(top+Math.floor(h/2)-2+i,' '+line+' '))
    g.label(top+h-1,(sample?' Sample time  ':' Local time  ')+time+' ')
  }else if(page!=='home'){
    body(details(state,time,sample).flatMap((s,i)=>wrap(s,cols,!(page==='messages'&&i===1))))
  }
  g.label(0,heading.length<=cols?heading:title(page)+' / '+title(tier))
  if(rows>=9){
    g.label(1,'-'.repeat(cols))
    g.label(rows-3,'-'.repeat(cols))
    g.label(rows-2,state.message||pagination||(cols>=50?'F2 menu   /   ? guide   /   Esc home   /   quit':'menu ? guide home quit'))
  }
  if(rows>1){
    const chars=segments(safeText(input))
    let n=measure(chars)
    while(chars.length&&n>cols-2)n-=width(chars.shift())
    g.label(rows-1,'> ',0)
    if(cols>2)g.label(rows-1,chars.join(''),2)
  }
  return g.lines.map((line,y)=>{
    const text=line.join('')
    if(plain)return text
    const color=y===0?93:y===rows-1?97:y===rows-2?96:paint?colors[mood]:37
    return '\x1b['+color+'m'+text+'\x1b[0m'
  }).join('\n')
}

const help=[
  'Troll OS / local terminal',
  'node terminal.mjs                    Interactive on a TTY',
  'node terminal.mjs --snapshot menu    One ANSI frame',
  'node terminal.mjs --plain --snapshot map --world roman --size 62x20',
  'node terminal.mjs --plain --text "Hello" --phase 0.5',
  'Pages    '+pages.join(' '),
  'Options  --size COLSxROWS --sheet N --time HH:MM --seed UINT32 --phase 0..1',
  '         --tier NAME --world NAME --mood NAME --ramp NAME --text LINE --digits NUMBER',
  'Snapshots use a sample clock. No input is sent or saved.',
  '',...instructions
].join('\n')

export function snapshot(args=[]){
  if(args.length===1&&args[0]==='--help')return help
  const config={state:initial(),plain:args.length===0}
  const state=config.state
  let text,explicit=false
  for(let i=0;i<args.length;i++){
    const flag=args[i]
    if(flag==='--plain'){config.plain=true;continue}
    if(flag==='--snapshot'){
      if(args[i+1]!==undefined&&!args[i+1].startsWith('--')){
        state.page=check(pages,args[++i]);explicit=true
      }
      continue
    }
    const value=args[++i]
    if(typeof value!=='string'||value.length>480)fail()
    switch(flag){
      case '--size':{
        const match=/^([1-9]\d{0,4})x([1-9]\d{0,4})$/.exec(value)
        if(!match)fail()
        Object.assign(config,size(+match[1],+match[2]));break
      }
      case '--tier':state.tier=check(tiers,value);break
      case '--world':state.world=check(worlds,value);break
      case '--mood':state.mood=check(moods,value);break
      case '--ramp':state.ramp=check(ramps,value);break
      case '--seed':if(!/^\d{1,10}$/.test(value))fail();config.seed=+value;break
      case '--sheet':if(!/^[1-9]\d{0,2}$/.test(value))fail();state.sheet=+value-1;break
      case '--phase':if(!/^(?:0(?:\.\d+)?|1(?:\.0+)?)$/.test(value))fail();config.phase=+value;break
      case '--text':text=safeText(value);break
      case '--time':config.time=value;break
      case '--digits':if(!dial.test(value))fail();state.digits=value;break
      default:fail()
    }
  }
  if(text!==undefined){
    if(!explicit)state.page='word'
    if(!['messages','word'].includes(state.page))fail()
    if(state.page==='messages')state.note=text
    else state.word=text
  }
  if(state.digits){
    if(!explicit&&text===undefined)state.page='phone'
    if(state.page!=='phone')fail()
  }
  return frame(config)
}

const begin='\x1b[?1049h\x1b[?25l'
const end='\x1b[0m\x1b[?25h\x1b[?1049l'
const arrows={up:'settings',left:'messages',right:'phone',down:'clock'}

// Raw input prevents the terminal from echoing control bytes. The only
// control sequences written are these fixed screen operations and frame SGR.
export function interactive(input=process.stdin,output=process.stdout,signals=process){
  if(!input.isTTY||!output.isTTY||typeof input.setRawMode!=='function')fail()
  let state=initial(),pending='',started=null,timer,closed=false,waiting=false
  const wasRaw=!!input.isRaw
  const interrupts=['SIGINT','SIGTERM','SIGHUP','exit']
  function stop(){
    if(closed)return
    closed=true
    clearTimeout(timer)
    input.off('keypress',key).off('end',stop).off('error',stop)
    output.off('resize',request).off('error',stop).off('drain',resume)
    for(const name of interrupts)signals.off(name,stop)
    input.pause()
    if(!input.destroyed)input.setRawMode(wasRaw)
    if(!output.destroyed)output.write(end)
  }
  function request(){
    clearTimeout(timer)
    if(!closed&&!waiting)timer=setTimeout(draw,20)
  }
  function resume(){
    waiting=false
    request()
  }
  function draw(){
    if(closed)return
    clearTimeout(timer)
    // Coalesce changes if a narrow SSH connection cannot keep up.
    if(output.writableNeedDrain){
      waiting=true
      output.once('drain',resume)
      return
    }
    const elapsed=started===null?1:Math.min(1,(performance.now()-started)/2400)
    const now=new Date()
    const text=frame({
      state,phase:elapsed,input:pending,sample:false,time:now.toTimeString().slice(0,5),
      cols:Math.max(1,(output.columns||80)-1),rows:output.rows||24,plain:process.env.NO_COLOR!==undefined
    })
    output.write('\x1b[H'+text.replaceAll('\n','\r\n')+'\x1b[J')
    if(elapsed<1)timer=setTimeout(draw,125)
    else if(state.page==='clock')timer=setTimeout(draw,60000-now.getTime()%60000)
  }
  function key(raw,k={}){
    if(closed)return
    if(k.ctrl&&(k.name==='c'||k.name==='d'))return stop()
    let value
    if(k.name==='escape')value='home'
    else if(k.name==='f2')value='menu'
    else if(paged.includes(state.page)&&k.name==='pagedown')value='next'
    else if(paged.includes(state.page)&&k.name==='pageup')value='prev'
    else if(state.page==='menu'&&Object.hasOwn(arrows,k.name))value=arrows[k.name]
    else if(k.name==='return'||k.name==='enter')value=pending
    else if(k.name==='backspace'){
      if(!pending&&state.page==='phone')value='back'
      else pending=segments(pending).slice(0,-1).join('')
    }else if(raw&&!k.ctrl&&!k.meta&&!/[\p{Cc}\p{Cs}]/u.test(raw)&&raw.length+pending.length<=480){
      pending+=raw
    }else return
    if(value!==undefined){
      pending=''
      state=submit(state,value)
      if(!state)return stop()
      started=state.page==='word'&&state.motion&&!/^(?:next|prev)$/i.test(value.trim())?performance.now():null
    }
    request()
  }
  try{
    input.setRawMode(true)
    emitKeypressEvents(input)
    input.on('keypress',key).once('end',stop).once('error',stop)
    output.on('resize',request).once('error',stop)
    for(const name of interrupts)signals.once(name,stop)
    input.resume()
    output.write(begin)
    draw()
    return stop
  }catch(error){stop();throw error}
}

if(import.meta.main){
  const args=process.argv.slice(2)
  try{
    if(!args.length&&process.stdin.isTTY&&process.stdout.isTTY&&process.env.TERM!=='dumb')interactive()
    else process.stdout.write(snapshot(args)+'\n')
  }catch{
    process.stderr.write('Unable to open the terminal view. Try --help or --plain.\n')
    process.exitCode=2
  }
}
