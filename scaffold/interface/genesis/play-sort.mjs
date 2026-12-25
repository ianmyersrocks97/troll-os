// Picture sorting: the first real job done by playing. One picture at a time, tap a pile, and at the end one ZIP with a folder for each pile.
// The files that were chosen are only ever read: nothing is moved, changed or sent anywhere. No clock, no wrong answer, and every step can be undone.
// The sorting waits in memory while other places are open. ponytail: a reload starts over; keep the choices on the device if that hurts.
import {el,p,h,button,row,download,fileActionsAllowed} from './controls.mjs'
import {sniff,inspect,safeBase,crc32,zip,EXT} from './photo-ops.mjs'
import {keeps,runKeeper,plainly,person} from './play-progress.mjs'

export const LIMIT={files:2000,bytes:3.5e9,piles:9}     // a plain ZIP ends at 4 GB; nine piles for the keys 1 to 9
export const UNSURE='Not sure'

// The whole game: pictures in the order they came, and for each one sorted so far the pile it went to (-1: not sure).
export function newSort(){
  const pictures=[],piles=[],put=[]
  const clean=name=>{
    const said=String(name).trim()
    return said?safeBase(said+'.x'):''      // safeBase drops an ending, so "Mr. Smith" is given one to lose
  }
  return {
    pictures,piles,put,
    get at(){return put.length},
    get done(){return pictures.length>0&&put.length===pictures.length},
    get sorted(){return put.filter(i=>i>=0).length},
    count:pile=>put.filter(i=>i===pile).length,
    // Why this name cannot be used, or '' when the pile is there now.
    addPile(name){
      name=clean(name)
      if(!name)return 'Give the pile a name.'
      if(piles.length>=LIMIT.piles)return 'Nine piles is the most.'
      if([UNSURE,...piles].some(n=>n.toLowerCase()===name.toLowerCase()))return 'There is a pile called '+name+' already.'
      piles.push(name)
      return ''
    },
    // Only an empty pile goes away. The ones after it move up.
    dropPile(pile){
      if(!piles[pile]||put.includes(pile))return false
      piles.splice(pile,1)
      put.forEach((i,k)=>{if(i>pile)put[k]=i-1})
      return true
    },
    place(pile){
      if(put.length>=pictures.length||pile!==-1&&!piles[pile])return false
      put.push(pile)
      return true
    },
    undo:()=>put.length>0&&(put.pop(),true),
    rest(){while(put.length<pictures.length)put.push(-1)},
    folders:()=>put.map((pile,k)=>({picture:pictures[k],name:(pile<0?UNSURE:piles[pile])+'/'+safeBase(pictures[k].file.name)+'.'+EXT[pictures[k].type]})),
  }
}

