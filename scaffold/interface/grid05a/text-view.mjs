/** No canvas, atlas, WebGL context, motion, action controls or model requests. */
export function textView(){
  return `<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Forge status | Pantheon</title>
<style>
body{background:#101926;color:#e2eafa;margin:0 auto;padding:clamp(1rem,6vw,4rem);max-width:44rem;font:1.25rem/1.6 system-ui}
header{color:#93eee0;font-weight:600}h1{font-size:clamp(2rem,6vw,3.2rem);line-height:1.1}
#caption{border-inline-start:.25rem solid currentColor;padding-inline-start:1em;white-space:pre-line;overflow-wrap:anywhere}
footer{font-size:1rem;margin-top:2rem}
</style><header>Pantheon / Poseidon</header><main><h1>Forge status</h1>
<output aria-live="off">Waiting for a Forge job</output>
<p id="caption" role="status" aria-live="polite" aria-atomic="true">No verified checkpoint yet.</p>
</main><footer>Read only. CPU processing. No model calls.</footer>
<script>
const statusLine=document.querySelector('output'), caption=document.querySelector('#caption')
const names=new Map(Object.entries({queued:'Queued',running:'In progress',paused:'Paused',cancelled:'Cancelled',done:'Complete',failed:'! Failed'}))
let cursor=0, text=caption.textContent
function restoreForge(){
  statusLine.value=cursor?'Local Store / event '+cursor:'Waiting for a Forge job'
  caption.textContent=text
}
function disconnectForge(){
  statusLine.value='Disconnected'
  caption.textContent='Disconnected. Waiting for a verified Forge checkpoint.'
}
function forgeSnapshot(event){
  const {done,total}=event.progress
  if(event.source!=='forge'||event.truth!=='live'||!names.has(event.state)
     ||![done,total,event.seq,event.attempt].every(n=>Number.isSafeInteger(n)&&n>=0)
     ||event.seq<=cursor||!total||done>total||total>128)return false
  cursor=event.seq
  text=['POSEIDON / LIVE / CPU',names.get(event.state),done+' of '+total+' files processed'].join('\\n')
  restoreForge()
  return true
}
window.cardReady=Promise.resolve({forgeSnapshot,disconnectForge,restoreForge})
</script></html>`
}
