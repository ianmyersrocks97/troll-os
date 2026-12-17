// Frame-time percentiles for Stage 1A, in software Chrome (GPU off), offline.
// node orb-hold-measure.mjs  ->  writes orb-hold-frames.json beside this file.
// Not a phone measurement: no phone is attached to this PC.
import {writeFileSync} from 'node:fs'
import {cityRequire} from '../grid05a/build.mjs'

const html=new URL('HexGenieOS.html',import.meta.url).href
const pct=(a,q)=>{const s=[...a].sort((x,y)=>x-y);return s.length?+s[Math.min(s.length-1,Math.floor(q*s.length))].toFixed(2):null}
const browser=await cityRequire('playwright').chromium.launch({channel:'chrome',args:['--disable-gpu','--disable-background-networking','--disable-extensions']})
const rows=[]
for(const viewport of [{width:1180,height:900},{width:390,height:844}]){
  for(const mode of ['full3d','lean3d','authored25d','still']){
    const p=await browser.newPage({viewport,offline:true,serviceWorkers:'block'})
    await p.addInitScript(m=>localStorage.setItem('hexgenie.v1.hold',JSON.stringify({mode:m,reading:'standard',target:'standard',haptic:true,shift:.006})),mode)
    await p.goto(html);await p.waitForSelector('body[data-ready="true"]')
    await p.waitForFunction(()=>genieStats.glyphPage!=='measuring',null,{timeout:23000})
    await p.fill('#command','hold');await p.press('#command','Enter')
    await p.waitForTimeout(600)
    // 4 s: the view sweeps as if the phone tilts, and the jelly is pressed and released twice.
    const r=await p.evaluate(()=>new Promise(done=>{
      const gaps=[],draws=[],t0=performance.now(),heart=document.getElementById('heart').getBoundingClientRect()
      let last=t0,lastDraws=genieStats.draws
      const press=(type,x,y)=>document.getElementById('heart').dispatchEvent(new PointerEvent(type,{pointerId:7,bubbles:true,clientX:x,clientY:y,button:0,pointerType:'mouse',isPrimary:true}))
      const cx=heart.x+heart.width/2,cy=heart.y+heart.height/2
      const tick=now=>{
        const t=now-t0
        gaps.push(now-last);last=now
        if(genieStats.draws!==lastDraws){draws.push(genieStats.lastDrawMs);lastDraws=genieStats.draws}
        window.dispatchEvent(new PointerEvent('pointermove',{clientX:innerWidth*(.5+.45*Math.sin(t/700)),clientY:innerHeight*(.5+.3*Math.cos(t/900)),pointerType:'mouse'}))
        if(Math.abs(t-1000)<9||Math.abs(t-2600)<9)press('pointerdown',cx,cy)
        if(Math.abs(t-1500)<9||Math.abs(t-3100)<9)press('pointerup',cx+60,cy)
        if(t<4000)requestAnimationFrame(tick);else done({gaps:gaps.slice(1),draws,hold:genieHold,stats:{cols:genieStats.cols,rows:genieStats.rows,targetFPS:genieStats.targetFPS}})
      }
      requestAnimationFrame(tick)
    }))
    rows.push({viewport:viewport.width+'x'+viewport.height,chosen:mode,activeAtEnd:r.hold.active,stepsDown:r.hold.steps,grid:r.stats.cols+'x'+r.stats.rows,targetFPS:r.stats.targetFPS,
      frameGapMs:{n:r.gaps.length,p50:pct(r.gaps,.5),p95:pct(r.gaps,.95),p99:pct(r.gaps,.99)},
      drawMs:{n:r.draws.length,p50:pct(r.draws,.5),p95:pct(r.draws,.95),p99:pct(r.draws,.99)},poses:r.hold.poses})
    await p.close()
  }
}
await browser.close()
const out={what:'Stage 1A frame times, hold page, view sweeping and two jelly presses, 4 s per row',
  where:'software Chrome, --disable-gpu, this PC; phone: unknown (no phone attached)',when:new Date().toISOString(),rows}
writeFileSync(new URL('orb-hold-frames.json',import.meta.url),JSON.stringify(out,null,1)+'\n')
for(const r of rows)console.log(r.viewport,r.chosen.padEnd(11),'active',r.activeAtEnd.padEnd(11),'gap p50/p95/p99',r.frameGapMs.p50,r.frameGapMs.p95,r.frameGapMs.p99,'draw p50/p95/p99',r.drawMs.p50,r.drawMs.p95,r.drawMs.p99,'fps target',r.targetFPS,'grid',r.grid)