export function createSort({coordinator,signal=()=>{}}={}){
  const keeper=runKeeper(coordinator,()=>tell())
  let game=newSort(),attempt=null,note='',owner,sure=false,asked=0,busy=false,shown=null,url='',drawn=0
  const status=el('p',{role:'status',className:'quiet',id:'saidsort'})
  const waiting=el('p',{role:'status',className:'quiet'}),retry=button('Try again',()=>look())
  const wait=el('div',{},waiting,retry),table=el('div')
  const where=p(''),frame=el('div',{id:'sortPicture'}),piles=el('div',{className:'row',id:'sortPiles'})
  const unsure=button('',()=>put(-1)),undo=button('Undo',()=>back())
  const rest=button('Put the rest in '+UNSURE,()=>{attempt??=keeper.start(owner);game.rest();say('The rest is in '+UNSURE+'. Undo takes them back one by one.')})
  const get=button('Download the piles',()=>save(),'primary'),again=button('Save again',()=>keep())
  const fresh=button('Start over',()=>{clear();say('Cleared here. Your own files were not touched.')})
  const name=el('input',{maxLength:40,placeholder:'New pile, like Family','aria-label':'Name of a new pile'})
  const add=()=>{
    const wrong=game.addPile(name.value)
    if(!wrong)name.value=''
    say(wrong||'Pile added.')
    name.focus()
  }
  name.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();add()}}
  const named=el('div',{className:'row',id:'sortNames'})
  const picker=(label,folder)=>{
    const pick=el('input',{type:'file',multiple:true,hidden:true,'aria-label':label})
    if(folder)pick.webkitdirectory=true
    else pick.accept='image/jpeg,image/png,image/webp'
    pick.onchange=()=>{const files=[...pick.files];pick.value='';take(files)}
    return [button(label,()=>pick.click()),pick]
  }
  const choose=fileActionsAllowed()?row(...picker('Choose pictures'),...picker('Choose a folder',true)):p('Files cannot be opened in this offline Android build.','quiet')

  function tell(){
    const text=[note,attempt?.said].filter(Boolean).join(' ')
    if(status.textContent!==text)status.textContent=text
    again.hidden=!attempt?.retry
  }
  function say(text){note=text;paint()}
  function clear(){game=newSort();attempt=null;note='';drawn++;shown=null;free()}
  function free(){if(url)URL.revokeObjectURL(url);url='';frame.replaceChildren()}

  async function take(files){
    if(busy||!sure)return
    busy=true
    say('Looking at '+files.length+(files.length===1?' file.':' files.'))
    const mine=game,left=[]
    let bytes=mine.pictures.reduce((s,x)=>s+x.file.size,0),full=0
    for(const file of files){
      if(mine!==game)break
      if(mine.pictures.length>=LIMIT.files||bytes+file.size>LIMIT.bytes){full++;continue}
      let kind={}
      try{kind=sniff(new Uint8Array(await file.slice(0,512).arrayBuffer()))}catch{}
      if(!kind.type){left.push(file.name);continue}
      bytes+=file.size
      mine.pictures.push({file,type:kind.type,mime:kind.mime})
    }
    busy=false
    if(mine!==game)return
    const got=files.length-left.length-full
    say([got+(got===1?' picture added.':' pictures added.'),
      left.length?left.length+(left.length===1?' file is':' files are')+' not a JPEG, PNG or WebP picture and stayed out: '+left.slice(0,5).join(', ')+(left.length>5?' and more.':'.'):'',
      full?full+' more did not fit. Sort these first: up to '+LIMIT.files+' pictures or 3.5 GB at a time.':''].filter(Boolean).join(' '))
  }
  // One picture is read at a time. A picture that cannot be shown keeps its place and can still be sorted by its name.
  async function draw(){
    const now=game.pictures[game.at]??null
    if(now===shown)return
    shown=now
    const mine=++drawn
    free()
    if(!now)return
    const name=el('figcaption',{className:'quiet'},now.file.name)
    let said='',image
    try{
      const info=inspect(new Uint8Array(await now.file.arrayBuffer()))
      if(!info.ok)said=info.reason
    }catch{said='This file can no longer be read. It may have been moved.'}
    if(mine!==drawn)return
    if(!said){
      url=URL.createObjectURL(new Blob([now.file],{type:now.mime}))
      image=el('img',{alt:'Picture '+(game.at+1)+': '+now.file.name,src:url,draggable:false})
      image.onerror=()=>image.replaceWith(p('This picture could not be shown. You can still sort it.','quiet'))
    }
    frame.replaceChildren(el('figure',{},image??p(said+' You can still sort it.','quiet'),name))
  }
  function paint(){
    const some=game.pictures.length>0,all=game.done,ready=some&&!all&&game.piles.length>0
    table.hidden=!sure
    wait.hidden=sure
    where.textContent=!some?'Choose the pictures, name your piles, then tap a pile for each picture.':
      all?'All '+game.pictures.length+' are sorted.':'Picture '+(game.at+1)+' of '+game.pictures.length+(ready?'':'. Name a pile to begin.')
    // The buttons stay the same ones while the piles do, so the focus stays where it is.
    if(piles.dataset.names!==JSON.stringify(game.piles)){
      piles.dataset.names=JSON.stringify(game.piles)
      piles.replaceChildren(...game.piles.map((_,i)=>button('',()=>put(i))),unsure)
      named.replaceChildren(...game.piles.map((n,i)=>button('Remove '+n,()=>{
        say(game.dropPile(i)?n+' is gone.':n+' has pictures in it, so it stays.')
        name.focus()
      })))
    }
    game.piles.forEach((n,i)=>{piles.children[i].textContent=(i+1)+' '+n+' ('+game.count(i)+')'})
    unsure.textContent='0 '+UNSURE+' ('+game.count(-1)+')'
    for(const b of piles.children)b.disabled=!ready
    piles.hidden=!game.piles.length
    undo.disabled=!game.at||busy
    rest.hidden=!some||all||!game.at
    get.hidden=!all
    get.disabled=busy
    fresh.hidden=!some
    fresh.disabled=busy
    tell()
    draw()
  }
  function put(pile){
    if(!sure||busy||!game.place(pile))return
    attempt??=keeper.start(owner)
    const what=pile<0?UNSURE:game.piles[pile]
    say(game.done?'Sorted into '+what+'. That was the last one. Download the piles when you like.':'Sorted into '+what+'.')
    if(game.done){signal('game','All pictures are sorted.');get.focus({preventScroll:true})}
  }
  function back(){
    if(!sure||busy||!game.undo())return
    say('Taken back.')
    if(undo.disabled)piles.firstElementChild?.focus({preventScroll:true})
  }
  async function save(){
    if(busy||!game.done)return
    busy=true
    say('Packing.')
    const mine=game,files=[]
    try{
      // Read one at a time for its checksum; the ZIP then points at the files themselves, so it never sits in memory whole.
      for(const {picture,name} of mine.folders()){
        const crc=crc32(new Uint8Array(await picture.file.arrayBuffer()))
        if(mine!==game)return
        files.push({name,data:picture.file,size:picture.file.size,crc})
      }
      download('Sorted pictures.zip',new Blob(zip(files),{type:'application/zip'}),'application/zip')
      note='Your download has '+files.length+(files.length===1?' picture':' pictures')+' in folders. These are exact copies; your own files stay where they are.'
      keep()
    }catch{if(mine===game)note='Not packed: '+(mine.folders()[files.length]?.picture.file.name??'a file')+' could not be read. Your sorting is still here.'}
    finally{busy=false;paint()}
  }
  // The job counts once, when it is taken home. The level only says how much practice there was: it locks nothing here.
  async function keep(){
    const mine=attempt,tried=game.sorted
    if(!mine||mine.sent||!tried)return
    let level=1
    try{if(owner)level=(await coordinator.playProgress()).games.find(g=>g.id==='picture-sort')?.level??1}catch{}
    if(mine===attempt)await keeper.finish(mine,{game:'picture-sort',level,tried,correct:tried})
  }
  // Every visit asks who is here. Until the answer the pictures are out of sight, and somebody else never sees them.
  async function look(){
    const mine=++asked
    sure=false
    waiting.textContent='One moment.'
    retry.hidden=true
    if(keeps(coordinator)){
      paint()
      let here
      try{here=await person(coordinator)}
      catch(error){
        if(mine!==asked)return
        waiting.textContent='Your pictures are waiting. '+plainly(error)
        retry.hidden=false
        return
      }
      if(mine!==asked)return
      if(owner!==here)clear()
      owner=here
    }else owner??=null
    sure=true
    paint()
  }
  coordinator?.onProfileChange?.(()=>{if(table.isConnected)look();else asked++})
  table.onkeydown=e=>{
    if(e.target===name||e.metaKey||e.ctrlKey||e.altKey||e.repeat)return
    if(/^[0-9]$/.test(e.key)){e.preventDefault();put(Number(e.key)-1)}
    else if(e.key==='Backspace'){e.preventDefault();back()}
  }
  table.append(choose,row(name,button('Add pile',add)),named,where,frame,piles,row(undo,rest,get,again,fresh),status)
  return {
    panel(){
      look()
      return [el('section',{id:'playsort','aria-label':'Picture sorting'},wait,table,h('How it works'),
        p('Tap a pile, or press its number. 0 is '+UNSURE+', Backspace takes the last one back. There is no clock and no wrong answer.','quiet'),
        p('Your own files are only read. Nothing leaves this computer, and the download keeps each picture exactly as it is, with any place or date stored in it.','quiet'))]
    },
  }
}
