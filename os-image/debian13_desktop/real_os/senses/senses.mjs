// The only page on Troll OS that may see the camera (troll_senses.py). It has no network and no way out but numbers.
import {createCamera} from './input-camera.mjs'
import {createHandPointer, createHeadPointer, createQuiet, readFace} from './pointer.mjs'

const say = row => window.webkit?.messageHandlers?.senses?.postMessage(JSON.stringify(row))
const BUSY_MS = 5000 // no new picture for this long: another app has the camera, or it is gone
const here = new URL('.', location.href).href.replace(/\/$/, '')
const video = document.querySelector('video'), words = document.querySelector('p')
let camera = null, head = null, handSeen = -Infinity, frames = 0, watch = 0

// Why the camera did not open, as one word troll_senses.py has a sentence for.
const reason = (error, id) => ({NotFoundError: 'none', OverconstrainedError: id ? 'chosen_gone' : 'none', NotAllowedError: 'refused', NotReadableError: 'busy',
  AbortError: 'busy'})[error?.name] ?? 'failed'
const problem = why => { stop(); say({problem: why}) }

export function stop() {
  clearInterval(watch)
  camera?.stopAll()
  camera = null
}

export async function start({id, hands, face}, again = false) {
  stop()
  let opening = null, slow = 0
  frames = 0
  const pointer = createHandPointer()
  head = createHeadPointer()
  const stream = {push(source, _kind, value) {
    const ms = performance.now(), isHand = source === 'hand'
    if (isHand && value.hands.length) handSeen = ms
    if (!isHand && ms - handSeen < 600) return // a hand in view leads; the head waits
    const step = isHand ? pointer(value.hands, ms) : head(value, ms)
    if (step) say(step)
  }}
  const mine = camera = createCamera({stream, readFace,
    assets: {module: here + '/vision_bundle.mjs', wasm: here, hand: here + '/hand_landmarker.task', face: here + '/face_landmarker.task'},
    deps: {
      createVideo: () => video,
      getUserMedia: want => navigator.mediaDevices.getUserMedia({audio: false, video: {...want.video, ...(id && {deviceId: {exact: id}})}})
        .then(media => {
          // Opened, but no picture comes: a new connection can lose its first buffers, so once more, and then another app has it.
          slow = setTimeout(() => camera === mine && video.readyState < 2 && (again ? problem('busy') : start({id, hands, face}, true)), BUSY_MS)
          return media
        })
        .catch(error => { opening = error; throw error }),
    }})
  for (const [sensor, on] of [['hand', hands], ['face', face]]) {
    if (!on) continue
    const got = await mine.enable(sensor)
    if (camera !== mine) return clearTimeout(slow)
    if (!got.ok) return problem(opening ? reason(opening, id) : 'tracking')
  }
  const track = video.srcObject?.getVideoTracks?.()[0]
  if (!track) return problem('failed')
  // Names are only given to a page that was let in, so the first time with several cameras this one closes again and the person picks.
  const cameras = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'videoinput' && d.deviceId).slice(0, 16)
    .map(d => ({id: d.deviceId.slice(0, 200), label: d.label.slice(0, 120)}))
  if (camera !== mine) return
  if (!id && cameras.length > 1) { stop(); return say({cameras}) }
  clearTimeout(slow)
  track.onended = () => camera === mine && problem('gone')
  // Count real pictures: the video's own clock runs on after a camera is pulled out.
  const quiet = createQuiet(performance.now())
  const picture = () => { if (camera === mine) { frames++; quiet.reset(); video.requestVideoFrameCallback(picture) } }
  video.requestVideoFrameCallback(picture)
  watch = setInterval(() => {
    if (quiet.look(performance.now()) > BUSY_MS) return problem(frames ? 'gone' : 'busy')
    if (!camera?.status().camera) problem('tracking') // the tracker itself failed and let the camera go
  }, 250)
  words.textContent = face && !hands ? 'Look at the middle' : ''
  setTimeout(() => { words.textContent = '' }, 2500)
  say({on: true, id: track.getSettings().deviceId ?? '', cameras})
}
export const centre = () => head?.centre()

window.senses = {start, stop, centre}
say({ready: true})
