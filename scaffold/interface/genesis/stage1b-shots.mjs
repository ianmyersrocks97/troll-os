// Stage 1B screenshots: every new screen and state, at 390×844 and 1180×820,
// in normal, motion=reduce and contrast=high. Offline. Run after build.mjs:
//   node stage1b-shots.mjs [outdir]
import {cityRequire} from '../grid05a/build.mjs'
import {mkdirSync} from 'node:fs'
const html=new URL('HexGenieOS.html',import.meta.url)
const out=process.argv[2]||'D:/hive-work/genesis-checks-1217/reviews/stage1b-gate3-shots'
const fx=name=>new URL('fixtures/photos/'+name,import.meta.url).pathname.replace(/^\/([A-Za-z]:)/,'$1')
mkdirSync(out,{recursive:true})
const browser=await cityRequire('playwright').chromium.launch({channel:'chrome',args:['--disable-gpu']})
const frames=(p,n=3)=>p.evaluate(n=>new Promise(r=>{const s=k=>k?requestAnimationFrame(()=>s(k-1)):r();s(n)}),n)
const errors=[]
for(const vp of [{width:390,height:844},{width:1180,height:820}])for(const look of ['normal','reduce','contrast']){
  const touch=vp.width<600
  const ctx=await browser.newContext({viewport:vp,reducedMotion:look==='reduce'?'reduce':'no-preference',hasTouch:touch,isMobile:touch,offline:true,serviceWorkers:'block'})
  await ctx.route('**/*',r=>/^(file:|blob:|data:)/.test(r.request().url())?r.continue():r.abort())
  if(look==='contrast')await ctx.addInitScript(()=>{if(!sessionStorage.seeded){sessionStorage.seeded=1;localStorage.setItem('hexgenie.v1.access',JSON.stringify({motion:'auto',contrast:true,size:1}))}})
  const p=await ctx.newPage()
  p.on('pageerror',e=>errors.push(e.message))
  await p.goto(html.href);await p.waitForSelector('body[data-ready="true"]')
  const tag=vp.width+'x'+vp.height+'-'+look
  const shot=async(name,full=true)=>{await frames(p,4);await p.waitForTimeout(look==='reduce'?50:500);await p.screenshot({path:out+'/'+tag+'-'+name+'.png',fullPage:full})}
  const go=async c=>{await p.fill('#command',c);await p.press('#command','Enter');await frames(p)}
  const mode=n=>p.locator('[aria-label=Mode] button',{hasText:n}).click()
  await go('photo');await shot('01-photo-empty')
  await p.locator('input[type=file][aria-label="Choose a photo"]').setInputFiles(fx('photo-1200x900.jpg'))
  await p.waitForFunction(()=>geniePhoto.working&&!geniePhoto.transient.previewTimer)
  await p.getByLabel('Size',{exact:true}).fill('48');await p.getByLabel('Size',{exact:true}).press('Enter');await p.getByLabel('Size',{exact:true}).blur()
  await p.waitForFunction(()=>geniePhoto.working?.width===48)
  await shot('02-show-me-tiny')
  // A size the rub can be seen at.
  await p.getByLabel('Size',{exact:true}).fill('300');await p.getByLabel('Size',{exact:true}).press('Enter');await p.getByLabel('Size',{exact:true}).blur()
  await p.waitForFunction(()=>geniePhoto.working?.width===300);await frames(p)
  await p.locator('canvas.photo-view').scrollIntoViewIfNeeded()
  const c=await p.locator('canvas.photo-view').boundingBox(),{image}=(await p.evaluate(()=>geniePhoto)).viewer.layout
  await p.mouse.move(c.x+image.x+image.w*.25,c.y+image.y+image.h*.4);await p.mouse.down()
  await p.mouse.move(c.x+image.x+image.w*.7,c.y+image.y+image.h*.55,{steps:12})
  await p.locator('canvas.photo-view').screenshot({path:out+'/'+tag+'-03-rubbing.png'});await p.mouse.up()
  await p.locator('canvas.photo-view').focus();for(let i=0;i<5;i++)await p.keyboard.press('ArrowRight')
  await frames(p);await p.locator('canvas.photo-view').screenshot({path:out+'/'+tag+'-04-keys-rub.png'})
  await p.getByRole('button',{name:'Clear rub'}).click()
  await mode('Do it');await p.getByRole('button',{name:'Long edge 1080'}).click()
  await p.waitForFunction(()=>document.getElementById('photoSummary')?.textContent.includes('1080'));await shot('05-do-it')
  await mode('Show me');await p.getByLabel('Size',{exact:true}).fill('48');await p.getByLabel('Size',{exact:true}).press('Enter')
  await p.waitForFunction(()=>geniePhoto.working?.width===48)
  await mode('Teach me');await p.getByLabel(/Your prediction/).fill('36');await p.getByRole('button',{name:'Check'}).click();await shot('06-teach-me')
  await mode('Make this reusable');await p.getByLabel('Tool name').fill('Tiny thumbnails for the family chat, every photo from the weekend');await p.getByRole('button',{name:'Save tool'}).click()
  await p.locator('.photo-tool b').first().waitFor();await shot('07-reuse-tool')
  await p.locator('.photo-tool input[type=file][multiple]:not([webkitdirectory])').first().setInputFiles(['photo-1200x900.jpg','orient6.jpg','plain-300x200.png'].map(fx).concat([fx('orient1.jpg')]))
  await p.getByRole('heading',{name:'Preview of effects'}).waitFor();await shot('08-batch-preview')
  await p.evaluate(()=>{window.__slow=1})
  await p.getByRole('button',{name:/Start batch/}).click()
  await p.waitForFunction(()=>geniePhoto.running===null);await frames(p);await shot('09-batch-done')
  await go('control');await p.locator('details.photo-task').first().waitFor()
  const task=p.locator('details.photo-task:has-text("Resize photo")').first()
  await task.locator('> summary').click();await task.locator('details.photo-versions > summary').click().catch(()=>{})
  await shot('10-local-control')
  await task.getByRole('button',{name:'Remove stored photos'}).click();await p.locator('.photo-confirm').waitFor()
  await p.locator('.photo-confirm').scrollIntoViewIfNeeded();await shot('11-confirm-remove',false)
  await p.locator('.photo-confirm').getByRole('button',{name:'Remove stored photos'}).click()
  await p.waitForFunction(()=>document.getElementById('notice').textContent.startsWith('Removed'));await shot('12-after-remove')
  await go('photo');await shot('13-photo-after-remove')
  await go('home');await shot('14-home-after',false)
  // Gate 3: a write refused because another tab changed the task first.
  await go('photo')
  const pick=async pg=>{await pg.locator('input[type=file][aria-label="Choose a photo"]').setInputFiles(fx('photo-1200x900.jpg'));await pg.waitForFunction(()=>geniePhoto.working&&!geniePhoto.transient.previewTimer)}
  await pick(p);await mode('Show me')
  const q=await ctx.newPage();q.on('pageerror',e=>errors.push(e.message))
  await q.goto(html.href);await q.waitForSelector('body[data-ready="true"]')
  await q.fill('#command','photo');await q.press('#command','Enter');await q.waitForFunction(()=>geniePhoto.working&&!geniePhoto.transient.previewTimer)
  await p.evaluate(()=>{window.__noSync=true})
  await q.getByLabel('Size',{exact:true}).fill('260');await q.getByLabel('Size',{exact:true}).press('Enter');await q.getByLabel('Size',{exact:true}).blur()
  await q.waitForFunction(()=>geniePhoto.task?.params.size===260)
  await p.getByRole('button',{name:'Export',exact:true}).click()
  await p.waitForFunction(()=>document.getElementById('notice').textContent.includes('changed in another tab'));await shot('15-refused-write')
  await p.evaluate(()=>{window.__noSync=false})
  // Focus after each delete, by keyboard: Enter opens the question, Tab reaches the action, Enter does it.
  const byKeys=async(btn,re)=>{await btn.focus();await p.keyboard.press('Enter');await p.locator('.photo-confirm').waitFor();await p.keyboard.press('Tab');await p.keyboard.press('Enter')
    await p.waitForFunction(re=>new RegExp(re).test(document.getElementById('notice').textContent),re.source);await p.waitForFunction(()=>!document.querySelector('.photo-confirm'))}
  await byKeys(p.locator('.photo-batch').first().getByRole('button',{name:'Delete batch'}),/^Deleted the task/);await shot('16-focus-after-delete-batch')
  await go('control')
  const mine=p.locator('details.photo-task:has-text("Resize photo")').first();await mine.locator('> summary').click()
  await byKeys(mine.getByRole('button',{name:'Remove stored photos'}),/^Removed/);await shot('17-focus-after-remove')
  await byKeys(mine.getByRole('button',{name:'Delete task'}),/^Deleted the task/);await shot('18-focus-after-delete-task')
  // A task deleted in another tab: said plainly, with a way to start again.
  await go('photo');await pick(p)
  await q.fill('#command','control');await q.press('#command','Enter')
  const other=q.locator('details.photo-task:has-text("Resize photo")').first();await other.waitFor();await other.locator('> summary').click()
  await other.getByRole('button',{name:'Delete task'}).click();await q.locator('.photo-confirm').getByRole('button',{name:'Delete task'}).click()
  await p.locator('#photoGone').waitFor();await shot('19-deleted-elsewhere')
  await q.close()
  await ctx.close()
}
await browser.close()
console.log(errors.length?errors:'no page errors')
