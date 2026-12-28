// A drawn hand: 21 points as MediaPipe's HandLandmarker gives them (x and y 0..1 of the unmirrored picture), for the tests and the film. Not a recording of a person.
/** x, y: the middle of the palm as he sees it himself, 0..1 of the picture's width and height; size: palm length in picture widths; curl: 0..1; pinch: thumb and index meet; roll: clockwise turn of the wrist, radians. */
export function drawnHand({x = .5, y = .5, size = .16, curl = 0, pinch = 0, roll = 0, side = 'right', aspect = 4 / 3, shake = 0} = {}) {
  const s = side === 'left' ? 1 : -1, co = Math.cos(roll), si = Math.sin(roll), curls = Array.isArray(curl) ? curl : [curl, curl, curl, curl, curl]
  // u along the fingers, w to the thumb, p out of the palm; upright, palm to the lens. He looks at it from behind.
  const at = [[0, 0, 0]], fold = (u, w, long, c) => { let a = 0, p = 0; at.push([u, w, 0]); for (const [l, bend] of [[.42, 1.35], [.28, 1.75], [.22, 1.2]]) { a += bend * c; u += Math.cos(a) * l * long; p += Math.sin(a) * l * long; at.push([u, w, p]) } }
  const c1 = Math.max(curls[1], pinch * .5), mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k)
  const fingers = []; for (const [u, w, long, c] of [[.95, .3, 1, c1], [1, .03, 1.1, curls[2]], [.94, -.2, 1, curls[3]], [.84, -.4, .8, curls[4]]]) { at.length = 1; fold(u, w, long, c); fingers.push(...at.slice(1)) }
  const tip = fingers[3], shut = [.75, .05, .42]
  let thumb = [[.18, .28, .05], [.45, .52, .1], [.68, .68, .12], [.88, .82, .12]].map((o, i) => mix(o, [[.18, .28, .05], [.42, .42, .2], [.6, .25, .38], shut][i], curls[0]))
  if (pinch) thumb = thumb.map((o, i) => mix(o, mix([.18, .28, .05], [tip[0] - .06, tip[1] + .04, tip[2] - .02], i / 3), pinch))
  return [[0, 0, 0], ...thumb, ...fingers].map(([u, w, p]) => {
    const X = s * w * co - p * si, Z = -s * w * si - p * co, n = () => (Math.random() - .5) * shake * size
    return {x: 1 - (x + X * size + n()), y: y - (u - .5) * size * aspect + n(), z: Z * size + n()}
  })
}
/** What the detector hands over for these hands. */
export const detector = hands => ({hand: {landmarks: Object.values(hands), handednesses: Object.keys(hands).map(s => [{categoryName: s === 'left' ? 'Left' : 'Right'}])}})
