import test from 'node:test'
import assert from 'node:assert/strict'
import {EventEmitter,once} from 'node:events'
import {PassThrough} from 'node:stream'
import {stripVTControlCharacters} from 'node:util'
import {safeText,initial,submit,size,frame,snapshot,interactive} from './terminal.mjs'
import {cellsWide} from './words.mjs'
import {themes,moods,ramps} from './world.mjs'

const pages='home menu settings messages phone clock tiers map guide word'.split(' ')
const plain=(...args)=>snapshot(['--plain',...args])
const segmenter=new Intl.Segmenter('en',{granularity:'grapheme'})
const color=/\x1b\[(?:0|33|37|91|93|95|96|97)m/g
function rectangle(text,cols,rows){
  const lines=text.split('\n')
  assert.equal(lines.length,rows)
  for(const line of lines){
    assert.doesNotMatch(line,/[\p{Cc}\p{Cs}\p{Zl}\p{Zp}]/u)
    let n=0
    for(const {segment:g} of segmenter.segment(line))
      n+=/[\ufe0f\u20e3\p{Emoji_Presentation}]/u.test(g)?2:cellsWide(g)
    assert.equal(n,cols,JSON.stringify(line))
  }
}

test('all pages fit wide, compact, watch and one-cell frames',()=>{
  for(const name of pages){
    for(const [cols,rows] of [[80,24],[62,20],[24,10],[1,1]]){
      const args=['--snapshot',name,'--size',cols+'x'+rows]
      const text=plain(...args)
      rectangle(text,cols,rows)
      const ansi=snapshot(args)
      assert.match(ansi,/^\x1b\[93m/)
      assert.equal(ansi.replace(color,''),text)
      assert.equal(stripVTControlCharacters(ansi),text)
    }
  }
  const tiny=plain('--snapshot','menu','--size','24x10')
  for(const label of ['1 Settings','2 Messages','3 Phone','4 Clock'])assert.ok(tiny.includes(label))
  assert.equal(snapshot(),plain('--snapshot','home'))
  assert.match(snapshot(['--help']),/motion off/)
})

test('cell allocation clamps both dimensions before painting',()=>{
  assert.deepEqual(size(4096,4096),{cols:360,rows:100})
  assert.deepEqual(size(80,99999),{cols:80,rows:450})
  assert.deepEqual(size(1,99999),{cols:1,rows:36000})
  rectangle(plain('--snapshot','guide','--size','99999x99999'),360,100)
  for(const n of [-1,0,1.5,Infinity,NaN,'12',2**53]){
    assert.throws(()=>size(n,80))
    assert.throws(()=>size(80,n))
  }
})

test('clock is explicitly sampled in snapshots and local time is opt-in in frame()',()=>{
  assert.match(plain('--snapshot','clock'),/Sample time  00:00/)
  assert.match(plain('--snapshot','clock','--time','23:59','--size','24x10'),/Sample time  23:59/)
  const state=submit(initial(),'clock')
  assert.match(frame({state,plain:true,time:'10:42',sample:false}),/Local time  10:42/)
})

test('guide, phone, drafts and word endpoints can page on a 24x10 screen',()=>{
  const state=submit(initial(),'guide')
  const page=state=>frame({state,plain:true,cols:24,rows:10})
  const count=Number(page(state).match(/1\/(\d+) prev next/)[1])
  assert.ok(count>1)
  assert.match(page(submit(state,'prev')),/No sending/)
  assert.equal(page(submit(state,'next')),plain('--snapshot','guide','--size','24x10','--sheet','2'))
  assert.equal(page({...state,sheet:count}),page(state))
  assert.match(plain('--digits','123#'),/123#/)
  assert.match(plain('--digits','123#','--size','24x10','--sheet','2'),/no calls/)
  for(const prefix of ['word ','note ']){
    const long=submit(initial(),prefix+'a'.repeat(180)+' done')
    assert.doesNotMatch(page(long),/done/)
    assert.match(page(submit(long,'next')),/done/)
  }
})

test('seed and phase reproduce exact renders, with word reassembly and motion off',()=>{
  const args=['--seed','4294967295','--text','stars over the lake']
  const start=plain(...args,'--phase','0'),middle=plain(...args,'--phase','0.5')
  assert.equal(start,plain(...args,'--phase','1.0'))
  assert.match(start,/stars over the lake/)
  assert.notEqual(start,middle)
  assert.equal(middle,plain(...args,'--phase','0.5'))
  assert.notEqual(middle,plain(...args,'--seed','0','--phase','0.5'))
  const state=submit(submit(initial(),'motion off'),'word stars over the lake')
  assert.equal(frame({state,phase:.5}),frame({state,phase:1}))
})

test('control characters, OSC, DCS, private use and bidi never reach either renderer',()=>{
  const poison='\x1b]52;c;dGVzdA==\x07\x1b[2J\x9b31m\x1b]8;;https://example.invalid\x1b\\' +
    '\x1bPq\x1b\\\r\n\t\b\x00\x7f\x85\x9d\u202e\u2028\u2029\u2066\ufeff\ue000\ud800'
  const clean=safeText(poison)
  assert.doesNotMatch(clean,/[\p{C}\p{Zl}\p{Zp}]/u)
  assert.equal(safeText(clean),clean)
  assert.equal(safeText('\u0301'),'?')
  for(const name of ['messages','word']){
    for(const phase of ['0.5','1']){
      const args=['--snapshot',name,'--text',poison,'--phase',phase]
      const raw=plain(...args)
      assert.equal(snapshot(args).replace(color,''),raw)
      assert.doesNotMatch(raw.replaceAll('\n',''),/[\p{C}\p{Zl}\p{Zp}]/u)
      rectangle(raw,80,24)
    }
  }
  const state={...initial(),message:poison}
  assert.doesNotMatch(frame({state,input:poison,plain:true}).replaceAll('\n',''),/\p{C}/u)
})

test('grapheme clusters stay intact, with wide-cell clipping during flight',()=>{
  const text='東京 你好 e\u0301 👩🏽‍🔬 🛰️ 1️⃣'
  assert.equal(safeText(text),text)
  assert.ok(plain('--text',text).includes(text))
  for(const cols of [3,9,17,33,60]){
    for(const phase of ['0','0.25','0.5','0.75','1']){
      const out=plain('--text',text.repeat(4),'--size',cols+'x14','--phase',phase)
      rectangle(out,cols,14)
      assert.doesNotMatch(out.replaceAll('👩🏽‍🔬','').replaceAll('🛰️','').replaceAll('1️⃣','').replaceAll('e\u0301',''),
        /[\p{M}\p{Cf}\p{Emoji_Modifier}]/u)
    }
  }
})

test('all choices are closed and privately scoped to this session',()=>{
  const first=initial()
  for(const [index,name] of ['settings','messages','phone','clock'].entries()){
    const menu=submit(first,'menu')
    assert.equal(submit(menu,String(index+1)).page,name)
    assert.equal(submit(menu,name.slice(0,2)).page,name)
    assert.equal(submit(menu,'99').page,'menu')
  }
  const phone=submit(submit(first,'phone 34'),'56#*')
  assert.equal(phone.digits,'3456#*')
  assert.equal(submit(phone,'back').digits,'3456#')
  assert.equal(submit(phone,'clear').digits,'')
  const draft=submit(first,'note Keep Here')
  assert.equal(submit(submit(draft,'home'),'messages').note,'Keep Here')
  assert.equal(submit(draft,'clear').note,'')
  for(const name of ['genie','butler','pantheon']){
    const state=submit(first,'tier '+name)
    assert.equal(state.tier,name)
    assert.match(frame({state,plain:true}),/No model or worker/)
    assert.match(plain('--tier',name,'--snapshot','tiers'),/Views only/)
  }
  for(const [world,look] of Object.entries(themes)){
    const s=plain('--world',world,'--snapshot','map')
    for(const name of Object.values(look.names))assert.ok(s.includes(name))
    assert.equal(submit(first,'map '+world).world,world)
  }
  for(const mood of moods)assert.equal(submit(first,'mood '+mood).mood,mood)
  for(const ramp of ramps)assert.equal(submit(first,'ramp '+ramp).ramp,ramp)
  assert.equal(submit(first,'tier root').tier,'butler')
  assert.equal(submit(first,'word quit').word,'quit')
  assert.equal(submit(first,'quit'),null)
  assert.deepEqual(initial(),first)
})

test('invalid flags, states and oversized inputs fail closed without echo',()=>{
  const secret='private-text\x1b]2;bad\x07'
  const rejection={message:'Invalid terminal option. Run with --help.'}
  for(const args of [
    ['--time','24:00'],['--time','09:60'],['--size','-1x2'],['--size','20x0'],
    ['--snapshot',secret],['--snapshot','menu','--text',secret],['--unknown',secret],
    ['--tier',secret],['--world','constructor'],['--ramp','__proto__'],['--mood',secret],
    ['--seed','4294967296'],['--phase','Infinity'],['--phase','1.01'],['--digits',';123'],
    ['--text','z'.repeat(481)],['--text'],['--sheet','0'],['--snapshot','map','--digits','123']
  ])assert.throws(()=>snapshot(args),rejection)
  for(const k of ['page','tier','world','mood','ramp','digits'])
    assert.throws(()=>frame({state:{...initial(),[k]:secret}}),rejection)
  assert.throws(()=>submit(initial(),'X'.repeat(481)),rejection)
  assert.throws(()=>interactive({isTTY:false},{}),rejection)
})

function terminal(t){
  const input=new PassThrough(),output=new EventEmitter(),signals=new EventEmitter(),writes=[]
  Object.assign(input,{isTTY:true,isRaw:false,setRawMode(v){this.isRaw=v}})
  Object.assign(output,{isTTY:true,columns:81,rows:24,write(chunk){
    writes.push(chunk)
    this.emit('display',chunk)
    return true
  }})
  const stop=interactive(input,output,signals)
  t.after(stop)
  async function change(keys){
    const event=once(output,'display',{signal:AbortSignal.timeout(2500)})
    if(keys===null)output.emit('resize')
    else input.write(keys)
    const [data]=await event
    assert.ok(data.startsWith('\x1b[H')&&data.endsWith('\x1b[J'))
    const text=data.slice(3,-3).replace(color,'').replaceAll('\r\n','\n')
    rectangle(text,output.columns-1,output.rows)
    return text
  }
  return {input,output,signals,writes,stop,change}
}

test('raw TTY parses real keys, filters, resizes and restores the screen on quit',async t=>{
  const {input,output,signals,writes,stop,change}=terminal(t)
  assert.equal(input.isRaw,true)
  assert.equal(writes[0],'\x1b[?1049h\x1b[?25l')
  assert.match(await change('\x1bOQ'),/1 Settings/)
  assert.match(await change('me'),/> me/)
  assert.match(await change('\r'),/MESSAGES/)
  assert.match(await change('note שלום👩🏽‍🔬\x7f\r'),/שלום\s/)
  assert.match(await change('menu\r\x1b[C'),/PHONE/)
  assert.match(await change('012#*\r'),/012#\*/)
  assert.match(await change('\x7f'),/012#\s/)
  assert.match(await change('clock\r'),/Local time/)
  output.columns=25
  output.rows=10
  assert.match(await change(null),/Clock \/ Butler/)
  assert.match(await change('phone\r\x1b[6~'),/no calls/)
  assert.match(await change('\x1b[5~'),/012#/)
  assert.match(await change('motion off\rword café\r'),/café/)
  input.write('quit\r')
  assert.equal(writes.at(-1),'\x1b[0m\x1b[?25h\x1b[?1049l')
  assert.equal(input.isRaw,false)
  assert.equal(signals.listenerCount('SIGINT'),0)
  assert.equal(output.listenerCount('resize'),0)
  const count=writes.length
  stop()
  assert.equal(writes.length,count)
})

test('a slow terminal resumes with the latest state and skips queued frames',async t=>{
  const {input,output,writes}=terminal(t)
  const before=writes.length
  output.writableNeedDrain=true
  const subscribed=new Promise(resolve=>output.once('newListener',resolve))
  input.write('word hello\r')
  assert.equal(await subscribed,'drain')
  input.write('menu\r3\r')
  assert.equal(writes.length,before)
  const next=once(output,'display',{signal:AbortSignal.timeout(2000)})
  output.writableNeedDrain=false
  output.emit('drain')
  assert.match((await next)[0],/PHONE/)
  assert.equal(writes.length,before+1)
  assert.equal(output.listenerCount('drain'),0)
})

test('keyboard interrupt and disconnect restore prior modes even during animation',async t=>{
  for(const reason of ['Ctrl-C','SIGHUP','end']){
    const {input,signals,writes,change}=terminal(t)
    await change('word fresh\r')
    if(reason==='Ctrl-C')input.write('\x03')
    else if(reason==='SIGHUP')signals.emit('SIGHUP')
    else {const done=once(input,'end');input.end();await done}
    assert.equal(input.isRaw,false)
    assert.equal(writes.at(-1),'\x1b[0m\x1b[?25h\x1b[?1049l')
  }
})
