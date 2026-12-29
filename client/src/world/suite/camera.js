import {createCombatCamera} from '../../input/combatTracker.js'

function decodeBase64(text) {
  if (typeof Uint8Array.fromBase64 === 'function') return Uint8Array.fromBase64(text)
  // Avoid a second, model-sized binary string on browsers without the typed decoder.
  const clean = /[\t\n\f\r ]/.test(text) ? text.replace(/[\t\n\f\r ]/g,'') : text
  const padding = clean.endsWith('==') ? 2 : clean.endsWith('=') ? 1 : 0
  const bytes = new Uint8Array(Math.floor(clean.length * .75) - padding)
  const chunkSize = 65536
  let offset = 0
  for (let start = 0; start < clean.length; start += chunkSize) {
    const chunk = atob(clean.slice(start,start+chunkSize))
    for (let i = 0; i < chunk.length; i++) bytes[offset++] = chunk.charCodeAt(i)
  }
  return bytes
}

/** Decode the embedded assets only after camera access is granted. The tracker transfers the bytes to its worker. */
export function embeddedVisionFiles(ids = ['module','loader','wasm','hand']) {
  const runtime = ['module','loader','wasm']
  const templates = new Map([...new Set([...runtime,...ids])].map(id=>[id,document.getElementById('mp-'+id)]))
  return {
    available: runtime.every(id=>templates.get(id)?.content) && ids.some(id=>!runtime.includes(id) && templates.get(id)?.content),
    read() {
      const files = {}
      for(const [id,template] of templates) {
        if(template?.content) files[id] = decodeBase64(template.content.textContent.trim())
      }
      return files
    }
  }
}

// Reuse the verified offline MediaPipe bundle. No permission prompt or WASM
// allocation until the player presses Track hand.
export function offlineHands(suite,say) {
  const camera = createCombatCamera({
    offlineFiles: embeddedVisionFiles(),
    onHand: (points,ms)=>suite.landmarks(points,ms),
    onEnd(error) {
      suite.landmarks(null,performance.now())
      say(error?.message || 'Camera off')
    }
  })
  function stop() {
    camera.stop()
    suite.landmarks(null,performance.now())
  }
  return {
    cameraStatus:()=>camera.on,
    async cameraToggle() {
      if(camera.on) { stop();say('Camera off');return }
      if(!navigator.mediaDevices?.getUserMedia) throw Error('Camera unavailable here. Use a local file or HTTPS.')
      try {
        if(await camera.start()) say('Hand tracking on · pinch to charge')
      } catch(error) {
        stop()
        if(error.name==='NotAllowedError') throw Error('Camera access denied. You can still cast with the controls.')
        if(error.name==='NotFoundError') throw Error('No camera found. Use the spell controls instead.')
        throw error
      }
    },
    stop
  }
}
